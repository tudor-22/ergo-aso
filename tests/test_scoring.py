import unittest

from ergo_aso.scoring import (
    combine_scores,
    concept_fit,
    hints_signal,
    incumbent_strength,
    search_saturation,
)
from ergo_aso.text import normalize_text, tokens


class ScoringTests(unittest.TestCase):
    def test_autocomplete_position_is_weak_monotonic_signal(self):
        self.assertEqual(hints_signal(0), 100)
        self.assertGreater(hints_signal(0), hints_signal(4))
        self.assertGreater(hints_signal(4), hints_signal(30))
        self.assertEqual(hints_signal(None), 20)

    def test_geometric_opportunity_makes_any_zero_decisive(self):
        score = combine_scores(
            auto_demand=80,
            auto_winnability=70,
            auto_fit=90,
            popularity=90,
            difficulty=0,
            relevance=0,
        )
        self.assertEqual(score.opportunity, 0)
        self.assertEqual(score.confidence, "measured")

    def test_difficulty_is_inverted_and_confidence_is_explicit(self):
        score = combine_scores(
            auto_demand=10,
            auto_winnability=10,
            auto_fit=10,
            popularity=60,
            difficulty=35,
        )
        self.assertEqual(score.demand, 60)
        self.assertEqual(score.winnability, 65)
        self.assertEqual(score.confidence, "measured")
        public = combine_scores(auto_demand=60, auto_winnability=65, auto_fit=70)
        self.assertEqual(public.confidence, "public-signals")

    def test_incumbent_strength_uses_log_scale(self):
        self.assertEqual(incumbent_strength([]), 0)
        self.assertGreater(incumbent_strength([100_000]), incumbent_strength([1_000]))
        self.assertGreater(incumbent_strength([1_000]), incumbent_strength([0]))
        self.assertEqual(incumbent_strength([10_000_000]), 100)

    def test_saturation_measures_explicit_token_targeting(self):
        results = [
            {"trackName": "Habit Tracker", "subtitle": "Daily routines"},
            {"trackName": "Daily Planner", "subtitle": "Habit tracker and goals"},
            {"trackName": "Notes", "subtitle": "Write things"},
        ]
        self.assertAlmostEqual(search_saturation(results, "habit tracker"), 66.666, places=2)
        self.assertEqual(search_saturation([], "habit tracker"), 0)

    def test_concept_fit_is_conservative_without_exact_containment(self):
        self.assertEqual(concept_fit("habit tracker", "habit tracker"), 95)
        self.assertEqual(concept_fit("habit", "habit tracker"), 85)
        self.assertLess(concept_fit("sleep sounds", "habit tracker"), 50)
        self.assertEqual(
            concept_fit(
                "routine planner",
                "habit tracker, daily routine planner, goal tracker",
            ),
            85,
        )

    def test_unicode_normalization(self):
        self.assertEqual(tokens("Café—Tracker"), ["café", "tracker"])
        self.assertEqual(normalize_text("  ＦＯＯ   bar "), "foo bar")


if __name__ == "__main__":
    unittest.main()

