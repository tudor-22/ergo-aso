import contextlib
import io
import json
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path
from unittest.mock import patch

from ergo_aso.cli import main
from ergo_aso.translation import (
    ChatCompletionsTranslator,
    ProviderConfig,
    TranslationError,
    TranslationHTTPError,
    load_provider_config,
    read_metadata_fields,
    translate_locale_batch,
    validate_translation,
    write_translated_locales,
)


SOURCE = {
    "name": "Calorie Tracker — Glow Up",
    "subtitle": "Macro Counter",
    "keywords": "food diary,meal scanner",
    "promotional_text": "Track meals on Apple Watch.",
    "description": "Track 500 calories and %d meals at https://example.com/help. Email help@example.com. Works with Apple Watch.",
}


def translated(locale="de-DE"):
    if locale == "de-DE":
        return {
            "name": "Kalorienzähler — Glow Up",
            "subtitle": "Makro-Zähler",
            "keywords": " Ernährungstagebuch , Mahlzeiten Scanner ",
            "promotional_text": "Mahlzeiten auf Apple Watch erfassen.",
            "description": "Erfasse 500 Kalorien und %d Mahlzeiten unter https://example.com/help. Schreib an help@example.com. Funktioniert mit Apple Watch.",
        }
    return {
        "name": "Suivi des calories — Glow Up",
        "subtitle": "Compteur de macros",
        "keywords": "journal alimentaire,scanner de repas",
        "promotional_text": "Suivez vos repas sur Apple Watch.",
        "description": "Suivez 500 calories et %d repas sur https://example.com/help. Écrivez à help@example.com. Compatible avec Apple Watch.",
    }


class ValidationTests(unittest.TestCase):
    def test_valid_translation_normalizes_keywords_without_losing_atoms(self):
        value = translated()
        value["keywords"] = ",".join(part.strip() for part in value["keywords"].split(","))
        self.assertEqual(validate_translation(SOURCE, value, "de-DE"), [])

    def test_validation_rejects_limit_placeholder_url_and_product_drift(self):
        bad = {
            "name": "x" * 31,
            "subtitle": "",
            "keywords": "a,,b",
            "promotional_text": "Mahlzeiten auf apple watch erfassen.",
            "description": "Erfasse fünfhundert Kalorien und %s Mahlzeiten unter https://example.de/help. Schreib an help@example.com. Funktioniert mit apple watch.",
        }
        errors = validate_translation(SOURCE, bad, "de-DE")
        joined = "\n".join(errors)
        self.assertIn("exceeds the 30 limit", joined)
        self.assertIn("source is non-empty", joined)
        self.assertIn("protected url", joined)
        self.assertIn("protected placeholder", joined)
        self.assertIn("protected number '500'", joined)
        self.assertIn("Apple product name", joined)

    def test_unknown_locale_and_replacement_character_are_rejected(self):
        value = translated()
        value["description"] += " �"
        errors = validate_translation(SOURCE, value, "xx-YY")
        self.assertTrue(any("unsupported App Store locale" in error for error in errors))
        self.assertTrue(any("replacement characters" in error for error in errors))

    def test_line_breaks_and_duplicate_keyword_entries_are_detected(self):
        value = translated()
        value["description"] += "\n"
        value["keywords"] = "Diät,diät"
        errors = validate_translation(SOURCE, value, "de-DE")
        self.assertTrue(any("line-break count changed" in error for error in errors))
        self.assertTrue(any("duplicate entry" in error for error in errors))


class FakeTranslator:
    def __init__(self, fail=()):
        self.fail = set(fail)
        self.seen = set()
        self.lock = threading.Lock()

    def translate(self, *, locale, source_fields, brand=None, glossary=None):
        with self.lock:
            self.seen.add(locale)
        if locale in self.fail:
            return {**translated(), "description": "wrong https://wrong.example"}
        return translated(locale)


class BatchTests(unittest.TestCase):
    def test_batch_preserves_locale_order_and_isolates_failures(self):
        batch = translate_locale_batch(
            source_fields=SOURCE,
            locales=["fr-FR", "de-DE"],
            translator=FakeTranslator(fail={"fr-FR"}),
            workers=2,
        )
        self.assertEqual(list(batch["locales"]), ["fr-FR", "de-DE"])
        self.assertFalse(batch["ok"])
        self.assertEqual(batch["succeeded"], 1)
        self.assertEqual(batch["failed"], 1)
        self.assertFalse(batch["locales"]["fr-FR"]["ok"])
        self.assertTrue(batch["locales"]["de-DE"]["ok"])
        self.assertEqual(
            batch["locales"]["de-DE"]["fields"]["keywords"],
            "Ernährungstagebuch,Mahlzeiten Scanner",
        )

    def test_writer_refuses_conflicts_until_forced_and_never_writes_failed_locale(self):
        batch = translate_locale_batch(
            source_fields=SOURCE,
            locales=["de-DE", "fr-FR"],
            translator=FakeTranslator(fail={"fr-FR"}),
        )
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            existing = root / "fastlane" / "metadata" / "de-DE" / "name.txt"
            existing.parent.mkdir(parents=True)
            existing.write_text("old\n", encoding="utf-8")
            with self.assertRaises(FileExistsError):
                write_translated_locales(batch, root=root)
            self.assertEqual(existing.read_text(encoding="utf-8"), "old\n")
            written = write_translated_locales(batch, root=root, force=True)
            self.assertTrue(written)
            self.assertEqual(
                (root / "fastlane/metadata/de-DE/name.txt").read_text(encoding="utf-8").strip(),
                "Kalorienzähler — Glow Up",
            )
            self.assertFalse((root / "fastlane/metadata/fr-FR").exists())


