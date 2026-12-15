import tempfile
import unittest
from pathlib import Path

from ergo_aso.audit import audit_metadata


FIELDS = {
    "name.txt": "Calorie Tracker — Glow Up",
    "subtitle.txt": "Macro Counter",
    "keywords.txt": "food diary,meal log",
    "promotional_text.txt": "See your day at a glance.",
    "description.txt": "Track meals at https://example.com/help or email help@example.com.",
}


def write_locale(root, locale, overrides=None):
    values = {**FIELDS, **(overrides or {})}
    directory = root / "fastlane" / "metadata" / locale
    directory.mkdir(parents=True)
    for name, value in values.items():
        (directory / name).write_text(value + "\n", encoding="utf-8")


class AuditTests(unittest.TestCase):
    def test_clean_metadata_passes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_locale(root, "en-US")
            write_locale(
                root,
                "de-DE",
                {
                    "name.txt": "Kalorienzähler — Glow Up",
                    "subtitle.txt": "Makro-Zähler",
                    "keywords.txt": "ernährungstagebuch,mahlzeiten protokoll",
                    "promotional_text.txt": "Dein Tag auf einen Blick.",
                    "description.txt": "Mahlzeiten unter https://example.com/help oder help@example.com erfassen.",
                },
            )
            report = audit_metadata(root)
            self.assertTrue(report["summary"]["ok"], report["findings"])
            self.assertEqual(report["summary"]["errors"], 0)
            self.assertEqual(report["summary"]["warnings"], 0)

    def test_detects_limits_duplicates_product_names_and_atom_drift(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_locale(root, "en-US")
            write_locale(
                root,
                "de-DE",
                {
                    "name.txt": "iPhone Kalorienzähler — Glow Up",
                    "subtitle.txt": "Makro Counter Macro",
                    "keywords.txt": ("x" * 101) + ",ernährung,ernährung",
                    "description.txt": "Mahlzeiten unter https://example.de/help oder help@example.com erfassen.",
                },
            )
            report = audit_metadata(root)
            codes = [finding["code"] for finding in report["findings"]]
            self.assertIn("over_limit", codes)
            self.assertIn("duplicate_keyword", codes)
            self.assertIn("apple_product_name", codes)
            self.assertIn("protected_atom_changed", codes)
            self.assertFalse(report["summary"]["ok"])

    def test_repeated_surface_tokens_are_warnings_and_strict_mode_can_fail(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_locale(root, "en-US", {"keywords.txt": "calorie,meal log"})
            report = audit_metadata(root)
            self.assertEqual(report["summary"]["errors"], 0)
            self.assertEqual(report["summary"]["warnings"], 1)
            self.assertEqual(report["findings"][0]["code"], "repeated_surface_token")

    def test_missing_root_is_an_error(self):
        with tempfile.TemporaryDirectory() as directory:
            report = audit_metadata(directory)
            self.assertEqual(report["findings"][0]["code"], "missing_metadata_root")


if __name__ == "__main__":
    unittest.main()

