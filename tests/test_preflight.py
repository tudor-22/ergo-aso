import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from ergo_aso.cli import main
from ergo_aso.preflight import render_preflight_markdown, run_preflight
from ergo_aso.store import Store
from ergo_aso.workspace import create_workspace


def write_metadata(root, locale, fields):
    directory = root / "fastlane" / "metadata" / locale
    directory.mkdir(parents=True, exist_ok=True)
    for field, value in fields.items():
        (directory / f"{field}.txt").write_text(value + "\n", encoding="utf-8")


class PreflightTests(unittest.TestCase):
    def build_complete_workspace(self, root):
        workspace = create_workspace(
            root,
            app_id="123",
            brand="Habit Loop",
            concept="habit tracker",
            country="us",
            seeds=["habit tracker"],
        )
        with Store(workspace.db_path) as store:
            run_id = store.save_research(
                country="us",
                seeds=["habit tracker"],
                concept="habit tracker",
                app_id="123",
                params={},
                records=[
                    {
                        "keyword": "habit tracker",
                        "hint_rank": 0,
                        "search_count": 2,
                        "own_rank": 1,
                        "saturation": 50,
                        "incumbent_strength": 30,
                        "rating_counts": [100],
                        "results": [],
                        "auto_demand": 100,
                        "auto_winnability": 100,
                        "auto_fit": 95,
                    }
                ],
            )
            store.add_metrics(
                run_id,
                [{"keyword": "habit tracker", "popularity": 82, "difficulty": 20, "relevance": 95}],
                source="apple-ads",
            )
        write_metadata(
            root,
            "en-US",
            {
                "name": "Habit Tracker — Habit Loop",
                "keywords": "",
                "description": "Track habits at https://example.com/help.",
            },
        )
        write_metadata(
            root,
            "de-DE",
            {
                "name": "Gewohnheiten — Habit Loop",
                "keywords": "gewohnheit",
                "description": "Gewohnheiten unter https://example.com/help verfolgen.",
            },
        )
        (root / "headings.json").write_text(
            json.dumps({"en-US": ["Track habits"], "de-DE": ["Gewohnheiten verfolgen"]}),
            encoding="utf-8",
        )
        for locale in ("en-US", "de-DE"):
            rendered = root / "out" / locale
            rendered.mkdir(parents=True)
            (rendered / "iphone_1.png").write_bytes(b"png")
        catalog = root / "MyApp" / "Localizable.xcstrings"
        catalog.parent.mkdir(parents=True)
        catalog.write_text(
            json.dumps(
                {
                    "sourceLanguage": "en",
                    "version": "1.0",
                    "strings": {
                        "Settings": {
                            "localizations": {
                                "en": {"stringUnit": {"state": "translated", "value": "Settings"}},
                                "de": {"stringUnit": {"state": "translated", "value": "Einstellungen"}},
                            }
                        }
                    },
                }
            ),
            encoding="utf-8",
        )

    def test_complete_workspace_passes_all_selected_locale_checks(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.build_complete_workspace(root)
            report = run_preflight(root, locales=["en-US", "de-DE"])
            self.assertEqual(report["status"], "PASS", report["checks"])
            self.assertEqual(report["summary"]["fail"], 0)
            self.assertEqual(report["summary"]["warn"], 0)
            names = {(item["category"], item["name"]): item["status"] for item in report["checks"]}
            self.assertEqual(names[("research", "Demand provenance")], "PASS")
            self.assertEqual(names[("screenshots", "Rendered output")], "PASS")
            self.assertEqual(names[("in-app", "String Catalog coverage")], "PASS")
            self.assertTrue(report["manual_steps"])

    def test_missing_metadata_and_heading_mismatch_are_failures_with_warnings(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            create_workspace(root, brand="Demo", country="us")
            (root / "headings.json").write_text(
                json.dumps({"en-US": ["One", "Two"], "de-DE": ["Eins"]}),
                encoding="utf-8",
            )
            report = run_preflight(root, locales=["en-US", "de-DE"])
            self.assertEqual(report["status"], "FAIL")
            statuses = {(item["category"], item["name"]): item["status"] for item in report["checks"]}
            self.assertEqual(statuses[("metadata", "Metadata directory")], "FAIL")
            self.assertEqual(statuses[("screenshots", "Heading arrays")], "FAIL")
            self.assertEqual(statuses[("research", "Storefront snapshot")], "WARN")

    def test_missing_locale_translation_is_a_warning_not_silent_pass(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.build_complete_workspace(root)
            catalog = root / "MyApp" / "Localizable.xcstrings"
            data = json.loads(catalog.read_text())
            del data["strings"]["Settings"]["localizations"]["de"]
            catalog.write_text(json.dumps(data), encoding="utf-8")
            report = run_preflight(root, locales=["en-US", "de-DE"])
            self.assertEqual(report["status"], "WARN")
            check = next(item for item in report["checks"] if item["name"] == "String Catalog coverage")
            self.assertEqual(check["status"], "WARN")
            self.assertEqual(check["data"]["missing"]["MyApp/Localizable.xcstrings"], {"de": 1})

    def test_markdown_contains_checks_and_manual_steps(self):
        report = {
            "status": "WARN",
            "root": "/tmp/app",
            "country": "us",
            "source_locale": "en-US",
            "locales": ["en-US"],
            "checks": [
                {"status": "WARN", "category": "research", "name": "Snapshot", "detail": "No | snapshot"}
            ],
            "manual_steps": ["Publish privacy"],
            "limitations": "Read only.",
        }
        markdown = render_preflight_markdown(report)
        self.assertIn("# Ergo ASO preflight — WARN", markdown)
        self.assertIn("No \\| snapshot", markdown)
        self.assertIn("1. Publish privacy", markdown)

    def test_hardcoded_swift_literals_add_a_review_warning(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.build_complete_workspace(root)
            (root / "ContentView.swift").write_text(
                'import SwiftUI\nlet view = Text("Hardcoded title")\n',
                encoding="utf-8",
            )
            report = run_preflight(root, locales=["en-US", "de-DE"])
            self.assertEqual(report["status"], "WARN")
            check = next(
                item for item in report["checks"] if item["name"] == "Hardcoded Swift UI scan"
            )
            self.assertEqual(check["status"], "WARN")
            self.assertEqual(check["data"]["examples"][0]["text"], "Hardcoded title")


class PreflightCLITests(unittest.TestCase):
    def test_cli_writes_json_and_markdown_reports(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                status = main(
                    [
                        "--dir", directory, "preflight", "--locale", "en-US",
                        "--output", "preflight.md", "--json",
                    ]
                )
            self.assertEqual(status, 1)
            result = json.loads(output.getvalue())
            self.assertEqual(result["status"], "FAIL")
            self.assertTrue((root / "preflight.md").exists())
            self.assertIn("Manual steps remaining", (root / "preflight.md").read_text())
            self.assertTrue(result["report_path"].endswith("preflight.md"))


if __name__ == "__main__":
    unittest.main()

