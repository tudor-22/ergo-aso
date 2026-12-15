from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Any

from .text import normalize_text, tokens


LIMITS = {"name": 30, "subtitle": 30, "keywords": 100, "promotional_text": 170, "description": 4000}
SUPPORTED_LOCALES = {
    "ar-SA", "bn-BD", "ca", "cs", "da", "de-DE", "el",
    "en-AU", "en-CA", "en-GB", "en-US", "es-ES", "es-MX",
    "fi", "fr-CA", "fr-FR", "gu-IN", "he", "hi", "hr", "hu",
    "id", "it", "ja", "kn-IN", "ko", "ml-IN", "mr-IN", "ms",
    "nl-NL", "no", "or-IN", "pa-IN", "pl", "pt-BR", "pt-PT",
    "ro", "ru", "sk", "sl-SI", "sv", "ta-IN", "te-IN", "th",
    "tr", "uk", "ur-PK", "vi", "zh-Hans", "zh-Hant",
}
APPLE_PRODUCT_NAMES = ("apple watch", "iphone", "ipad", "apple tv", "vision pro")
ATOM_PATTERNS = {
    "url": re.compile(r"https?://[^\s<>()]+|www\.[^\s<>()]+", re.IGNORECASE),
    "email": re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE),
    "placeholder": re.compile(r"%(?:%|(?:\d+\$)?[-+#0 ']*\d*(?:\.\d+)?(?:hh|h|ll|l|q|L|z|t|j)?[@dDuUxXoOfeEgGcCsSpaFzA])"),
}


@dataclass(frozen=True)
class Finding:
    severity: str
    code: str
    locale: str | None
    field: str | None
    message: str

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8").strip()


def _atoms(value: str) -> Counter[tuple[str, str]]:
    found: Counter[tuple[str, str]] = Counter()
    for name, pattern in ATOM_PATTERNS.items():
        for match in pattern.findall(value):
            if name == "url":
                match = match.rstrip(".,;:!?)]}。，、！？；）》】")
            found[(name, match)] += 1
    return found


def _duplicate_surface_tokens(fields: dict[str, str]) -> list[tuple[str, list[str]]]:
    locations: dict[str, set[str]] = {}
    for field in ("name", "subtitle"):
        for token in tokens(fields.get(field, "")):
            locations.setdefault(token, set()).add(field)
    for entry in fields.get("keywords", "").split(","):
        for token in tokens(entry):
            locations.setdefault(token, set()).add("keywords")
    return [(token, sorted(where)) for token, where in sorted(locations.items()) if len(where) > 1]


def audit_metadata(root: str | Path, *, source_locale: str = "en-US") -> dict[str, Any]:
    metadata_root = Path(root).expanduser().resolve() / "fastlane" / "metadata"
    findings: list[Finding] = []
    locales: list[str] = []
    if not metadata_root.is_dir():
        findings.append(Finding("error", "missing_metadata_root", None, None, f"{metadata_root} does not exist"))
        return _report(findings, locales, source_locale)

    source_fields: dict[str, str] = {}
    for directory in sorted(path for path in metadata_root.iterdir() if path.is_dir()):
        locale = directory.name
        if locale not in SUPPORTED_LOCALES:
            findings.append(Finding("warning", "unknown_locale", locale, None, "locale is not in Apple's current 50-locale list"))
        locales.append(locale)
        fields: dict[str, str] = {}
        for field, limit in LIMITS.items():
            path = directory / f"{field}.txt"
            if not path.exists():
                if field in {"name", "description"}:
                    severity = "error" if locale == source_locale else "warning"
                    findings.append(Finding(severity, "missing_field", locale, field, f"missing {field}.txt"))
                continue
            value = _read(path)
            fields[field] = value
            if len(value) > limit:
                findings.append(
                    Finding("error", "over_limit", locale, field, f"{len(value)} characters; limit is {limit}")
                )
            # Subtitle, keywords, and promotional text are valid when empty.
            if not value and field in {"name", "description"}:
                findings.append(Finding("error", "empty_field", locale, field, "field is empty"))

        if locale == source_locale:
            source_fields = fields
        for field in ("name", "subtitle"):
            lowered = fields.get(field, "").casefold()
            for product in APPLE_PRODUCT_NAMES:
                if re.search(rf"(?<!\w){re.escape(product)}(?!\w)", lowered):
                    findings.append(
                        Finding("error", "apple_product_name", locale, field, f"'{product}' belongs in the keyword field, not {field}")
                    )
        keywords = fields.get("keywords", "")
        if keywords:
            entries = keywords.split(",")
            if any(not entry.strip() for entry in entries):
                findings.append(Finding("error", "empty_keyword_token", locale, "keywords", "keyword field has an empty comma-separated entry"))
            if re.search(r",\s+", keywords):
                findings.append(Finding("warning", "wasted_keyword_space", locale, "keywords", "spaces after commas consume the 100-character budget"))
            normalized_entries = [normalize_text(entry) for entry in entries if normalize_text(entry)]
            if len(normalized_entries) != len(set(normalized_entries)):
                findings.append(Finding("error", "duplicate_keyword", locale, "keywords", "keyword field contains a duplicate entry"))
        for token, where in _duplicate_surface_tokens(fields):
            findings.append(
                Finding("warning", "repeated_surface_token", locale, None, f"'{token}' repeats across {', '.join(where)}")
            )

    if source_locale not in locales:
        findings.append(Finding("error", "missing_source_locale", source_locale, None, "source locale directory is missing"))
    elif source_fields:
        for locale in locales:
            if locale == source_locale:
                continue
            directory = metadata_root / locale
            for field, source_value in source_fields.items():
                path = directory / f"{field}.txt"
                if not path.exists():
                    continue
                value = _read(path)
                if field in {"description", "promotional_text"} and len(source_value) >= 20 and value == source_value:
                    findings.append(Finding("warning", "same_as_source", locale, field, "copy is byte-identical to the source locale"))
                wanted = _atoms(source_value)
                if not wanted:
                    continue
                actual = _atoms(value)
                for (kind, atom), count in wanted.items():
                    if actual[(kind, atom)] != count:
                        findings.append(
                            Finding(
                                "error",
                                "protected_atom_changed",
                                locale,
                                field,
                                f"{kind} '{atom}' appears {actual[(kind, atom)]} time(s); source has {count}",
                            )
                        )
    return _report(findings, locales, source_locale)


def _report(findings: list[Finding], locales: list[str], source_locale: str) -> dict[str, Any]:
    errors = sum(finding.severity == "error" for finding in findings)
    warnings = sum(finding.severity == "warning" for finding in findings)
    return {
        "summary": {
            "locales": len(locales),
            "source_locale": source_locale,
            "errors": errors,
            "warnings": warnings,
            "ok": errors == 0,
        },
        "findings": [finding.as_dict() for finding in findings],
        "limitations": "Automated checks detect structural drift; they do not prove translation quality or cultural fit.",
    }

