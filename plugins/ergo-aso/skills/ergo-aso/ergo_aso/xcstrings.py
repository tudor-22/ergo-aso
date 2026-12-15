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

from .audit import _atoms
from .translation import ChatCompletionsTranslator, LOCALE_NAMES, ProviderConfig, TranslationError


ASC_TO_XCODE = {
    "ar-SA": "ar", "bn-BD": "bn", "ca": "ca", "cs": "cs", "da": "da",
    "de-DE": "de", "el": "el", "en-AU": "en-AU", "en-CA": "en-CA",
    "en-GB": "en-GB", "en-US": "en", "es-ES": "es", "es-MX": "es-MX",
    "fi": "fi", "fr-CA": "fr-CA", "fr-FR": "fr", "gu-IN": "gu", "he": "he",
    "hi": "hi", "hr": "hr", "hu": "hu", "id": "id", "it": "it", "ja": "ja",
    "kn-IN": "kn", "ko": "ko", "ml-IN": "ml", "mr-IN": "mr", "ms": "ms",
    "nl-NL": "nl", "no": "no", "or-IN": "or", "pa-IN": "pa", "pl": "pl",
    "pt-BR": "pt-BR", "pt-PT": "pt-PT", "ro": "ro", "ru": "ru", "sk": "sk",
    "sl-SI": "sl", "sv": "sv", "ta-IN": "ta", "te-IN": "te", "th": "th",
    "tr": "tr", "uk": "uk", "ur-PK": "ur", "vi": "vi",
    "zh-Hans": "zh-Hans", "zh-Hant": "zh-Hant",
}
XCODE_LOCALES = set(ASC_TO_XCODE.values()) | {"es-419", "en"}
XCODE_LANGUAGE_NAMES = {
    xcode: LOCALE_NAMES[asc]
    for asc, xcode in ASC_TO_XCODE.items()
}
XCODE_LANGUAGE_NAMES.update({"en": "English", "es-419": "Latin American Spanish"})


def normalize_xcode_locale(locale: str) -> str:
    value = locale.strip()
    if value in ASC_TO_XCODE:
        return ASC_TO_XCODE[value]
    if value in XCODE_LOCALES:
        return value
    raise TranslationError(f"unsupported Xcode localization: {locale}")


@dataclass
class CatalogPlan:
    path: Path
    catalog: dict[str, Any]
    source_language: str
    targets: list[str]
    entries: dict[str, dict[str, Any]]
    source_by_id: dict[str, str]
    needed: dict[str, set[str]]
    memory: dict[str, list[dict[str, str]]]
    skipped: list[dict[str, str]]


