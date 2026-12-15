import tempfile
import unittest
from pathlib import Path

from ergo_aso.apple import AppleResult
from ergo_aso.store import Store
from ergo_aso.tracking import TrackingOptions, track_snapshot


def record(keyword, own_rank):
    return {
        "keyword": keyword,
        "hint_rank": 2,
        "search_count": 2,
        "own_rank": own_rank,
        "saturation": 60,
        "incumbent_strength": 70,
        "rating_counts": [10000, 1000],
        "results": [],
        "auto_demand": 82,
        "auto_winnability": 55,
        "auto_fit": 90,
    }


class FakeApple:
    def __init__(self):
        self.calls = []

    def search(self, term, country, limit=25):
        self.calls.append((term, country, limit))
        if term == "habit tracker":
            return 2, [
                AppleResult("999", "Other", "", "X", 4.5, 100, 1),
                AppleResult("123", "Habit Loop", "", "Us", 4.8, 1000, 2),
            ]
        return 2, [
            AppleResult("123", "Habit Loop", "", "Us", 4.8, 1000, 1),
            AppleResult("999", "Other", "", "X", 4.5, 100, 2),
        ]


class TrackingTests(unittest.TestCase):
    def test_track_creates_new_run_updates_ranks_and_copies_measured_metrics(self):
        with tempfile.TemporaryDirectory() as directory:
            with Store(Path(directory) / "state.sqlite3") as store:
                source_id = store.save_research(
                    country="us",
                    seeds=["habit tracker", "routine planner"],
                    concept="habit tracker, daily routine planner",
                    app_id="123",
                    params={"origin": "test"},
                    records=[
                        record("habit tracker", 5),
                        record("routine planner", None),
                    ],
                )
                store.add_metrics(
                    source_id,
                    [
                        {"keyword": "habit tracker", "popularity": 80, "difficulty": 30, "relevance": 95},
                        {"keyword": "routine planner", "popularity": 70, "difficulty": 25, "relevance": 90},
                    ],
                    source="fixture",
                )
                fake = FakeApple()
                result = track_snapshot(
                    TrackingOptions(run_id=source_id, request_delay=0, result_limit=5),
                    store,
                    client=fake,
                )
                self.assertEqual(result["run_id"], 2)
                self.assertEqual(result["tracked"], 2)
                self.assertEqual(result["metrics_copied"], 2)
                self.assertEqual(result["rank_up"], 2)
                self.assertEqual([call[0] for call in fake.calls], ["habit tracker", "routine planner"])
                rows = {row["keyword"]: row for row in store.scored_keywords(2)}
                self.assertEqual(rows["habit tracker"]["own_rank"], 2)
                self.assertEqual(rows["routine planner"]["own_rank"], 1)
                self.assertEqual(rows["habit tracker"]["confidence"], "measured")
                self.assertEqual(rows["habit tracker"]["sources"], ["fixture"])
                self.assertEqual(rows["habit tracker"]["measured"]["popularity"], 80)
                history = store.keyword_history("habit tracker")
                self.assertEqual(len(history), 2)
                with self.assertRaises(ValueError):
                    track_snapshot(
                        TrackingOptions(run_id=999),
                        store,
                        client=fake,
                    )


if __name__ == "__main__":
    unittest.main()

