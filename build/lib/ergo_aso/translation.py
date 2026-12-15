from __future__ import annotations

import json
import os
import re
import stat
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from .audit import APPLE_PRODUCT_NAMES, LIMITS, SUPPORTED_LOCALES, _atoms
from .text import normalize_text


LOCALE_NAMES = {
    "ar-SA": "Arabic (Saudi Arabia)", "bn-BD": "Bengali (Bangladesh)",
    "ca": "Catalan", "cs": "Czech", "da": "Danish", "de-DE": "German",
    "el": "Greek", "en-AU": "English (Australia)", "en-CA": "English (Canada)",
    "en-GB": "English (United Kingdom)", "en-US": "English (United States)",
    "es-ES": "Spanish (Spain)", "es-MX": "Spanish (Mexico)", "fi": "Finnish",
    "fr-CA": "French (Canada)", "fr-FR": "French (France)", "gu-IN": "Gujarati",
    "he": "Hebrew", "hi": "Hindi", "hr": "Croatian", "hu": "Hungarian",
    "id": "Indonesian", "it": "Italian", "ja": "Japanese", "kn-IN": "Kannada",
    "ko": "Korean", "ml-IN": "Malayalam", "mr-IN": "Marathi", "ms": "Malay",
    "nl-NL": "Dutch", "no": "Norwegian", "or-IN": "Odia", "pa-IN": "Punjabi",
    "pl": "Polish", "pt-BR": "Portuguese (Brazil)", "pt-PT": "Portuguese (Portugal)",
    "ro": "Romanian", "ru": "Russian", "sk": "Slovak", "sl-SI": "Slovenian",
    "sv": "Swedish", "ta-IN": "Tamil", "te-IN": "Telugu", "th": "Thai",
    "tr": "Turkish", "uk": "Ukrainian", "ur-PK": "Urdu", "vi": "Vietnamese",
    "zh-Hans": "Simplified Chinese", "zh-Hant": "Traditional Chinese",
}
REQUIRED_FIELDS = {"name", "description"}


class TranslationError(RuntimeError):
    pass


class TranslationHTTPError(TranslationError):
    def __init__(self, status: int, message: str) -> None:
        self.status = status
        super().__init__(message)