def load_catalog(path: str | Path) -> dict[str, Any]:
    catalog_path = Path(path).expanduser().resolve()
    try:
        data = json.loads(catalog_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise TranslationError(f"could not read String Catalog {catalog_path}: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("strings"), dict):
        raise TranslationError(f"{catalog_path} is not a valid .xcstrings String Catalog")
    return data


def _string_unit_value(localization: Any) -> str | None:
    if not isinstance(localization, dict):
        return None
    unit = localization.get("stringUnit")
    if isinstance(unit, dict) and isinstance(unit.get("value"), str):
        return unit["value"]
    return None


def prepare_catalog(
    path: str | Path,
    *,
    locales: list[str],
    repair_identical: bool = False,
) -> CatalogPlan:
    catalog_path = Path(path).expanduser().resolve()
    catalog = load_catalog(catalog_path)
    source_language = str(catalog.get("sourceLanguage") or "en")
    targets = list(dict.fromkeys(normalize_xcode_locale(locale) for locale in locales))
    targets = [locale for locale in targets if locale != source_language]
    needed_locales: set[str] = set()
    entries: dict[str, dict[str, Any]] = {}
    source_by_id: dict[str, str] = {}
    needed: dict[str, set[str]] = {}
    memory: dict[str, list[dict[str, str]]] = {locale: [] for locale in targets}
    skipped: list[dict[str, str]] = []
    index = 0
    for key in sorted(catalog["strings"]):
        entry = catalog["strings"][key]
        if not isinstance(entry, dict):
            skipped.append({"key": str(key), "reason": "entry is not an object"})
            continue
        localizations = entry.get("localizations") or {}
        if not isinstance(localizations, dict):
            skipped.append({"key": str(key), "reason": "localizations is not an object"})
            continue
        if any(
            isinstance(value, dict) and "variations" in value
            for value in localizations.values()
        ):
            skipped.append({"key": str(key), "reason": "plural/device variations are not auto-translated"})
            continue
        if any(
            isinstance(localizations.get(locale), dict)
            and bool(localizations.get(locale))
            and "stringUnit" not in localizations[locale]
            for locale in targets
        ):
            skipped.append(
                {"key": str(key), "reason": "target locale uses a non-stringUnit representation"}
            )
            continue
        source_localization = localizations.get(source_language)
        source_value = _string_unit_value(source_localization)
        if source_value is None:
            if source_localization is not None and "stringUnit" in source_localization:
                skipped.append({"key": str(key), "reason": "source stringUnit has no string value"})
                continue
            # String Catalog keys often are the source text when no explicit
            # source-language localization is present.
            source_value = str(key)
        if not source_value:
            skipped.append({"key": str(key), "reason": "source value is empty"})
            continue
        for locale in targets:
            existing = _string_unit_value(localizations.get(locale))
            if existing and existing.strip() and existing.strip() != source_value.strip():
                memory[locale].append({"source": source_value, "translation": existing.strip()})
        needs_translation = False
        for locale in targets:
            existing = _string_unit_value(localizations.get(locale))
            if existing is None or not existing.strip():
                needs_translation = True
            elif repair_identical and existing.strip() == source_value.strip():
                needs_translation = True
            elif (
                isinstance(localizations.get(locale), dict)
                and "variations" in localizations[locale]
            ):
                continue
        if not needs_translation:
            continue
        entry_id = f"s{index:06d}"
        index += 1
        entry_locales: set[str] = set()
        for locale in targets:
            existing = _string_unit_value(localizations.get(locale))
            if existing is None or not existing.strip() or (
                repair_identical and existing.strip() == source_value.strip()
            ):
                needed_locales.add(locale)
                entry_locales.add(locale)
        needed[entry_id] = entry_locales
        entries[entry_id] = {"key": str(key), "entry": entry, "comment": str(entry.get("comment") or "")}
        source_by_id[entry_id] = source_value
    return CatalogPlan(
        path=catalog_path,
        catalog=catalog,
        source_language=source_language,
        targets=[locale for locale in targets if locale in needed_locales],
        entries=entries,
        source_by_id=source_by_id,
        needed=needed,
        memory=memory,
        skipped=skipped,
    )


class XcstringsTranslator:
    def __init__(self, config: ProviderConfig, *, batch_size: int = 60) -> None:
        self.chat = ChatCompletionsTranslator(config)
        self.batch_size = max(1, min(100, int(batch_size)))

    def _translate_chunk(
        self,
        *,
        locale: str,
        chunk: dict[str, dict[str, str]],
        source_language: str,
        glossary: dict[str, Any],
        brand: str | None,
        existing_examples: list[dict[str, str]] | None = None,
    ) -> dict[str, str]:
        applicable: dict[str, Any] = {}
        for term, definition in glossary.items():
            if isinstance(definition, dict):
                applicable[term] = definition.get(locale, definition.get("default", definition))
            else:
                applicable[term] = definition
        messages = [
            {
                "role": "system",
                "content": (
                    "You localize user-interface strings for an Apple app. Return one strict JSON "
                    "object mapping every input id to its localized string and nothing else. Preserve "
                    "format specifiers exactly, including count and type; positional reordering is "
                    "allowed only with positional forms such as %2$@ %1$d. Preserve URLs, email "
                    "addresses, markdown/HTML tags, line breaks, numbers, and product names. Translate "
                    "by UI sense, keep labels concise, match the app's register, and use the supplied "
                    "glossary. Do not add punctuation or explanations. Keep genuine cognates unchanged."
                    " Match the established terminology and register in existing_translation_examples; "
                    "use them only as anchors for shared terms or comparable copy, never copy an "
                    "irrelevant example or an existing bad translation blindly."
                ),
            },
            {
                "role": "user",
                "content": json.dumps(
                    {
                        "target_locale": locale,
                        "target_language": XCODE_LANGUAGE_NAMES.get(locale, locale),
                        "source_language": source_language,
                        "brand": brand,
                        "glossary": applicable,
                        "existing_translation_examples": existing_examples or [],
                        "strings": chunk,
                        "output_schema": {entry_id: "localized UI string" for entry_id in chunk},
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
            },
        ]
        parsed = self.chat.complete_json(messages=messages, temperature=0.1)
        if not isinstance(parsed, dict):
            raise TranslationError("String Catalog provider response must be a JSON object")
        output: dict[str, str] = {}
        for entry_id in chunk:
            value = parsed.get(entry_id)
            if not isinstance(value, str):
                raise TranslationError(f"String Catalog response is missing string id {entry_id}")
            output[entry_id] = value.strip()
        return output

    def translate(
        self,
        *,
        locale: str,
        entries: dict[str, dict[str, str]],
        source_language: str,
        glossary: dict[str, Any] | None = None,
        brand: str | None = None,
        existing_examples: list[dict[str, str]] | None = None,
    ) -> dict[str, str]:
        output: dict[str, str] = {}
        for index in range(0, len(entries), self.batch_size):
            chunk = entries[index : index + self.batch_size]
            examples = _select_anchors(existing_examples or [], chunk, limit=24)
            output.update(
                self._translate_chunk(
                    locale=locale,
                    chunk=chunk,
                    source_language=source_language,
                    glossary=glossary or {},
                    brand=brand,
                    existing_examples=examples,
                )
            )
        return output


def _select_anchors(
    examples: list[dict[str, str]],
    chunk: dict[str, dict[str, str]],
    *,
    limit: int = 24,
) -> list[dict[str, str]]:
    if not examples or limit <= 0:
        return []
    wanted: set[str] = set()
    for entry in chunk.values():
        wanted.update(re.findall(r"[^\W_]+", entry["text"].casefold(), flags=re.UNICODE))

    def score(item: dict[str, str]) -> tuple[int, int, str]:
        source_tokens = set(
            re.findall(r"[^\W_]+", item["source"].casefold(), flags=re.UNICODE)
        )
        overlap = len(source_tokens & wanted)
        return (-overlap, len(item["source"]), item["source"])

    ranked = sorted(examples, key=score)
    relevant = [item for item in ranked if score(item)[0] < 0]
    selected = relevant[:limit]
    if len(selected) < min(limit, 8):
        seen = {(item["source"], item["translation"]) for item in selected}
        for item in ranked:
            key = (item["source"], item["translation"])
            if key in seen:
                continue
            selected.append(item)
            seen.add(key)
            if len(selected) >= min(limit, 8):
                break
    return selected[:limit]


def validate_string_translation(source: str, value: str) -> list[str]:
    errors: list[str] = []
    if not value:
        errors.append("translation is empty")
    if source.count("\n") != value.count("\n"):
        errors.append("line-break count changed")
    wanted = _atoms(source)
    actual = _atoms(value)
    for (kind, atom), count in wanted.items():
        if actual[(kind, atom)] != count:
            errors.append(
                f"protected {kind} '{atom}' appears {actual[(kind, atom)]} time(s); source has {count}"
            )
    source_numbers = re.findall(r"\d+(?:[.,]\d+)*%?", source)
    value_numbers = re.findall(r"\d+(?:[.,]\d+)*%?", value)
    for number in sorted(set(source_numbers)):
        if value_numbers.count(number) != source_numbers.count(number):
            errors.append(
                f"protected number '{number}' appears {value_numbers.count(number)} time(s); "
                f"source has {source_numbers.count(number)}"
            )
    return errors


def audit_catalog(path: str | Path) -> dict[str, Any]:
    catalog_path = Path(path).expanduser().resolve()
    catalog = load_catalog(catalog_path)
    source_language = str(catalog.get("sourceLanguage") or "en")
    findings: list[dict[str, str]] = []
    observations = 0
    skipped: list[dict[str, str]] = []
    whitelist = {"ok", "pro", "ios", "sms", "wifi", "id"}
    for key in sorted(catalog["strings"]):
        entry = catalog["strings"][key]
        if not isinstance(entry, dict):
            skipped.append({"key": str(key), "reason": "entry is not an object"})
            continue
        localizations = entry.get("localizations") or {}
        if not isinstance(localizations, dict):
            skipped.append({"key": str(key), "reason": "localizations is not an object"})
            continue
        if any(isinstance(value, dict) and "variations" in value for value in localizations.values()):
            skipped.append({"key": str(key), "reason": "plural/device variations are not audited automatically"})
            continue
        source = _string_unit_value(localizations.get(source_language))
        if source is None:
            source = str(key)
        if not source:
            continue
        for locale, localization in sorted(localizations.items()):
            if locale == source_language:
                continue
            value = _string_unit_value(localization)
            if value is None:
                continue
            observations += 1
            for message in validate_string_translation(source, value):
                if message.startswith(("protected ", "line-break", "translation is empty")):
                    code = "protected_content_changed" if message.startswith("protected ") else "structure_changed"
                else:
                    code = "validation_error"
                findings.append(
                    {
                        "severity": "error",
                        "code": code,
                        "key": str(key),
                        "locale": locale,
                        "message": message,
                    }
                )
            if value.strip() == source.strip() and source.strip().casefold() not in whitelist:
                findings.append(
                    {
                        "severity": "warning",
                        "code": "same_as_source",
                        "key": str(key),
                        "locale": locale,
                        "message": "translation is identical to the source",
                    }
                )
    errors = sum(item["severity"] == "error" for item in findings)
    warnings = sum(item["severity"] == "warning" for item in findings)
    return {
        "path": str(catalog_path),
        "source_language": source_language,
        "summary": {
            "strings": len(catalog["strings"]),
            "translations_checked": observations,
            "errors": errors,
            "warnings": warnings,
            "skipped": len(skipped),
            "ok": errors == 0,
        },
        "findings": findings,
        "skipped": skipped,
    }


def translate_catalog(
    plan: CatalogPlan,
    translator: XcstringsTranslator,
    *,
    workers: int = 4,
    glossary: dict[str, Any] | None = None,
    brand: str | None = None,
) -> dict[str, Any]:
    results: dict[str, dict[str, Any]] = {}

    def run(locale: str) -> tuple[str, dict[str, Any]]:
        try:
            locale_ids = [
                entry_id for entry_id in plan.source_by_id if locale in plan.needed.get(entry_id, set())
            ]
            raw = translator.translate(
                locale=locale,
                entries={
                    entry_id: {
                        "text": plan.source_by_id[entry_id],
                        "comment": plan.entries[entry_id]["comment"],
                    }
                    for entry_id in locale_ids
                },
                source_language=plan.source_language,
                glossary=glossary,
                brand=brand,
                existing_examples=plan.memory.get(locale, []),
            )
            validated: dict[str, str] = {}
            warnings: list[dict[str, str]] = []
            errors: list[dict[str, str]] = []
            for entry_id in locale_ids:
                source = plan.source_by_id[entry_id]
                value = raw.get(entry_id, "")
                problems = validate_string_translation(source, value)
                if problems:
                    for problem in problems:
                        errors.append(
                            {
                                "entry_id": entry_id,
                                "key": plan.entries[entry_id]["key"],
                                "message": problem,
                            }
                        )
                else:
                    validated[entry_id] = value
                    if value == source:
                        warnings.append(
                            {
                                "entry_id": entry_id,
                                "key": plan.entries[entry_id]["key"],
                                "message": "translation equals source (may be a valid cognate)",
                            }
                        )
            return locale, {
                "ok": not errors,
                "translations": validated,
                "warnings": warnings,
                "errors": errors,
            }
        except Exception as exc:
            return locale, {"ok": False, "translations": {}, "warnings": [], "errors": [{"message": str(exc)}]}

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
        "skipped": plan.skipped,
        "entry_count": len(plan.entries),
    }


def write_catalog(
    plan: CatalogPlan,
    batch: dict[str, Any],
    *,
    workspace_root: str | Path,
    partial: bool = False,
) -> dict[str, Any]:
    if not batch["ok"] and not partial:
        raise TranslationError("catalog validation failed; no file was written without partial=true")
    updated = copy.deepcopy(plan.catalog)
    applied = 0
    for locale, result in batch["locales"].items():
        if not result["ok"]:
            continue
        for entry_id, value in result["translations"].items():
            key = plan.entries[entry_id]["key"]
            entry = updated["strings"][key]
            localizations = entry.setdefault("localizations", {})
            localizations[locale] = {
                "stringUnit": {"state": "translated", "value": value}
            }
            applied += 1
    if not applied:
        return {"written": False, "applied": 0, "backup": None}
    root = Path(workspace_root).expanduser().resolve()
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    digest = hashlib.sha256(str(plan.path).encode()).hexdigest()[:10]
    backup = root / ".ergo-aso" / "backups" / "xcstrings" / timestamp / f"{digest}-{plan.path.name}"
    backup.parent.mkdir(parents=True, exist_ok=True)
    backup.write_bytes(plan.path.read_bytes())
    temporary = plan.path.with_name(f".{plan.path.name}.tmp-{os.getpid()}")
    temporary.write_text(json.dumps(updated, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(temporary, plan.path)
    return {"written": True, "applied": applied, "backup": str(backup)}

