from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable

from .apple import AppleClient
from .research import _record_for_keyword
from .store import Store


@dataclass
class TrackingOptions:
    run_id: int
    max_keywords: int = 200
    result_limit: int = 25
    request_delay: float = 0.15
    app_id: str | None = None


def track_snapshot(
    options: TrackingOptions,
    store: Store,
    client: AppleClient | None = None,
    *,
    sleep: Callable[[float], None] = time.sleep,
) -> dict:
    source_run = store.get_run(options.run_id)
    rows = store.tracking_rows(options.run_id)[: max(1, options.max_keywords)]
    if not rows:
        raise ValueError(f"research run {options.run_id} has no keywords to track")
    client = client or AppleClient(sleep=sleep)
    records = []
    for index, row in enumerate(rows):
        keyword = row["keyword"]
        count, results = client.search(
            keyword,
            source_run["country"],
            limit=max(1, min(200, options.result_limit)),
        )
        records.append(
            _record_for_keyword(
                keyword,
                rank=row["hint_rank"],
                country=source_run["country"],
                concept=source_run["concept"],
                app_id=options.app_id or source_run["app_id"],
                count=count,
                results=results,
            )
        )
        if options.request_delay and index < len(rows) - 1:
            sleep(options.request_delay)
    target_run_id = store.save_research(
        country=source_run["country"],
        seeds=[row["keyword"] for row in rows],
        concept=source_run["concept"],
        app_id=options.app_id or source_run["app_id"],
        params={
            "origin": "rank-tracking",
            "source_run_id": options.run_id,
            "tracked_keywords": len(rows),
            "result_limit": options.result_limit,
        },
        records=records,
    )
    copied = store.copy_metrics(options.run_id, target_run_id)
    changes = store.compare_runs(options.run_id, target_run_id)
    return {
        "source_run_id": options.run_id,
        "run_id": target_run_id,
        "country": source_run["country"],
        "tracked": len(rows),
        "metrics_copied": copied,
        "changes": changes,
        "rank_up": sum(item["status"] in {"rank_up", "rank_new"} for item in changes),
        "rank_down": sum(item["status"] in {"rank_down", "rank_lost"} for item in changes),
    }

