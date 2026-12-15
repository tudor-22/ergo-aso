import tempfile
import unittest
from pathlib import Path

from ergo_aso.apple import AppleResult, normalize_country
from ergo_aso.metrics import load_metrics, parse_metric_rows
from ergo_aso.planner import build_plan
from ergo_aso.research import ResearchOptions, phrases_from_competitor, run_research
from ergo_aso.store import Store


class FakeApple:
    def __init__(self):
        self.calls = []

    def hints(self, term, country):
        self.calls.append(("hints", term, country))
        return ["habit tracker", "daily habit tracker", "routine planner"]

    def search(self, term, country, limit=25):
        self.calls.append(("search", term, country, limit))
        results = [
            AppleResult("1", "Habit Tracker", "Daily Routine Planner & Goal Tracker", "A", 4.8, 100_000, 1),
            AppleResult("2", "Habitify", "Habit Tracker and Planner", "B", 4.7, 10_000, 2),
            AppleResult("3", "Notes", "Write things", "C", 4.5, 100, 3),
        ]
        if term == "routine planner":
            results.insert(0, AppleResult("99", "Own App", "Routines", "Me", 4.9, 50, 1))
        return len(results), results

    def lookup(self, app_ids, country):
        self.calls.append(("lookup", tuple(app_ids), country))
        return []


class ResearchStoreTests(unittest.TestCase):
    def test_common_uk_alias_maps_to_app_store_gb(self):
        self.assertEqual(normalize_country(" UK "), "gb")

    def test_competitor_phrases_are_clean_search_intent_candidates(self):
        result = AppleResult("1", "Habit Tracker", "Daily Routine Planner & Goal Tracker", "A", 4.8, 1, 1)
        self.assertEqual(
            phrases_from_competitor(result),
            ["habit tracker", "daily routine planner", "goal tracker"],
        )

    def test_research_persists_evidence_and_metrics_change_scores(self):
        fake = FakeApple()
        with tempfile.TemporaryDirectory() as directory:
            with Store(Path(directory) / "state.sqlite3") as store:
                result = run_research(
                    ResearchOptions(
                        seeds=["habit tracker"],
                        concept="habit tracker",
                        app_id="99",
                        max_candidates=8,
                        request_delay=0,
                    ),
                    store,
                    client=fake,
                )
                self.assertEqual(result["run_id"], 1)
                self.assertGreaterEqual(len(result["keywords"]), 4)
                self.assertTrue(any(call[0] == "hints" for call in fake.calls))
                self.assertEqual(
                    store.add_metrics(
                        1,
                        [{"keyword": "routine planner", "popularity": 85, "difficulty": 20, "relevance": 95}],
                        source="test-provider",
                        observed_at="2026-12-15T00:00:00Z",
                    ),
                    1,
                )
                scored = store.scored_keywords(1)
                routine = next(item for item in scored if item["keyword"] == "routine planner")
                self.assertEqual(routine["confidence"], "measured")
                self.assertEqual(routine["demand"], 85)
                self.assertEqual(routine["winnability"], 80)
                store.add_metrics(
                    1,
                    [{"keyword": "sleep sounds", "popularity": 99, "difficulty": 1}],
                    source="test-provider",
                )
                disliked = next(
                    item for item in store.scored_keywords(1) if item["keyword"] == "sleep sounds"
                )
                self.assertEqual(disliked["fit"], 10)
                plan = build_plan(store.scored_keywords(1), brand="Habit Loop")
                self.assertNotIn("sleep sounds", f"{plan['name']} {plan['subtitle']} {plan['keywords']}")

    def test_history_survives_multiple_runs(self):
        fake = FakeApple()
        with tempfile.TemporaryDirectory() as directory:
            with Store(Path(directory) / "state.sqlite3") as store:
                options = ResearchOptions(
                    seeds=["habit tracker"], max_candidates=3, request_delay=0
                )
                run_research(options, store, client=fake)
                run_research(options, store, client=fake)
                history = store.keyword_history("habit tracker")
                self.assertEqual(len(history), 2)
                comparison = store.compare_runs(1, 2)
                self.assertEqual(comparison, [])
                store.add_metrics(
                    2,
                    [{"keyword": "habit tracker", "popularity": 80, "difficulty": 20, "relevance": 95}],
                    source="test-provider",
                )
                comparison = store.compare_runs(1, 2)
                self.assertEqual(len(comparison), 1)
                self.assertGreater(comparison[0]["opportunity_delta"], 0)


class MetricsTests(unittest.TestCase):
    def test_aliases_validate_ranges_and_filter_country(self):
        rows = parse_metric_rows(
            [
                {"Term": "Habit Tracker", "Search Popularity": "63", "Keyword Difficulty": "40%", "Country": "US"},
                {"keyword": "routine planner", "popularity_score": 70, "country": "GB"},
            ],
            country="us",
        )
        self.assertEqual(
            rows,
            [{"keyword": "Habit Tracker", "popularity": 63.0, "difficulty": 40.0, "relevance": None}],
        )
        with self.assertRaises(ValueError):
            parse_metric_rows([{"keyword": "bad", "popularity": 101}])

    def test_load_csv(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "metrics.csv"
            path.write_text("keyword,popularity,difficulty\nhabit tracker,65,42\n", encoding="utf-8")
            rows = load_metrics(path)
            self.assertEqual(rows[0]["keyword"], "habit tracker")
            self.assertEqual(rows[0]["difficulty"], 42)


if __name__ == "__main__":
    unittest.main()

