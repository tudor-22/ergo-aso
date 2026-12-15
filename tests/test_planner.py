import json
import tempfile
import unittest
from pathlib import Path

from ergo_aso.planner import build_plan, display_phrase, read_current_listing, write_plan
from ergo_aso.text import tokens


def candidate(keyword, opportunity, confidence="measured"):
    return {
        "keyword": keyword,
        "opportunity": opportunity,
        "demand": opportunity,
        "fit": 80,
        "confidence": confidence,
    }


class PlannerTests(unittest.TestCase):
    def test_plan_allocates_every_surface_without_repeating_words(self):
        plan = build_plan(
            [
                candidate("calorie tracker", 92),
                candidate("macro counter", 84),
                candidate("food diary", 78),
                candidate("meal scanner", 74),
                candidate("calorie coach", 89),
                candidate("nutrition goals", 69),
            ],
            brand="Glow Up",
        )
        self.assertEqual(plan["name"], "Calorie Tracker — Glow Up")
        self.assertEqual(plan["subtitle"], "Macro Counter")
        self.assertLessEqual(plan["characters"]["name"], 30)
        self.assertLessEqual(plan["characters"]["subtitle"], 30)
        self.assertLessEqual(plan["characters"]["keywords"], 100)
        self.assertIn("food diary", plan["keywords"])
        self.assertIn("meal scanner", plan["keywords"])
        self.assertNotIn("calorie coach", plan["keywords"])
        all_fields = f"{plan['name']} {plan['subtitle']} {plan['keywords']}".casefold()
        self.assertEqual(all_fields.count("calorie"), 1)
        self.assertIn("word", plan["decisions"]["calorie coach"])

    def test_brand_overlap_does_not_discard_the_only_name_candidate(self):
        plan = build_plan([candidate("habit tracker", 80)], brand="Habit Loop")
        self.assertEqual(plan["name"], "Habit Tracker — Habit Loop")
        self.assertLessEqual(len(plan["name"]), 30)

    def test_missing_or_too_long_brand_is_rejected(self):
        with self.assertRaises(ValueError):
            build_plan([candidate("habit tracker", 80)], brand="")
        with self.assertRaises(ValueError):
            build_plan([], brand="x" * 31)

    def test_display_phrase_preserves_initialisms_and_hyphens(self):
        self.assertEqual(display_phrase("ai calorie tracker"), "Ai Calorie Tracker")
        self.assertEqual(display_phrase("habit-tracker for teams"), "Habit-Tracker for Teams")

    def test_autocomplete_commas_cannot_corrupt_keyword_field_delimiters(self):
        plan = build_plan(
            [
                candidate("calorie tracker", 90),
                candidate("diary, food log for daily tracking", 80),
            ],
            brand="Glow",
        )
        self.assertEqual(plan["keywords"], "diary food log for daily tracking")
        self.assertEqual(plan["keywords"].split(","), ["diary food log for daily tracking"])

    def test_write_plan_refuses_unflagged_differences(self):
        plan = build_plan([candidate("habit tracker", 80)], brand="Loop", locale="en-US")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            written = write_plan(plan, root)
            self.assertEqual(len(written), 4)
            self.assertEqual(
                (root / "fastlane/metadata/en-US/name.txt").read_text().strip(),
                "Habit Tracker — Loop",
            )
            with self.assertRaises(FileExistsError):
                write_plan({**plan, "name": "Something Else"}, root)
            write_plan({**plan, "name": "Something Else"}, root, force=True)
            manifest = json.loads((root / ".ergo-aso/plans/us-latest.json").read_text())
            self.assertEqual(manifest["name"], "Something Else")

    def test_current_listing_comparison_shows_coverage_gain(self):
        scored = [
            candidate("calorie tracker", 92),
            candidate("macro counter", 84),
            candidate("food diary", 78),
            candidate("meal scanner", 74),
        ]
        plan = build_plan(
            scored,
            brand="Glow Up",
            current_fields={"name": "Glow Up", "subtitle": "", "keywords": "calorie"},
        )
        comparison = plan["current_listing"]
        self.assertEqual(comparison["current"]["coverage_score"], 0)
        self.assertGreater(comparison["proposed"]["coverage_score"], 0)
        self.assertGreater(comparison["coverage_delta"], 0)
        self.assertIn("name", comparison["changed_fields"])
        newly = {item["keyword"] for item in comparison["newly_covered"]}
        self.assertIn("calorie tracker", newly)

    def test_read_current_listing_returns_existing_fastlane_fields(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            directory_path = root / "fastlane" / "metadata" / "en-US"
            directory_path.mkdir(parents=True)
            (directory_path / "name.txt").write_text("Glow Up\n", encoding="utf-8")
            (directory_path / "keywords.txt").write_text("food diary\n", encoding="utf-8")
            self.assertEqual(
                read_current_listing(root, "en-US"),
                {"name": "Glow Up", "keywords": "food diary"},
            )
            self.assertIsNone(read_current_listing(root, "de-DE"))


if __name__ == "__main__":
    unittest.main()

