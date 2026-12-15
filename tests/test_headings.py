import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ergo_aso.cli import main
from ergo_aso.headings import (
    prepare_headings,
    translate_headings,
    validate_heading,
    write_headings,
)
from ergo_aso.translation import TranslationError


SOURCE = [
    "Track every calorie",
    "Sync with Apple Watch",
    "Welcome, %@",
]
GERMAN = [
    "Jede Kalorie erfassen",
    "Mit Apple Watch synchronisieren",
    "Willkommen, %@",
]
FRENCH = [
    "Suivez chaque calorie",
    "Synchronisez avec Apple Watch",
    "Bienvenue, %@",
]


def sample():
    return {"en-US": SOURCE, "de-DE": ["Bestehender Titel", "Zweiter Titel", "Dritter Titel"]}


class FakeTranslator:
    def __init__(self, bad=False, fail=()):
        self.bad = bad
        self.fail = set(fail)

    def translate(self, *, locale, source_locale, headings, brand=None, glossary=None):
        if locale in self.fail:
            return ["bad", "bad", "bad"]
        if locale == "de-DE":
            return ["Titel", "Titel", "Titel"] if self.bad else list(GERMAN)
        return list(FRENCH)


class HeadingsTests(unittest.TestCase):
    def test_validator_protects_product_placeholders_and_renderer_size(self):
        self.assertEqual(validate_heading(SOURCE[1], GERMAN[1], "de-DE"), [])
        errors = validate_heading(SOURCE[1], "Mit apple watch", "de-DE")
        self.assertTrue(any("Apple product name" in error for error in errors))
        errors = validate_heading(SOURCE[2], "Willkommen", "de-DE")
        self.assertTrue(any("protected placeholder" in error for error in errors))
        errors = validate_heading("Short", "x" * 221, "de-DE")
        self.assertTrue(any("220 characters" in error for error in errors))

    def test_prepare_fills_missing_and_explicitly_replaces_whole_arrays_only(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "headings.json"
            path.write_text(json.dumps(sample()), encoding="utf-8")
            plan = prepare_headings(path, source_locale="en-US", locales=["de-DE", "fr-FR"])
            self.assertEqual(plan.targets, ["fr-FR"])
            replaced = prepare_headings(
                path,
                source_locale="en-US",
                locales=["de-DE", "fr-FR"],
                replace_existing=True,
            )
            self.assertEqual(replaced.targets, ["de-DE", "fr-FR"])

    def test_wrong_existing_length_cannot_be_replaced(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "headings.json"
            path.write_text(json.dumps({"en-US": SOURCE, "de-DE": ["one"]}), encoding="utf-8")
            with self.assertRaises(TranslationError):
                prepare_headings(
                    path,
                    source_locale="en-US",
                    locales=["de-DE"],
                    replace_existing=True,
                )

    def test_batch_preserves_order_and_isolates_invalid_locale(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "headings.json"
            path.write_text(json.dumps({"en-US": SOURCE}), encoding="utf-8")
            plan = prepare_headings(path, source_locale="en-US", locales=["fr-FR", "de-DE"])
            batch = translate_headings(plan, FakeTranslator(bad=True), workers=2)
            self.assertEqual(list(batch["locales"]), ["fr-FR", "de-DE"])
            self.assertFalse(batch["ok"])
            self.assertEqual(batch["locales"]["fr-FR"]["headings"], FRENCH)
            self.assertFalse(batch["locales"]["de-DE"]["ok"])

    def test_atomic_write_preserves_existing_backup_and_explicit_replacement(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "headings.json"
            original = sample()
            path.write_text(json.dumps(original), encoding="utf-8")
            plan = prepare_headings(path, source_locale="en-US", locales=["de-DE", "fr-FR"])
            batch = translate_headings(plan, FakeTranslator())
            result = write_headings(plan, batch, workspace_root=root)
            self.assertTrue(result["written"])
            self.assertEqual(result["locales"], 1)
            self.assertEqual(json.loads(Path(result["backup"]).read_text()), original)
            updated = json.loads(path.read_text())
            self.assertEqual(updated["de-DE"], original["de-DE"])
            self.assertEqual(updated["fr-FR"], FRENCH)
            replacement = prepare_headings(
                path,
                source_locale="en-US",
                locales=["de-DE"],
                replace_existing=True,
            )
            replaced = translate_headings(replacement, FakeTranslator())
            write_headings(replacement, replaced, workspace_root=root)
            self.assertEqual(json.loads(path.read_text())["de-DE"], GERMAN)

    def test_failed_batch_requires_partial_and_writes_nothing_by_default(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "headings.json"
            path.write_text(json.dumps({"en-US": SOURCE}), encoding="utf-8")
            before = path.read_bytes()
            plan = prepare_headings(path, source_locale="en-US", locales=["de-DE", "fr-FR"])
            batch = translate_headings(plan, FakeTranslator(bad=True))
            with self.assertRaises(TranslationError):
                write_headings(plan, batch, workspace_root=root)
            self.assertEqual(path.read_bytes(), before)
            partial = write_headings(plan, batch, workspace_root=root, partial=True)
            self.assertTrue(partial["written"])
            updated = json.loads(path.read_text())
            self.assertIn("fr-FR", updated)
            self.assertNotIn("de-DE", updated)


class HeadingsCLITests(unittest.TestCase):
    def make_project(self, root):
        (root / "headings.json").write_text(json.dumps({"en-US": SOURCE}), encoding="utf-8")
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
        return config

    def test_cli_preview_then_atomic_write(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config = self.make_project(root)
            before = (root / "headings.json").read_bytes()
            with patch("ergo_aso.cli._headings_translator", return_value=FakeTranslator()):
                preview = io.StringIO()
                with contextlib.redirect_stdout(preview):
                    status = main(
                        [
                            "--dir", directory, "--config", str(config),
                            "localize", "headings", "--locale", "de-DE,fr-FR", "--json",
                        ]
                    )
                self.assertEqual(status, 0)
                self.assertEqual((root / "headings.json").read_bytes(), before)
                output = io.StringIO()
                with contextlib.redirect_stdout(output):
                    status = main(
                        [
                            "--dir", directory, "--config", str(config),
                            "localize", "headings", "--locale", "de-DE,fr-FR", "--write", "--json",
                        ]
                    )
            self.assertEqual(status, 0)
            result = json.loads(output.getvalue())
            self.assertTrue(result["write"]["written"])
            updated = json.loads((root / "headings.json").read_text())
            self.assertEqual(updated["de-DE"], GERMAN)
            self.assertEqual(updated["fr-FR"], FRENCH)
            self.assertTrue(Path(result["write"]["backup"]).exists())


if __name__ == "__main__":
    unittest.main()