@dataclass
class ProviderConfig:
    provider: str
    base_url: str
    model: str
    api_key: str = field(repr=False)
    timeout: float = 80.0
    retries: int = 2


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise TranslationError(f"could not read JSON at {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise TranslationError(f"{path} must contain a JSON object")
    return value


def load_provider_config(
    *,
    config_path: Path,
    provider: str | None = None,
    base_url: str | None = None,
    model: str | None = None,
    key_file: str | None = None,
    timeout: float | None = None,
    environ: dict[str, str] | None = None,
) -> ProviderConfig:
    env = os.environ if environ is None else environ
    raw = _read_json(config_path.expanduser())
    section = raw.get("translation") or {}
    if not isinstance(section, dict):
        raise TranslationError("translation in Ergo config must be an object")
    selected = (provider or env.get("ERGO_TRANSLATION_PROVIDER") or section.get("engine") or "").lower()
    if selected not in {"deepseek", "openai"}:
        if selected in {"codex", "subagents", ""}:
            raise TranslationError(
                "the executable translator needs an OpenAI-compatible API; pass --provider deepseek/openai "
                "or use the Codex localization workflow for engine=codex"
            )
        raise TranslationError(f"unsupported translation provider: {selected}")
    resolved_base = (
        base_url
        or env.get("ERGO_TRANSLATION_BASE_URL")
        or section.get("base_url")
        or ("https://api.deepseek.com" if selected == "deepseek" else "https://api.openai.com/v1")
    )
    resolved_model = model or env.get("ERGO_TRANSLATION_MODEL") or section.get("model")
    if not resolved_model:
        resolved_model = "deepseek-chat" if selected == "deepseek" else "gpt-4.1-mini"
    env_key = "DEEPSEEK_API_KEY" if selected == "deepseek" else "OPENAI_API_KEY"
    api_key = env.get(env_key) or env.get("ERGO_TRANSLATION_API_KEY")
    key_path = key_file or env.get("ERGO_TRANSLATION_KEY_FILE") or section.get("api_key_path")
    if not api_key and key_path:
        path = Path(str(key_path)).expanduser()
        if not path.is_file():
            raise TranslationError(f"translation API key file not found at {path}")
        try:
            mode = stat.S_IMODE(path.stat().st_mode)
        except OSError:
            mode = 0
        if mode & 0o077:
            raise TranslationError(
                f"translation API key file permissions are too open ({mode:o}); run: chmod 600 {path}"
            )
        api_key = path.read_text(encoding="utf-8").strip()
    if not api_key:
        raise TranslationError(
            f"no {selected} API key; configure translation.api_key_path or set {env_key}"
        )
    return ProviderConfig(
        provider=selected,
        base_url=str(resolved_base).rstrip("/"),
        model=str(resolved_model),
        api_key=api_key,
        timeout=float(timeout if timeout is not None else section.get("timeout") or 80.0),
        retries=max(0, min(5, int(section.get("retries", 2)))),
    )


def read_metadata_fields(root: str | Path, locale: str) -> dict[str, str]:
    directory = Path(root).expanduser().resolve() / "fastlane" / "metadata" / locale
    fields: dict[str, str] = {}
    for field in LIMITS:
        path = directory / f"{field}.txt"
        if path.exists():
            value = path.read_text(encoding="utf-8").strip()
            if value:
                if field == "keywords":
                    value = ",".join(
                        " ".join(entry.split()) for entry in value.split(",") if entry.strip()
                    )
                fields[field] = value
    missing = REQUIRED_FIELDS - fields.keys()
    if missing:
        raise TranslationError(
            f"{locale} is missing required source fields: {', '.join(sorted(missing))}"
        )
    return fields


def _normalize_translation(source_fields: dict[str, str], translated: dict[str, Any]) -> dict[str, str]:
    if not isinstance(translated, dict):
        raise TranslationError("translation response must be a JSON object")
    output: dict[str, str] = {}
    for field in source_fields:
        value = translated.get(field)
        if not isinstance(value, str):
            raise TranslationError(f"translation response is missing string field '{field}'")
        value = value.strip()
        if field == "keywords":
            entries = [" ".join(entry.split()) for entry in value.split(",") if entry.strip()]
            value = ",".join(entries)
        output[field] = value
    return output


def validate_translation(
    source_fields: dict[str, str],
    translated: dict[str, str],
    locale: str,
) -> list[str]:
    errors: list[str] = []
    if locale not in SUPPORTED_LOCALES:
        errors.append(f"unsupported App Store locale: {locale}")
    for field, source in source_fields.items():
        value = translated.get(field, "")
        if field in REQUIRED_FIELDS and not value:
            errors.append(f"{field}: translated field is empty")
        elif source and not value and field != "promotional_text":
            errors.append(f"{field}: source is non-empty but translation is empty")
        if len(value) > LIMITS[field]:
            errors.append(f"{field}: {len(value)} characters exceeds the {LIMITS[field]} limit")
        if "\ufffd" in value:
            errors.append(f"{field}: contains Unicode replacement characters")
        if source.count("\n") != value.count("\n"):
            errors.append(
                f"{field}: line-break count changed from {source.count(chr(10))} to {value.count(chr(10))}"
            )
        wanted = _atoms(source)
        actual = _atoms(value)
        for (kind, atom), count in wanted.items():
            if actual[(kind, atom)] != count:
                errors.append(
                    f"{field}: protected {kind} '{atom}' appears {actual[(kind, atom)]} time(s); source has {count}"
                )
        source_numbers = re.findall(r"\d+(?:[.,]\d+)*%?", source)
        value_numbers = re.findall(r"\d+(?:[.,]\d+)*%?", value)
        for number in sorted(set(source_numbers)):
            if value_numbers.count(number) != source_numbers.count(number):
                errors.append(
                    f"{field}: protected number '{number}' appears {value_numbers.count(number)} "
                    f"time(s); source has {source_numbers.count(number)}"
                )
        for product in APPLE_PRODUCT_NAMES:
            pattern = rf"(?<!\w){re.escape(product)}(?!\w)"
            match = re.search(pattern, source, re.IGNORECASE)
            if match and match.group(0) not in value:
                errors.append(
                    f"{field}: Apple product name '{match.group(0)}' must remain byte-identical"
                )
        if field == "keywords" and re.search(r",\s+", value):
            errors.append("keywords: remove spaces after commas to preserve the character budget")
        if field == "keywords" and any(not part.strip() for part in value.split(",")):
            errors.append("keywords: empty comma-separated entry")
        if field == "keywords":
            entries = [normalize_text(part) for part in value.split(",") if normalize_text(part)]
            if len(entries) != len(set(entries)):
                errors.append("keywords: translated field contains a duplicate entry")
    return errors


def _system_prompt() -> str:
    return (
        "You are an expert App Store Optimization localizer. Return one strict JSON object and no "
        "markdown. Translate/adapt every source field for the requested locale. Keep the meaning, "
        "brand positioning, and search intent. Name and subtitle must lead with the localized search "
        "term rather than a literal slogan. Keywords must be faithful adaptations of the source "
        "concepts—not invented topics, geo filler, or a word dump—and must be comma-separated with "
        "no spaces after commas. Description and promotional text translate by meaning, never word "
        "for word. Preserve URLs, email addresses, printf format specifiers, numbers/units, and Apple "
        "product names byte-identically. Follow the glossary and locale-specific meaning. Obey every "
        "hard character limit. Never add pricing, discounts, or claims that the source does not make. "
        "For non-Latin scripts, use natural local-script search vocabulary; keep the brand form "
        "consistent across fields."
    )


def _user_prompt(
    *,
    locale: str,
    source_fields: dict[str, str],
    brand: str | None,
    glossary: dict[str, Any] | None,
) -> str:
    applicable_glossary: dict[str, Any] = {}
    for term, definition in (glossary or {}).items():
        if isinstance(definition, dict):
            value = definition.get(locale, definition.get("default", definition))
            applicable_glossary[term] = value
        else:
            applicable_glossary[term] = definition
    return json.dumps(
        {
            "target_locale": locale,
            "target_language": LOCALE_NAMES.get(locale, locale),
            "brand": brand,
            "hard_character_limits": {field: LIMITS[field] for field in source_fields},
            "glossary_and_sense_context": applicable_glossary,
            "source_fields": source_fields,
            "output_schema": {field: "localized string" for field in source_fields},
        },
        ensure_ascii=False,
        indent=2,
    )


class ChatCompletionsTranslator:
    def __init__(
        self,
        config: ProviderConfig,
        *,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.config = config
        self.sleep = sleep

    def _send(self, request: urllib.request.Request) -> dict[str, Any]:
        last_error: Exception | None = None
        for attempt in range(self.config.retries + 1):
            try:
                with urllib.request.urlopen(request, timeout=self.config.timeout) as response:
                    payload = response.read().decode("utf-8")
                    parsed = json.loads(payload)
                    if not isinstance(parsed, dict):
                        raise TranslationError("translation provider returned a non-object response")
                    return parsed
            except urllib.error.HTTPError as exc:
                body = exc.read().decode("utf-8", errors="replace")[:1000]
                last_error = TranslationHTTPError(
                    exc.code, f"translation provider returned HTTP {exc.code}: {body}"
                )
                if exc.code not in {429, 500, 502, 503, 504} or attempt == self.config.retries:
                    raise last_error from exc
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
                last_error = exc
                if attempt == self.config.retries:
                    break
            self.sleep(0.8 * (2**attempt))
        raise TranslationError(f"translation provider request failed: {last_error}") from last_error

    def translate(
        self,
        *,
        locale: str,
        source_fields: dict[str, str],
        brand: str | None = None,
        glossary: dict[str, Any] | None = None,
    ) -> dict[str, str]:
        messages = [
            {"role": "system", "content": _system_prompt()},
            {
                "role": "user",
                "content": _user_prompt(
                    locale=locale,
                    source_fields=source_fields,
                    brand=brand,
                    glossary=glossary,
                ),
            },
        ]
        parsed = self.complete_json(messages=messages, temperature=0.2)
        return _normalize_translation(source_fields, parsed)

    def complete_json(
        self,
        *,
        messages: list[dict[str, str]],
        temperature: float = 0.2,
    ) -> Any:
        endpoint = self.config.base_url + "/chat/completions"
        payload = {
            "model": self.config.model,
            "temperature": temperature,
            "response_format": {"type": "json_object"},
            "messages": messages,
        }

        def send(current_payload: dict[str, Any]) -> dict[str, Any]:
            request = urllib.request.Request(
                endpoint,
                data=json.dumps(current_payload, ensure_ascii=False).encode("utf-8"),
                headers={
                    "Authorization": f"Bearer {self.config.api_key}",
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                    "User-Agent": "ErgoASO/translation",
                },
                method="POST",
            )
            return self._send(request)

        try:
            response = send(payload)
        except TranslationHTTPError as exc:
            if exc.status != 400 or "response_format" not in payload:
                raise
            # Some OpenAI-compatible services implement chat completions but
            # reject OpenAI's response_format extension. Retry once without it;
            # strict JSON parsing and validation still guard the result.
            fallback = {key: value for key, value in payload.items() if key != "response_format"}
            response = send(fallback)
        try:
            content = response["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise TranslationError("translation provider response is missing choices[0].message.content") from exc
        if not isinstance(content, str):
            raise TranslationError("translation provider returned non-text content")
        clean = content.strip()
        if clean.startswith("```"):
            clean = re.sub(r"^```(?:json)?\s*", "", clean, flags=re.IGNORECASE)
            clean = re.sub(r"\s*```$", "", clean)
        try:
            parsed = json.loads(clean)
        except json.JSONDecodeError as exc:
            raise TranslationError(f"translation provider returned invalid JSON: {exc}") from exc
        return parsed


def translate_locale_batch(
    *,
    source_fields: dict[str, str],
    locales: list[str],
    translator: Any,
    brand: str | None = None,
    glossary: dict[str, Any] | None = None,
    workers: int = 4,
) -> dict[str, Any]:
    clean_locales = list(dict.fromkeys(locales))
    results: dict[str, dict[str, Any]] = {}

    def run(locale: str) -> tuple[str, dict[str, Any]]:
        try:
            translated = _normalize_translation(
                source_fields,
                translator.translate(
                    locale=locale,
                    source_fields=source_fields,
                    brand=brand,
                    glossary=glossary,
                ),
            )
            errors = validate_translation(source_fields, translated, locale)
            warnings = [
                f"{field}: translation equals source (may be a valid cognate or locale variant)"
                for field, source_value in source_fields.items()
                if source_value and translated.get(field) == source_value
            ]
            return locale, {
                "ok": not errors,
                "fields": translated,
                "errors": errors,
                "warnings": warnings,
                "characters": {field: len(value) for field, value in translated.items()},
            }
        except Exception as exc:
            return locale, {
                "ok": False,
                "fields": {},
                "errors": [str(exc)],
                "warnings": [],
                "characters": {},
            }

    with ThreadPoolExecutor(max_workers=max(1, min(12, workers, len(clean_locales) or 1))) as pool:
        futures = {pool.submit(run, locale): locale for locale in clean_locales}
        for future in as_completed(futures):
            locale, value = future.result()
            results[locale] = value
    ordered = {locale: results[locale] for locale in clean_locales}
    return {
        "ok": all(item["ok"] for item in ordered.values()),
        "locales": ordered,
        "succeeded": sum(item["ok"] for item in ordered.values()),
        "failed": sum(not item["ok"] for item in ordered.values()),
    }


def write_translated_locales(
    batch: dict[str, Any],
    *,
    root: str | Path,
    force: bool = False,
) -> list[Path]:
    metadata_root = Path(root).expanduser().resolve() / "fastlane" / "metadata"
    planned: list[tuple[Path, str]] = []
    conflicts: list[Path] = []
    for locale, result in batch["locales"].items():
        if not result["ok"]:
            continue
        directory = metadata_root / locale
        for field, value in result["fields"].items():
            path = directory / f"{field}.txt"
            content = value + "\n"
            if path.exists() and path.read_text(encoding="utf-8") != content:
                conflicts.append(path)
            planned.append((path, content))
    if conflicts and not force:
        raise FileExistsError(
            "refusing to overwrite existing translations without --force: "
            + ", ".join(str(path) for path in conflicts[:8])
        )
    written: list[Path] = []
    for path, content in planned:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(f".{path.name}.tmp-{os.getpid()}")
        temporary.write_text(content, encoding="utf-8")
        os.replace(temporary, path)
        written.append(path)
    return written

