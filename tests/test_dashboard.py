import tempfile
import unittest
from pathlib import Path

from ergo_aso.dashboard import build_dashboard_data, render_dashboard, write_dashboard
from ergo_aso.store import Store


def record(keyword, auto_demand=80, auto_winnability=60, auto_fit=80):
    return {
        "keyword": keyword,
        "hint_rank": 0,
        "search_count": 2,
        "own_rank": 8,
        "saturation": 55,
        "incumbent_strength": 48,
        "rating_counts": [10000, 500],
        "results": [
            {
                "position": 1,
                "trackName": "Habit Tracker </script><script>alert(1)</script>",
                "subtitle": "Daily routines",
                "sellerName": "Example",
                "averageUserRating": 4.8,
                "userRatingCount": 10000,
            }
        ],
        "auto_demand": auto_demand,
        "auto_winnability": auto_winnability,
        "auto_fit": auto_fit,
        "evidence": {"note": "public signals only"},
    }


class DashboardTests(unittest.TestCase):
    def test_dashboard_data_combines_plan_diff_metrics_and_visible_results(self):
        with tempfile.TemporaryDirectory() as directory:
            with Store(Path(directory) / "state.sqlite3") as store:
                first = store.save_research(
                    country="us",
                    seeds=["habit tracker"],
                    concept="habit tracker, routine planner",
                    app_id="123",
                    params={},
                    records=[record("habit tracker"), record("routine planner", 70, 75, 90)],
                    created_at="2026-12-14T00:00:00Z",
                )
                second = store.save_research(
                    country="us",
                    seeds=["habit tracker"],
                    concept="habit tracker, routine planner",
                    app_id="123",
                    params={},
                    records=[record("habit tracker"), record("routine planner", 70, 75, 90)],
                    created_at="2026-12-15T00:00:00Z",
                )
                store.add_metrics(
                    second,
                    [{"keyword": "routine planner", "popularity": 88, "difficulty": 20, "relevance": 95}],
                    source="fixture-provider",
                )
                data = build_dashboard_data(store, second, brand="Habit Loop")
            self.assertEqual(data["diff_from_run"], first)
            self.assertTrue(data["diff"])
            self.assertEqual(data["counts"]["total"], 2)
            self.assertEqual(data["counts"]["measured"], 1)
            self.assertEqual(len(data["history"]["habit tracker"]), 2)
            self.assertEqual(len(data["history"]["routine planner"]), 2)
            self.assertIn("routine planner", data["plan"]["assignments"].values().__str__())
            self.assertEqual(len(data["keywords"][0]["top_results"]), 1)

    def test_rendered_report_is_self_contained_and_safely_embeds_json(self):
        data = {
            "generated_by": "ergo-aso test",
            "project": {"brand": "Test", "concept": "</script><script>alert(1)</script>", "app_id": None},
            "run": {"id": 1, "created_at": "2026-12-15T00:00:00Z", "country": "us", "seeds": ["habit"]},
            "counts": {"total": 0, "measured": 0, "mixed": 0, "public-signals": 0},
            "plan": None,
            "diff": [],
            "diff_from_run": None,
            "keywords": [],
        }
        html = render_dashboard(data)
        self.assertIn('name="generator" content="Ergo ASO dashboard', html)
        self.assertNotIn("</script><script>alert(1)</script>", html)
        self.assertIn("\\u003c/script\\u003e", html)
        self.assertNotIn("http://", html)
        self.assertNotIn("https://", html)

    def test_write_dashboard_protects_non_ergo_files(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "report.html"
            target.write_text("important existing file", encoding="utf-8")
            data = {
                "generated_by": "ergo-aso test",
                "project": {"brand": None, "concept": None, "app_id": None},
                "run": {"id": 1, "created_at": "2026-12-15T00:00:00Z", "country": "us", "seeds": []},
                "counts": {"total": 0, "measured": 0, "mixed": 0, "public-signals": 0},
                "plan": None,
                "diff": [],
                "diff_from_run": None,
                "keywords": [],
            }
            with self.assertRaises(FileExistsError):
                write_dashboard(data, target)
            written = write_dashboard(data, target, force=True)
            self.assertEqual(written, target.resolve())
            self.assertIn("Ergo ASO", target.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()

