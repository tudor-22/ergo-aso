from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from .text import normalize_text, tokens


LIMITS = {"name": 30, "subtitle": 30, "keywords": 100}
MINOR_WORDS = {"a", "an", "and", "as", "at", "by", "for", "in", "of", "on", "or", "the", "to", "with"}
COUNTRY_LOCALES = {
    "us": "en-US", "gb": "en-GB", "au": "en-AU", "ca": "en-CA", "de": "de-DE",
    "fr": "fr-FR", "es": "es-ES", "it": "it-IT", "jp": "ja", "br": "pt-BR",
    "pt": "pt-PT", "mx": "es-MX", "in": "en-IN", "kr": "ko", "cn": "zh-Hans",
    "tw": "zh-Hant", "nl": "nl-NL", "se": "sv", "no": "no", "dk": "da",
}


def display_phrase(value: str) -> str:
    clean = " ".join(value.split())
    parts = re.split(r"(\s+|[-/])", clean)
    word_index = 0
    output: list[str] = []
    for part in parts:
        if not part or part.isspace() or part in {"-", "/"}:
            output.append(part)
            continue
        lower = part.casefold()
        if word_index > 0 and lower in MINOR_WORDS:
            output.append(part.lower())
        else:
            output.append(part[:1].upper() + part[1:])
        word_index += 1
    return "".join(output)


def clean_phrase(value: str) -> str:
    """Remove keyword-field delimiters from an autocomplete phrase."""
    return " ".join(re.sub(r"[,;]+", " ", " ".join(value.split())).split())


@dataclass
class Choice:
    keyword: str
    score: float
    reason: str

    def as_dict(self) -> dict[str, Any]:
        return {"keyword": self.keyword, "score": round(self.score, 1), "reason": self.reason}


