from __future__ import annotations

import math
import re
from dataclasses import dataclass, asdict
from typing import Any

from .text import tokens


@dataclass(frozen=True)
class Scores:
    demand: float
    winnability: float
    fit: float
    opportunity: float
    confidence: str

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def clamp(value: float, low: float = 0.0, high: float = 100.0) -> float:
    return max(low, min(high, value))


def hints_signal(rank: int | None) -> float:
    """Rank position in Apple's autocomplete, used only as weak demand evidence."""
    if rank is None:
        return 20.0
    return clamp(100.0 - (rank * 9.0), 20.0, 100.0)


def incumbent_strength(rating_counts: list[int | float]) -> float:
    """A 0-100 barrier estimate from log-scaled rating counts in the top results."""
    counts = [max(0.0, float(x)) for x in rating_counts[:10]]
    if not counts:
        return 0.0
    # 100k ratings maps to ~100; 1k maps to ~60; no ratings maps to 0.
    return clamp(100.0 * (sum(math.log10(1.0 + x) for x in counts) / len(counts)) / 5.0)


def search_saturation(results: list[dict[str, Any]], phrase: str) -> float:
    """Share of the top 10 results explicitly targeting every token in the phrase."""
    top = results[:10]
    if not top:
        return 0.0
    wanted = set(tokens(phrase))
    if not wanted:
        return 0.0
    matched = 0.0
    for result in top:
        text = f"{result.get('trackName', '')} {result.get('subtitle', '')}"
        have = set(tokens(text))
        matched += len(wanted & have) / len(wanted)
    return clamp(100.0 * matched / len(top))


def concept_fit(keyword: str, concept: str | None) -> float:
    if not tokens(concept or ""):
        return 70.0
    have = set(tokens(keyword))
    if not have:
        return 0.0
    # Commas/semicolons/pipes let users declare close concepts without diluting
    # each phrase with unrelated tokens. The keyword only needs to fit one.
    concept_parts = [part for part in re.split(r"[,;|]", concept or "") if tokens(part)]
    best = 10.0
    for part in concept_parts:
        wanted = set(tokens(part))
        # Full containment is a strong signal; partial overlap gets a
        # conservative lexical score.
        if wanted <= have:
            score = 95.0
        elif have <= wanted:
            score = 85.0
        else:
            jaccard = len(wanted & have) / len(wanted | have)
            score = 10.0 if jaccard == 0 else clamp(10.0 + 75.0 * jaccard, 0.0, 85.0)
        best = max(best, score)
    return best


def score_keyword(
    *,
    keyword: str,
    concept: str | None,
    hint_rank: int | None,
    rating_counts: list[int | float],
    results: list[dict[str, Any]],
    own_rank: int | None,
    popularity: float | None = None,
    difficulty: float | None = None,
    relevance: float | None = None,
) -> Scores:
    weak_demand = hints_signal(hint_rank)
    saturation = search_saturation(results, keyword)
    strength = incumbent_strength(rating_counts)
    weak_winnability = clamp(100.0 - (0.58 * strength + 0.42 * saturation))
    if own_rank is not None:
        if own_rank <= 3:
            weak_winnability = 100.0
        elif own_rank <= 10:
            weak_winnability = max(weak_winnability, 82.0)
        elif own_rank <= 25:
            weak_winnability = max(weak_winnability, 68.0)

    return combine_scores(
        auto_demand=weak_demand,
        auto_winnability=weak_winnability,
        auto_fit=concept_fit(keyword, concept),
        popularity=popularity,
        difficulty=difficulty,
        relevance=relevance,
    )


def combine_scores(
    *,
    auto_demand: float,
    auto_winnability: float,
    auto_fit: float,
    popularity: float | None = None,
    difficulty: float | None = None,
    relevance: float | None = None,
) -> Scores:
    demand = clamp(popularity) if popularity is not None else clamp(auto_demand)
    winnability = 100.0 - clamp(difficulty) if difficulty is not None else clamp(auto_winnability)
    fit = clamp(relevance) if relevance is not None else clamp(auto_fit)

    # Geometric mean makes a zero in any dimension decisive, matching ASO intent:
    # irrelevant or unwinnable terms should not win on volume alone.
    opportunity = (max(0.0, demand) * max(0.0, winnability) * max(0.0, fit)) ** (1.0 / 3.0)
    measured = int(popularity is not None) + int(difficulty is not None)
    confidence = "measured" if measured == 2 else "mixed" if measured == 1 else "public-signals"
    return Scores(
        demand=round(demand, 1),
        winnability=round(winnability, 1),
        fit=round(fit, 1),
        opportunity=round(opportunity, 1),
        confidence=confidence,
    )

