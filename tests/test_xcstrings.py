import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ergo_aso.cli import main
from ergo_aso.translation import TranslationError
from ergo_aso.xcstrings import (
    _select_anchors,
    audit_catalog,
    normalize_xcode_locale,
    prepare_catalog,
    translate_catalog,
    validate_string_translation,
    write_catalog,
)


def sample_catalog():
    return {
        "sourceLanguage": "en",
        "version": "1.0",
        "strings": {
            "Settings": {
                "comment": "Navigation title",
                "extractionState": "manual",
            },
            "Welcome, %@!": {
                "comment": "Greeting",
                "localizations": {
                    "en": {"stringUnit": {"state": "translated", "value": "Welcome, %@!"}}
                },
            },
            "Delete %d items": {
                "comment": "Confirmation title",
                "localizations": {
                    "en": {"stringUnit": {"state": "translated", "value": "Delete %d items"}}
                },
            },
            "Existing": {
                "localizations": {
                    "en": {"stringUnit": {"state": "translated", "value": "Existing"}},
                    "de": {"stringUnit": {"state": "translated", "value": "Bestehend"}},
                }
            },
            "Plural %d": {
                "localizations": {
                    "en": {
                        "variations": {
                            "plural": {
                                "one": {"stringUnit": {"state": "translated", "value": "Plural %d"}}
                            }
                        }
                    }
                }
            },
        },
    }


GERMAN = {
    "Settings": "Einstellungen",
    "Welcome, %@!": "Willkommen, %@!",
    "Delete %d items": "%d Einträge löschen",
    "Existing": "Vorhanden",
    "Plural %d": "Plural %d",
}
FRENCH = {
    "Settings": "Réglages",
    "Welcome, %@!": "Bienvenue, %@ !",
    "Delete %d items": "Supprimer %d éléments",
    "Existing": "Existant",
    "Plural %d": "Pluriel %d",
}


class FakeCatalogTranslator:
    def __init__(self, bad_placeholder=False):
        self.bad_placeholder = bad_placeholder

    def translate(
        self, *, locale, entries, source_language, glossary=None, brand=None, existing_examples=None
    ):
        table = GERMAN if locale == "de" else FRENCH
        output = {entry_id: table[row["text"]] for entry_id, row in entries.items()}
        if self.bad_placeholder and locale == "de":
            for entry_id, row in entries.items():
                if row["text"] == "Welcome, %@!":
                    output[entry_id] = "Willkommen!"
        return output