class ProviderTests(unittest.TestCase):
    def test_provider_config_reads_key_file_and_hides_key_in_repr(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            key = root / "key.txt"
            key.write_text("super-secret-key\n", encoding="utf-8")
            key.chmod(0o600)
            config = root / "config.json"
            config.write_text(
                json.dumps(
                    {
                        "translation": {
                            "engine": "deepseek",
                            "api_key_path": str(key),
                            "base_url": "https://api.deepseek.com",
                            "model": "deepseek-chat",
                        }
                    }
                ),
                encoding="utf-8",
            )
            loaded = load_provider_config(config_path=config)
            self.assertEqual(loaded.api_key, "super-secret-key")
            self.assertNotIn("super-secret-key", repr(loaded))

    def test_chat_translator_request_and_fenced_json_parse(self):
        config = ProviderConfig(
            provider="openai",
            base_url="https://api.example.test/v1",
            model="test-model",
            api_key="secret",
        )
        captured = {}

        class Fake(ChatCompletionsTranslator):
            def _send(self, request: urllib.request.Request):
                captured["url"] = request.full_url
                captured["authorization"] = request.headers.get("Authorization")
                captured["payload"] = json.loads(request.data)
                return {
                    "choices": [
                        {
                            "message": {
                                "content": "```json\n" + json.dumps(translated()) + "\n```"
                            }
                        }
                    ]
                }

        result = Fake(config, sleep=lambda _: None).translate(
            locale="de-DE",
            source_fields=SOURCE,
            brand="Glow Up",
            glossary={"macro": {"de-DE": "Nährstoffziel"}},
        )
        self.assertEqual(captured["url"], "https://api.example.test/v1/chat/completions")
        self.assertEqual(captured["authorization"], "Bearer secret")
        self.assertEqual(captured["payload"]["model"], "test-model")
        self.assertEqual(captured["payload"]["response_format"], {"type": "json_object"})
        self.assertEqual(result["keywords"], "Ernährungstagebuch,Mahlzeiten Scanner")

    def test_chat_translator_retries_once_without_json_mode_on_400(self):
        config = ProviderConfig("openai", "https://api.example.test/v1", "test", "secret")
        payloads = []

        class Fallback(ChatCompletionsTranslator):
            def _send(self, request):
                payload = json.loads(request.data)
                payloads.append(payload)
                if "response_format" in payload:
                    raise TranslationHTTPError(400, "response_format unsupported")
                return {
                    "choices": [{"message": {"content": json.dumps(translated())}}]
                }

        result = Fallback(config, sleep=lambda _: None).translate(
            locale="de-DE", source_fields=SOURCE
        )
        self.assertTrue(result["name"].startswith("Kalorienzähler"))
        self.assertEqual(len(payloads), 2)
        self.assertIn("response_format", payloads[0])
        self.assertNotIn("response_format", payloads[1])


class TranslationCLITests(unittest.TestCase):
    def make_project(self, root):
        source = root / "fastlane" / "metadata" / "en-US"
        source.mkdir(parents=True)
        for field, value in SOURCE.items():
            (source / f"{field}.txt").write_text(value + "\n", encoding="utf-8")
        config = root / "config.json"
        config.write_text(
            json.dumps(
                {
                    "translation": {
                        "engine": "openai",
                        "base_url": "https://api.example.test/v1",
                        "model": "test-model",
                        "api_key_path": str(root / "key.txt"),
                    }
                }
            ),
            encoding="utf-8",
        )
        (root / "key.txt").write_text("secret\n", encoding="utf-8")
        (root / "key.txt").chmod(0o600)
        return config

    def test_cli_preview_and_write_validated_locales(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config = self.make_project(root)
            output = io.StringIO()
            with patch("ergo_aso.cli._translation_translator", return_value=FakeTranslator()):
                with contextlib.redirect_stdout(output):
                    status = main(
                        [
                            "--dir", directory, "--config", str(config), "translate",
                            "--locale", "de-DE,fr-FR", "--write", "--json",
                        ]
                    )
            self.assertEqual(status, 0)
            result = json.loads(output.getvalue())
            self.assertTrue(result["ok"])
            self.assertEqual(result["succeeded"], 2)
            self.assertTrue((root / "fastlane/metadata/de-DE/name.txt").exists())
            self.assertTrue((root / "fastlane/metadata/fr-FR/name.txt").exists())
            self.assertTrue((root / ".ergo-aso/translations/en-US-latest.json").exists())

    def test_cli_validation_failure_writes_nothing_without_partial(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config = self.make_project(root)
            output = io.StringIO()
            with patch("ergo_aso.cli._translation_translator", return_value=FakeTranslator(fail={"fr-FR"})):
                with contextlib.redirect_stdout(output):
                    status = main(
                        [
                            "--dir", directory, "--config", str(config), "translate",
                            "--locale", "de-DE,fr-FR", "--write", "--json",
                        ]
                    )
            self.assertEqual(status, 1)
            result = json.loads(output.getvalue())
            self.assertIn("write_error", result)
            self.assertFalse((root / "fastlane/metadata/de-DE").exists())
            self.assertFalse((root / "fastlane/metadata/fr-FR").exists())


if __name__ == "__main__":
    unittest.main()

