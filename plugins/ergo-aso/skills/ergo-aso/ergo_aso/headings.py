from __future__ import annotations

import copy
import hashlib
import json
import os
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .audit import APPLE_PRODUCT_NAMES, SUPPORTED_LOCALES
from .translation import ChatCompletionsTranslator, LOCALE_NAMES, ProviderConfig, TranslationError
from .xcstrings import validate_string_translation


@dataclass
class HeadingsPlan:
    path: Path
    data: dict[str, list[str]]
    source_locale: str
    source_headings: list[str]
    targets: list[str]
    replace_existing: bool = False


def load_headings(path: str | Path) -> dict[str, list[str]]:
    headings_path = Path(path).expanduser().resolve()
    try:
        data = json.loads(headings_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise TranslationError(f"could not read headings JSON {headings_path}: {exc}") from exc
    if not isinstance(data, dict):
        raise TranslationError(f"{headings_path} must be a JSON object mapping locale to heading arrays")
    for locale, values in data.items():
        if not isinstance(values, list) or not all(isinstance(value, str) for value in values):
            raise TranslationError(f"{headings_path}: headings for {locale} must be an array of strings")
        if any(not value.strip() for value in values):
            raise TranslationError(f"{headings_path}: headings for {locale} contain an empty string")
    return data


def prepare_headings(
    path: str | Path,
    *,
    source_locale: str,
    locales: list[str],
    replace_existing: bool = False,
) -> HeadingsPlan:
    headings_path = Path(path).expanduser().resolve()
    data = load_headings(headings_path)
    if source_locale not in data:
        raise TranslationError(f"source locale {source_locale} is not present in {headings_path}")
    source = data[source_locale]
    if not source:
        raise TranslationError(f"source locale {source_locale} has no screenshot headings")
    targets = list(dict.fromkeys(locales))
    unsupported = [locale for locale in targets if locale not in SUPPORTED_LOCALES]
    if unsupported:
        raise TranslationError(f"unsupported App Store locale(s): {', '.join(unsupported)}")
    targets = [locale for locale in targets if locale != source_locale]
    for locale in targets:
        if locale in data and not replace_existing:
            continue
        if locale in data and len(data[locale]) != len(source):
            raise TranslationError(
                f"{locale} has {len(data[locale])} existing headings but source has {len(source)}; "
                "cannot safely replace it"
            )
    targets = [locale for locale in targets if locale not in data or replace_existing]
    return HeadingsPlan(
        path=headings_path,
        data=data,
        source_locale=source_locale,
        source_headings=list(source),
        targets=targets,
        replace_existing=replace_existing,
    )


class ScreenshotHeadingsTranslator:
    def __init__(self, config: ProviderConfig) -> None:
        self.chat = ChatCompletionsTranslator(config)

    def translate(
        self,
        *,
        locale: str,
        source_locale: str,
        headings: list[str],
        brand: str | None = None,
        glossary: dict[str, Any] | None = None,
    ) -> list[str]:
        applicable: dict[str, Any] = {}
        for term, definition in (glossary or {}).items():
            if isinstance(definition, dict):
                applicable[term] = definition.get(locale, definition.get("default", definition))
            else:
                applicable[term] = definition
        messages = [
            {
                "role": "system",
                "content": (
                    "You localize App Store screenshot headings. Return a strict JSON object "
                    "{\"headings\":[...]} with exactly the same number and order as the source. "
                    "These are short marketing keyword statements, not literal UI labels: adapt by "
                    "meaning and local search intent, anchor to the target language's App Store "
                    "vocabulary, and keep them concise enough for large display typography. Preserve "
                    "Apple product names byte-identically. Preserve URLs, emails, format placeholders, "
                    "numbers/units, and explicit line breaks. Mirror ALL-CAPS emphasis only in scripts "
                    "that have case; use natural casing for CJK, Indic, Arabic, Hebrew, and Thai. "
                    "Do not add pricing, discounts, unverifiable claims, or explanations."
                ),
            },
            {
                "role": "user",
                "content": json.dumps(
                    {
                        "source_locale": source_locale,
                        "target_locale": locale,
                        "target_language": LOCALE_NAMES.get(locale, locale),
                        "brand": brand,
                        "glossary": applicable,
                        "source_headings_in_order": headings,
                        "output_schema": {"headings": ["translated heading 1", "translated heading 2"]},
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
            },
        ]
        parsed = self.chat.complete_json(messages=messages, temperature=0.2)
        values = parsed.get("headings") if isinstance(parsed, dict) else None
        if not isinstance(values, list) or len(values) != len(headings):
            raise TranslationError(
                f"heading response for {locale} must contain exactly {len(headings)} strings"
            )
        output: list[str] = []
        for index, value in enumerate(values):
            if not isinstance(value, str):
                raise TranslationError(f"heading {index + 1} for {locale} is not a string")
            output.append(value.strip())
        return output


def validate_heading(source: str, translated: str, locale: str) -> list[str]:
    errors = validate_string_translation(source, translated)
    if len(translated) > 220:
        errors.append("translation exceeds 220 characters and is unsafe for screenshot rendering")
    for product in APPLE_PRODUCT_NAMES:
        pattern = rf"(?<!\w){re.escape(product)}(?!\w)"
        match = re.search(pattern, source, re.IGNORECASE)
        if match and match.group(0) not in translated:
            errors.append(f"Apple product name '{match.group(0)}' must remain byte-identical")
    return errors


def translate_headings(
    plan: HeadingsPlan,
    translator: ScreenshotHeadingsTranslator,
    *,
    workers: int = 4,
    brand: str | None = None,
    glossary: dict[str, Any] | None = None,
) -> dict[str, Any]:
    results: dict[str, dict[str, Any]] = {}

    def run(locale: str) -> tuple[str, dict[str, Any]]:
        try:
            values = translator.translate(
                locale=locale,
                source_locale=plan.source_locale,
                headings=plan.source_headings,
                brand=brand,
                glossary=glossary,
            )
            if len(values) != len(plan.source_headings):
                raise TranslationError(
                    f"{locale} returned {len(values)} headings; expected {len(plan.source_headings)}"
                )
            errors: list[dict[str, Any]] = []
            warnings: list[dict[str, Any]] = []
            for index, (source, value) in enumerate(zip(plan.source_headings, values), start=1):
                problems = validate_heading(source, value, locale)
                for problem in problems:
                    errors.append({"index": index, "message": problem, "source": source, "translation": value})
                if not problems and value == source:
                    warnings.append(
                        {"index": index, "message": "heading equals source (may be a valid cognate)"}
                    )
            return locale, {
                "ok": not errors,
                "headings": values,
                "errors": errors,
                "warnings": warnings,
            }
        except Exception as exc:
            return locale, {"ok": False, "headings": [], "errors": [{"message": str(exc)}], "warnings": []}

    with ThreadPoolExecutor(max_workers=max(1, min(12, workers, len(plan.targets) or 1))) as pool:
        futures = {pool.submit(run, locale): locale for locale in plan.targets}
        for future in as_completed(futures):
            locale, result = future.result()
            results[locale] = result
    ordered = {locale: results[locale] for locale in plan.targets}
    return {
        "ok": all(result["ok"] for result in ordered.values()),
        "locales": ordered,
        "succeeded": sum(result["ok"] for result in ordered.values()),
        "failed": sum(not result["ok"] for result in ordered.values()),
        "heading_count": len(plan.source_headings),
    }


def write_headings(
    plan: HeadingsPlan,
    batch: dict[str, Any],
    *,
    workspace_root: str | Path,
    partial: bool = False,
) -> dict[str, Any]:
    if not batch["ok"] and not partial:
        raise TranslationError("heading validation failed; no file was written without partial=true")
    updated = copy.deepcopy(plan.data)
    applied_locales = 0
    for locale, result in batch["locales"].items():
        if not result["ok"]:
            continue
        if locale in plan.data and not plan.replace_existing:
            continue
        updated[locale] = list(result["headings"])
        applied_locales += 1
    if not applied_locales:
        return {"written": False, "locales": 0, "backup": None}
    root = Path(workspace_root).expanduser().resolve()
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    digest = hashlib.sha256(str(plan.path).encode()).hexdigest()[:10]
    backup = root / ".ergo-aso" / "backups" / "headings" / timestamp / f"{digest}-{plan.path.name}"
    backup.parent.mkdir(parents=True, exist_ok=True)
    backup.write_bytes(plan.path.read_bytes())
    temporary = plan.path.with_name(f".{plan.path.name}.tmp-{os.getpid()}")
    temporary.write_text(json.dumps(updated, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(temporary, plan.path)
    return {"written": True, "locales": applied_locales, "backup": str(backup)}

