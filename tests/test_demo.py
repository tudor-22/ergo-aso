import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from ergo_aso.cli import main
from ergo_aso.demo import create_demo
from ergo_aso.rendering import png_dimensions
from ergo_aso.store import Store


class DemoTests(unittest.TestCase):
    def test_demo_generates_complete_synthetic_workspace(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "demo"
            result = create_demo(root)
            self.assertEqual(result["run_id"], 1)
            self.assertEqual(result["preflight_status"], "WARN")
            self.assertTrue((root / ".ergo-aso" / "project.json").exists())
            self.assertTrue((root / ".ergo-aso" / "state.sqlite3").exists())
            self.assertEqual(png_dimensions(root / "iphone_1.png"), (1284, 2778))
            self.assertEqual(png_dimensions(root / "iphone_2.png"), (1284, 2778))
            for locale in ("en-US", "de-DE", "es-ES"):
                self.assertTrue((root / "fastlane" / "metadata" / locale / "name.txt").exists())
            headings = json.loads((root / "headings.json").read_text())
            self.assertEqual(len(headings["de-DE"]), 2)
            catalog = json.loads((root / "GlowUp" / "Localizable.xcstrings").read_text())
            self.assertEqual(catalog["sourceLanguage"], "en")
            self.assertTrue((root / "ergo-aso-report.html").exists())
            preflight = json.loads((root / "preflight.json").read_text())
            self.assertEqual(preflight["summary"]["fail"], 0)
            self.assertTrue(preflight["manual_steps"])
            self.assertIn("synthetic demo", (root / "DEMO_README.md").read_text())
            with Store(root / ".ergo-aso" / "state.sqlite3") as store:
                rows = store.scored_keywords(1)
                self.assertTrue(all(row["confidence"] == "measured" for row in rows))
                self.assertTrue(all(row["sources"] == ["demo-fixture"] for row in rows))
            with self.assertRaises(FileExistsError):
                create_demo(root)

    def test_cli_returns_demo_paths_as_json(self):
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory) / "demo-cli"
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                status = main(["demo", str(destination), "--json"])
            self.assertEqual(status, 0)
            result = json.loads(output.getvalue())
            self.assertEqual(result["root"], str(destination.resolve()))
            self.assertTrue(Path(result["dashboard"]).exists())


if __name__ == "__main__":
    unittest.main()