def _ordered_candidates(keywords: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(
        keywords,
        key=lambda item: (
            -float(item.get("opportunity", 0)),
            -float(item.get("demand", 0)),
            str(item.get("keyword", "")).casefold(),
        ),
    )


def _pack_keyword_field(
    candidates: list[dict[str, Any]], used: set[str], capacity: int = 100
) -> tuple[list[dict[str, Any]], dict[str, str], str]:
    available: list[dict[str, Any]] = []
    reasons: dict[str, str] = {}
    for item in candidates:
        phrase = " ".join(str(item["keyword"]).split()).lower()
        phrase_tokens = set(tokens(phrase))
        if not phrase_tokens:
            reasons[phrase] = "no searchable tokens"
        elif phrase_tokens & used:
            reasons[phrase] = "repeats a word already used in name or subtitle"
        elif len(phrase) > capacity:
            reasons[phrase] = "longer than the keyword field"
        else:
            available.append({**item, "keyword": phrase, "cost": len(phrase) + 1})

    # Try several greedy orders and keep the best valid pack. This handles the
    # main failure mode of naive ranked filling: small, high-score phrases can
    # beat one long phrase while preserving field readability.
    orderings = [
        sorted(available, key=lambda x: (-float(x["opportunity"]) / x["cost"], -float(x["opportunity"]))),
        sorted(available, key=lambda x: (-float(x["opportunity"]), x["cost"])),
        sorted(available, key=lambda x: (x["cost"], -float(x["opportunity"]))),
    ]
    best: list[dict[str, Any]] = []
    best_total = -1.0
    for ordered in orderings:
        selected: list[dict[str, Any]] = []
        selected_tokens: set[str] = set(used)
        cost_used = 0
        total = 0.0
        for item in ordered:
            phrase_tokens = set(tokens(item["keyword"]))
            cost = item["cost"]
            # Each item carries one separator in `cost`; the last separator is
            # not written, so the real packing budget is capacity + 1.
            if phrase_tokens & selected_tokens or cost_used + cost > capacity + 1:
                continue
            selected.append(item)
            selected_tokens |= phrase_tokens
            cost_used += cost
            total += float(item["opportunity"])
        selected.sort(key=lambda x: (-float(x["opportunity"]), x["keyword"]))
        if total > best_total:
            best = selected
            best_total = total

    selected_norms = {normalize_text(item["keyword"]) for item in best}
    selected_tokens = set(used)
    for item in best:
        selected_tokens |= set(tokens(item["keyword"]))
    cost = sum(len(item["keyword"]) + 1 for item in best)
    packed = ",".join(item["keyword"] for item in best)
    for item in available:
        norm = normalize_text(item["keyword"])
        if norm in selected_norms:
            reasons[item["keyword"]] = "selected"
        elif set(tokens(item["keyword"])) & selected_tokens:
            reasons[item["keyword"]] = "shares a word with a selected keyword"
        else:
            reasons[item["keyword"]] = "100-character field is full"
    return best, reasons, packed


def build_plan(
    scored_keywords: Iterable[dict[str, Any]],
    *,
    brand: str,
    country: str = "us",
    locale: str | None = None,
    min_fit: float = 55.0,
    current_fields: dict[str, str] | None = None,
) -> dict[str, Any]:
    brand = " ".join(brand.split())
    if not brand:
        raise ValueError("--brand is required to build a listing plan")
    if len(brand) > LIMITS["name"]:
        raise ValueError(f"brand is {len(brand)} characters; name limit is {LIMITS['name']}")
    scored = list(scored_keywords)
    ordered = _ordered_candidates(scored)
    candidates: list[dict[str, Any]] = []
    decisions: dict[str, str] = {}
    seen_phrases: set[str] = set()
    for item in ordered:
        phrase = clean_phrase(str(item["keyword"]))
        phrase_key = phrase.lower()
        normalized = normalize_text(phrase)
        if not normalized or normalized in seen_phrases:
            continue
        seen_phrases.add(normalized)
        if float(item.get("fit", 0)) < min_fit:
            decisions[normalized] = f"fit {float(item.get('fit', 0)):.1f} is below the {min_fit:.0f} threshold"
        else:
            candidates.append({**item, "keyword": phrase})
    brand_tokens = set(tokens(brand))

    name_choice: dict[str, Any] | None = None
    for item in candidates:
        phrase = clean_phrase(str(item["keyword"]))
        phrase_tokens = set(tokens(phrase))
        if brand_tokens <= phrase_tokens:
            candidate = display_phrase(phrase)
        else:
            candidate = f"{display_phrase(phrase)} — {brand}"
        if len(candidate) <= LIMITS["name"]:
            name_choice = item
            name = candidate
            break
    if name_choice is None:
        name = brand

    used = set(tokens(name))
    subtitle_choice: dict[str, Any] | None = None
    subtitle = ""
    for item in candidates:
        if item is name_choice:
            continue
        phrase = display_phrase(clean_phrase(str(item["keyword"])))
        phrase_tokens = set(tokens(phrase))
        if phrase_tokens & used or len(phrase) > LIMITS["subtitle"]:
            continue
        subtitle_choice = item
        subtitle = phrase
        used |= phrase_tokens
        break

    keyword_candidates = [
        item for item in candidates if item is not name_choice and item is not subtitle_choice
    ]
    packed_items, reasons, keyword_field = _pack_keyword_field(keyword_candidates, used)
    chosen = [item for item in (name_choice, subtitle_choice) if item is not None] + packed_items
    coverage_score = sum(float(item["opportunity"]) for item in chosen)
    confidence = _plan_confidence(chosen)
    if confidence == "measured":
        warning = "Backed by supplied popularity and difficulty measurements; check that the provider snapshot is fresh."
    elif confidence == "mixed":
        warning = "Some chosen phrases have only one measured dimension; the remaining score comes from public signals."
    else:
        warning = (
            "Public-signal scores are prioritization aids, not measured search volume. "
            "Import popularity/difficulty from your ASO or Apple Ads data before betting the name."
        )
    plan = {
        "country": country.lower(),
        "locale": locale or COUNTRY_LOCALES.get(country.lower(), country.lower()),
        "brand": brand,
        "name": name,
        "subtitle": subtitle,
        "keywords": keyword_field,
        "characters": {
            "name": len(name),
            "subtitle": len(subtitle),
            "keywords": len(keyword_field),
        },
        "coverage_score": round(coverage_score, 1),
        "assignments": {
            "name": name_choice["keyword"] if name_choice else None,
            "subtitle": subtitle_choice["keyword"] if subtitle_choice else None,
            "keywords": [item["keyword"] for item in packed_items],
        },
        "evidence": {
            "confidence": confidence,
            "warning": warning,
        },
        "decisions": {**decisions, **reasons},
    }
    if current_fields is not None:
        plan["current_listing"] = _listing_comparison(scored, current_fields, plan)
    return plan


def _plan_confidence(chosen: list[dict[str, Any]]) -> str:
    if not chosen:
        return "none"
    rank = {"public-signals": 0, "mixed": 1, "measured": 2}
    lowest = min((str(item.get("confidence", "public-signals")) for item in chosen), key=lambda x: rank.get(x, 0))
    return lowest


def read_current_listing(root: str | Path, locale: str) -> dict[str, str] | None:
    metadata_root = Path(root).expanduser().resolve() / "fastlane" / "metadata" / locale
    fields: dict[str, str] = {}
    for field in ("name", "subtitle", "keywords"):
        path = metadata_root / f"{field}.txt"
        if path.exists():
            fields[field] = path.read_text(encoding="utf-8").strip()
    return fields if fields else None


def _listing_coverage(
    scored_keywords: Iterable[dict[str, Any]],
    fields: dict[str, str],
) -> tuple[float, list[dict[str, Any]]]:
    surface = set(tokens(" ".join(fields.get(key, "") for key in ("name", "subtitle", "keywords"))))
    covered: list[dict[str, Any]] = []
    for item in _ordered_candidates(scored_keywords):
        wanted = set(tokens(str(item.get("keyword", ""))))
        if wanted and wanted <= surface:
            covered.append(
                {
                    "keyword": item["keyword"],
                    "opportunity": float(item.get("opportunity", 0)),
                    "confidence": item.get("confidence", "public-signals"),
                }
            )
    return round(sum(item["opportunity"] for item in covered), 1), covered


def _listing_comparison(
    scored_keywords: Iterable[dict[str, Any]],
    current_fields: dict[str, str],
    plan: dict[str, Any],
) -> dict[str, Any]:
    items = list(scored_keywords)
    current_score, current_covered = _listing_coverage(items, current_fields)
    proposed_fields = {key: plan[key] for key in ("name", "subtitle", "keywords")}
    proposed_score, proposed_covered = _listing_coverage(items, proposed_fields)
    current_norms = {normalize_text(item["keyword"]) for item in current_covered}
    proposed_norms = {normalize_text(item["keyword"]) for item in proposed_covered}
    newly_covered = [item for item in proposed_covered if normalize_text(item["keyword"]) not in current_norms]
    lost = [item for item in current_covered if normalize_text(item["keyword"]) not in proposed_norms]
    uncovered = [item for item in _ordered_candidates(items) if normalize_text(str(item["keyword"])) not in proposed_norms]
    return {
        "current": {
            "name": current_fields.get("name", ""),
            "subtitle": current_fields.get("subtitle", ""),
            "keywords": current_fields.get("keywords", ""),
            "characters": {key: len(current_fields.get(key, "")) for key in ("name", "subtitle", "keywords")},
            "coverage_score": current_score,
            "covered_keywords": current_covered,
        },
        "proposed": {
            "coverage_score": proposed_score,
            "covered_keywords": proposed_covered,
        },
        "coverage_delta": round(proposed_score - current_score, 1),
        "newly_covered": newly_covered,
        "no_longer_covered": lost,
        "top_uncovered_after_proposal": uncovered[:20],
        "changed_fields": [
            key
            for key in ("name", "subtitle", "keywords")
            if current_fields.get(key, "") != plan[key]
        ],
    }


def write_plan(
    plan: dict[str, Any],
    root: str | Path,
    *,
    force: bool = False,
) -> list[Path]:
    metadata_root = Path(root).expanduser().resolve() / "fastlane" / "metadata" / plan["locale"]
    targets = {
        metadata_root / "name.txt": plan["name"] + "\n",
        metadata_root / "subtitle.txt": plan["subtitle"] + "\n",
        metadata_root / "keywords.txt": plan["keywords"] + "\n",
    }
    conflicts = [
        path
        for path, content in targets.items()
        if path.exists() and path.read_text(encoding="utf-8") != content
    ]
    if conflicts and not force:
        rendered = ", ".join(str(path) for path in conflicts)
        raise FileExistsError(f"refusing to overwrite existing metadata without --force: {rendered}")
    metadata_root.mkdir(parents=True, exist_ok=True)
    for path, content in targets.items():
        path.write_text(content, encoding="utf-8")
    manifest = Path(root).expanduser().resolve() / ".ergo-aso" / "plans"
    manifest.mkdir(parents=True, exist_ok=True)
    plan_path = manifest / f"{plan['country']}-latest.json"
    plan_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return [*targets.keys(), plan_path]