class XcstringsTests(unittest.TestCase):
    def test_locale_mapping_accepts_asc_and_native_xcode_codes(self):
        self.assertEqual(normalize_xcode_locale("de-DE"), "de")
        self.assertEqual(normalize_xcode_locale("zh-Hans"), "zh-Hans")
        self.assertEqual(normalize_xcode_locale("pt-BR"), "pt-BR")
        with self.assertRaises(TranslationError):
            normalize_xcode_locale("xx-YY")

    def test_prepare_only_fills_missing_locales_and_preserves_existing_variations(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "Localizable.xcstrings"
            path.write_text(json.dumps(sample_catalog()), encoding="utf-8")
            plan = prepare_catalog(path, locales=["de-DE", "fr-FR"])
            self.assertEqual(plan.targets, ["de", "fr"])
            self.assertEqual(len(plan.entries), 4)
            texts = set(plan.source_by_id.values())
            self.assertIn("Settings", texts)
            self.assertIn("Existing", texts)
            self.assertFalse(any(text.startswith("Plural") for text in texts))
            self.assertEqual(plan.skipped[0]["key"], "Plural %d")
            self.assertEqual(plan.source_by_id["s000000"], "Delete %d items")
            self.assertEqual(
                plan.memory["de"],
                [{"source": "Existing", "translation": "Bestehend"}],
            )

    def test_relevant_shipped_translations_are_selected_as_anchors(self):
        examples = [
            {"source": "Delete item", "translation": "Element löschen"},
            {"source": "Settings", "translation": "Einstellungen"},
            {"source": "Delete all items now", "translation": "Alle Elemente jetzt löschen"},
        ]
        selected = _select_anchors(
            examples,
            {"s1": {"text": "Delete selected items", "comment": ""}},
            limit=2,
        )
        self.assertEqual(selected[0]["source"], "Delete all items now")
        self.assertIn("Delete item", [item["source"] for item in selected])

    def test_translation_validation_catches_placeholder_and_line_break_drift(self):
        self.assertEqual(validate_string_translation("Hello %@, %d new", "Hallo %@, %d neu"), [])
        errors = validate_string_translation("Hello\nWorld", "Hallo Welt")
        self.assertTrue(any("line-break count changed" in error for error in errors))

    def test_placeholder_drift_is_detected(self):
        errors = validate_string_translation("Welcome, %@!", "Willkommen!")
        self.assertTrue(any("%@" in error for error in errors))

    def test_batch_validation_and_safe_atomic_merge_with_backup(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "Localizable.xcstrings"
            original = sample_catalog()
            path.write_text(json.dumps(original), encoding="utf-8")
            plan = prepare_catalog(path, locales=["de", "fr"])
            batch = translate_catalog(plan, FakeCatalogTranslator(), workers=2)
            self.assertTrue(batch["ok"])
            result = write_catalog(plan, batch, workspace_root=root)
            self.assertTrue(result["written"])
            self.assertEqual(result["applied"], 7)  # 4 German + 3 French for the already-German key
            self.assertTrue(Path(result["backup"]).exists())
            self.assertEqual(json.loads(Path(result["backup"]).read_text()), original)
            updated = json.loads(path.read_text())
            self.assertEqual(
                updated["strings"]["Settings"]["localizations"]["de"]["stringUnit"]["value"],
                "Einstellungen",
            )
            self.assertEqual(
                updated["strings"]["Existing"]["localizations"]["de"]["stringUnit"]["value"],
                "Bestehend",
            )
            self.assertEqual(
                updated["strings"]["Existing"]["localizations"]["fr"]["stringUnit"]["value"],
                "Existant",
            )
            self.assertIn("variations", updated["strings"]["Plural %d"]["localizations"]["en"])
            self.assertNotIn("fr", updated["strings"]["Plural %d"]["localizations"])

    def test_failed_locale_writes_nothing_unless_partial_is_explicit(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "Localizable.xcstrings"
            path.write_text(json.dumps(sample_catalog()), encoding="utf-8")
            before = path.read_bytes()
            plan = prepare_catalog(path, locales=["de", "fr"])
            batch = translate_catalog(plan, FakeCatalogTranslator(bad_placeholder=True), workers=2)
            self.assertFalse(batch["ok"])
            with self.assertRaises(TranslationError):
                write_catalog(plan, batch, workspace_root=root)
            self.assertEqual(path.read_bytes(), before)
            partial = write_catalog(plan, batch, workspace_root=root, partial=True)
            self.assertTrue(partial["written"])
            updated = json.loads(path.read_text())
            self.assertIn("fr", updated["strings"]["Settings"]["localizations"])
            self.assertNotIn("de", updated["strings"]["Settings"]["localizations"])

    def test_audit_existing_catalog_finds_protected_content_and_identity_defects(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "Localizable.xcstrings"
            data = sample_catalog()
            data["strings"]["Welcome, %@!"]["localizations"]["de"] = {
                "stringUnit": {"state": "translated", "value": "Willkommen!"}
            }
            data["strings"]["Settings"]["localizations"] = {
                "en": {"stringUnit": {"state": "translated", "value": "Settings"}},
                "de": {"stringUnit": {"state": "translated", "value": "Settings"}},
            }
            path.write_text(json.dumps(data), encoding="utf-8")
            report = audit_catalog(path)
            self.assertEqual(report["summary"]["errors"], 1)
            self.assertEqual(report["summary"]["warnings"], 1)
            self.assertEqual(report["findings"][0]["code"], "same_as_source")
            self.assertEqual(report["findings"][1]["code"], "protected_content_changed")


class XcstringsCLITests(unittest.TestCase):
    def make_project(self, root):
        path = root / "MyApp" / "Localizable.xcstrings"
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps(sample_catalog()), encoding="utf-8")
        config = root / "config.json"
        config.write_text(
            json.dumps(
                {
                    "translation": {
                        "engine": "openai",
                        "base_url": "https://api.example.test/v1",
                        "model": "test",
                        "api_key_path": str(root / "key.txt"),
                    }
                }
            ),
            encoding="utf-8",
        )
        (root / "key.txt").write_text("secret\n", encoding="utf-8")
        (root / "key.txt").chmod(0o600)
        return path, config

    def test_cli_previews_then_writes_with_backup(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path, config = self.make_project(root)
            before = path.read_bytes()
            with patch("ergo_aso.cli._xcstrings_translator", return_value=FakeCatalogTranslator()):
                preview = io.StringIO()
                with contextlib.redirect_stdout(preview):
                    status = main(
                        [
                            "--dir", directory, "--config", str(config), "localize", "xcstrings",
                            "--locale", "de-DE,fr-FR", "--json",
                        ]
                    )
                self.assertEqual(status, 0)
                self.assertEqual(path.read_bytes(), before)
                written = io.StringIO()
                with contextlib.redirect_stdout(written):
                    status = main(
                        [
                            "--dir", directory, "--config", str(config), "localize", "xcstrings",
                            "--locale", "de-DE,fr-FR", "--write", "--json",
                        ]
                    )
            self.assertEqual(status, 0)
            result = json.loads(written.getvalue())
            self.assertTrue(result["ok"])
            self.assertTrue(result["catalogs"][0]["write"]["written"])
            updated = json.loads(path.read_text())
            self.assertEqual(
                updated["strings"]["Settings"]["localizations"]["de"]["stringUnit"]["value"],
                "Einstellungen",
            )
            self.assertTrue(Path(result["catalogs"][0]["write"]["backup"]).exists())

    def test_audit_xcstrings_cli_returns_failure_on_protected_drift(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path, _ = self.make_project(root)
            data = json.loads(path.read_text())
            data["strings"]["Welcome, %@!"]["localizations"]["de"] = {
                "stringUnit": {"state": "translated", "value": "Willkommen!"}
            }
            path.write_text(json.dumps(data), encoding="utf-8")
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                status = main(["--dir", directory, "audit", "xcstrings", str(path), "--json"])
            self.assertEqual(status, 1)
            result = json.loads(output.getvalue())
            self.assertFalse(result["ok"])
            self.assertEqual(result["catalogs"][0]["summary"]["errors"], 1)


if __name__ == "__main__":
    unittest.main()

