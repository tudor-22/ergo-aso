from __future__ import annotations

import re
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any

from .apple import AppleClient, AppleResult, normalize_country
from .scoring import (
    concept_fit,
    hints_signal,
    incumbent_strength,
    score_keyword,
    search_saturation,
)
from .store import Store
from .text import normalize_text, tokens


SPLIT_RE = re.compile(r"\s+[—–|:•]\s+|\s*[,;]\s*|\s+&\s+")
GENERIC = {"app", "apps", "best", "new", "for", "and", "the", "your", "free"}


@dataclass
class ResearchOptions:
    seeds: list[str]
    country: str = "us"
    concept: str | None = None
    app_id: str | None = None
    competitor_ids: list[str] | None = None
    candidates: list[str] | None = None
    max_candidates: int = 25
    result_limit: int = 25
    request_delay: float = 0.15


def _unique(values: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    output: list[str] = []
    for value in values:
        clean = " ".join(str(value).split())
        normalized = normalize_text(clean)
        if normalized and normalized not in seen:
            seen.add(normalized)
            output.append(clean)
    return output


def phrases_from_competitor(result: AppleResult) -> list[str]:
    phrases: list[str] = []
    for source in (result.name, result.subtitle):
        for segment in SPLIT_RE.split(source):
            word_tokens = tokens(segment)
            if 2 <= len(word_tokens) <= 5 and not set(word_tokens) <= GENERIC:
                phrases.append(" ".join(word_tokens))
    return phrases


def _interleave(groups: list[list[str]]) -> list[str]:
    output: list[str] = []
    width = max((len(group) for group in groups), default=0)
    for index in range(width):
        for group in groups:
            if index < len(group):
                output.append(group[index])
    return output


def build_candidates(
    options: ResearchOptions, client: AppleClient
) -> tuple[list[str], dict[str, int], dict[str, Any]]:
    seeds = _unique(options.seeds)
    hint_groups: list[list[str]] = []
    hint_rank: dict[str, int] = {}
    raw_hints: dict[str, list[str]] = {}
    for seed in seeds:
        hints = client.hints(seed, options.country)
        raw_hints[seed] = hints
        group: list[str] = []
        for rank, phrase in enumerate(hints):
            normalized = normalize_text(phrase)
            if normalized and normalized not in hint_rank:
                hint_rank[normalized] = rank
                group.append(phrase)
            elif normalized:
                hint_rank[normalized] = min(hint_rank[normalized], rank)
        hint_groups.append(group)

    competitor_phrases: list[str] = []
    seed_results: list[AppleResult] = []
    if seeds:
        _, seed_results = client.search(seeds[0], options.country, limit=10)
        for result in seed_results:
            competitor_phrases.extend(phrases_from_competitor(result))
    competitor_ids = [str(value) for value in (options.competitor_ids or []) if value]
    competitors = client.lookup(competitor_ids, options.country)
    for result in competitors:
        competitor_phrases.extend(phrases_from_competitor(result))

    hint_order = _interleave(hint_groups)
    # Keep both autocomplete and competitor-derived concepts in a bounded run;
    # one verbose seed must not crowd every other discovery channel out.
    ordered = _unique(
        [
            *seeds,
            *(options.candidates or []),
            *hint_order[:6],
            *competitor_phrases,
            *hint_order[6:],
        ]
    )
    evidence = {
        "autocomplete": raw_hints,
        "seed_search_results": [result.as_dict() for result in seed_results],
        "competitors": [result.as_dict() for result in competitors],
    }
    return ordered[: options.max_candidates], hint_rank, evidence


def _record_for_keyword(
    keyword: str,
    *,
    rank: int | None,
    country: str,
    concept: str | None,
    app_id: str | None,
    count: int,
    results: list[AppleResult],
) -> dict[str, Any]:
    result_dicts = [result.as_dict() for result in results]
    rating_counts = [result.rating_count for result in results]
    own_rank = next(
        (result.position for result in results if app_id and result.app_id == str(app_id)),
        None,
    )
    saturation = search_saturation(result_dicts, keyword)
    strength = incumbent_strength(rating_counts)
    scores = score_keyword(
        keyword=keyword,
        concept=concept,
        hint_rank=rank,
        rating_counts=rating_counts,
        results=result_dicts,
        own_rank=own_rank,
    )
    return {
        "keyword": keyword,
        "hint_rank": rank,
        "search_count": count,
        "own_rank": own_rank,
        "saturation": saturation,
        "incumbent_strength": strength,
        "rating_counts": rating_counts,
        "results": result_dicts,
        "auto_demand": scores.demand,
        "auto_winnability": scores.winnability,
        "auto_fit": scores.fit,
        "evidence": {
            "country": country,
            "autocomplete_rank": rank,
            "note": "Public App Store signals; not Apple Ads popularity or a proprietary difficulty score.",
        },
    }


def run_research(
    options: ResearchOptions,
    store: Store,
    client: AppleClient | None = None,
    *,
    sleep: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    if not options.seeds and not options.candidates:
        raise ValueError("research needs at least one seed or explicit candidate")
    country = normalize_country(options.country)
    client = client or AppleClient(sleep=sleep)
    canonical_options = ResearchOptions(**{**options.__dict__, "country": country})
    candidates, hint_rank, discovery = build_candidates(canonical_options, client)
    records: list[dict[str, Any]] = []
    for index, keyword in enumerate(candidates):
        count, results = client.search(keyword, country, limit=options.result_limit)
        records.append(
            _record_for_keyword(
                keyword,
                rank=hint_rank.get(normalize_text(keyword)),
                country=country,
                concept=options.concept,
                app_id=options.app_id,
                count=count,
                results=results,
            )
        )
        if options.request_delay and index < len(candidates) - 1:
            sleep(options.request_delay)
    run_id = store.save_research(
        country=country,
        seeds=_unique(options.seeds),
        concept=options.concept,
        app_id=options.app_id,
        params={
            "max_candidates": options.max_candidates,
            "result_limit": options.result_limit,
            "competitor_ids": options.competitor_ids or [],
            "discovery": discovery,
        },
        records=records,
    )
    return {"run_id": run_id, "keywords": store.scored_keywords(run_id)}

