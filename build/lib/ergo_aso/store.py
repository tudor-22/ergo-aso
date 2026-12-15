from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from .scoring import combine_scores, concept_fit
from .text import normalize_text


SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    country TEXT NOT NULL,
    seeds_json TEXT NOT NULL,
    concept TEXT,
    app_id TEXT,
    params_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS keywords (
    run_id INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    country TEXT NOT NULL,
    keyword TEXT NOT NULL,
    normalized TEXT NOT NULL,
    hint_rank INTEGER,
    search_count INTEGER NOT NULL DEFAULT 0,
    own_rank INTEGER,
    saturation REAL NOT NULL DEFAULT 0,
    incumbent_strength REAL NOT NULL DEFAULT 0,
    rating_counts_json TEXT NOT NULL DEFAULT '[]',
    results_json TEXT NOT NULL DEFAULT '[]',
    auto_demand REAL NOT NULL,
    auto_winnability REAL NOT NULL,
    auto_fit REAL NOT NULL,
    evidence_json TEXT NOT NULL DEFAULT '{}',
    PRIMARY KEY (run_id, normalized)
);
CREATE TABLE IF NOT EXISTS external_metrics (
    run_id INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    country TEXT NOT NULL,
    normalized TEXT NOT NULL,
    keyword TEXT NOT NULL,
    source TEXT NOT NULL,
    popularity REAL,
    difficulty REAL,
    relevance REAL,
    observed_at TEXT NOT NULL,
    PRIMARY KEY (run_id, normalized, source)
);
CREATE TABLE IF NOT EXISTS plans (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL,
    brand TEXT NOT NULL,
    country TEXT NOT NULL,
    name TEXT NOT NULL,
    subtitle TEXT NOT NULL,
    keywords TEXT NOT NULL,
    plan_json TEXT NOT NULL
);
"""


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


class Store:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path).expanduser().resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(self.path)
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA foreign_keys = ON")
        self.connection.executescript(SCHEMA)
        self.connection.commit()

    def close(self) -> None:
        self.connection.close()

    def __enter__(self) -> "Store":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def save_research(
        self,
        *,
        country: str,
        seeds: list[str],
        concept: str | None,
        app_id: str | None,
        params: dict[str, Any],
        records: Iterable[dict[str, Any]],
        created_at: str | None = None,
    ) -> int:
        timestamp = created_at or utc_now()
        with self.connection:
            cursor = self.connection.execute(
                """
                INSERT INTO runs(created_at, country, seeds_json, concept, app_id, params_json)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    timestamp,
                    country.lower(),
                    json.dumps(seeds, ensure_ascii=False),
                    concept,
                    app_id,
                    json.dumps(params, ensure_ascii=False),
                ),
            )
            run_id = int(cursor.lastrowid)
            for record in records:
                keyword = " ".join(str(record["keyword"]).split())
                normalized = normalize_text(keyword)
                self.connection.execute(
                    """
                    INSERT INTO keywords(
                        run_id, country, keyword, normalized, hint_rank, search_count,
                        own_rank, saturation, incumbent_strength, rating_counts_json,
                        results_json, auto_demand, auto_winnability, auto_fit, evidence_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        run_id,
                        country.lower(),
                        keyword,
                        normalized,
                        record.get("hint_rank"),
                        int(record.get("search_count") or 0),
                        record.get("own_rank"),
                        float(record.get("saturation") or 0),
                        float(record.get("incumbent_strength") or 0),
                        json.dumps(record.get("rating_counts") or []),
                        json.dumps(record.get("results") or [], ensure_ascii=False),
                        float(record["auto_demand"]),
                        float(record["auto_winnability"]),
                        float(record["auto_fit"]),
                        json.dumps(record.get("evidence") or {}, ensure_ascii=False),
                    ),
                )
        return run_id

    def latest_run(self, country: str | None = None) -> sqlite3.Row | None:
        if country:
            return self.connection.execute(
                "SELECT * FROM runs WHERE country = ? ORDER BY id DESC LIMIT 1",
                (country.lower(),),
            ).fetchone()
        return self.connection.execute("SELECT * FROM runs ORDER BY id DESC LIMIT 1").fetchone()

    def list_runs(self, limit: int = 20) -> list[sqlite3.Row]:
        return list(
            self.connection.execute(
                "SELECT * FROM runs ORDER BY id DESC LIMIT ?", (max(1, limit),)
            ).fetchall()
        )

    def get_run(self, run_id: int) -> sqlite3.Row:
        row = self.connection.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
        if row is None:
            raise ValueError(f"research run {run_id} does not exist")
        return row

    def add_metrics(
        self,
        run_id: int,
        rows: Iterable[dict[str, Any]],
        *,
        source: str,
        observed_at: str | None = None,
    ) -> int:
        run = self.get_run(run_id)
        timestamp = observed_at or utc_now()
        added = 0
        with self.connection:
            for row in rows:
                keyword = " ".join(str(row["keyword"]).split())
                normalized = normalize_text(keyword)
                if not normalized:
                    continue
                exists = self.connection.execute(
                    "SELECT 1 FROM keywords WHERE run_id = ? AND normalized = ?",
                    (run_id, normalized),
                ).fetchone()
                if exists is None:
                    self.connection.execute(
                        """
                        INSERT INTO keywords(
                            run_id, country, keyword, normalized, auto_demand,
                            auto_winnability, auto_fit, evidence_json
                        ) VALUES (?, ?, ?, ?, 20, 50, ?, ?)
                        """,
                        (
                            run_id,
                            run["country"],
                            keyword,
                            normalized,
                            concept_fit(keyword, run["concept"]),
                            json.dumps({"origin": "metrics-import", "source": source}),
                        ),
                    )
                self.connection.execute(
                    """
                    INSERT INTO external_metrics(
                        run_id, country, normalized, keyword, source, popularity,
                        difficulty, relevance, observed_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(run_id, normalized, source) DO UPDATE SET
                        keyword = excluded.keyword,
                        popularity = excluded.popularity,
                        difficulty = excluded.difficulty,
                        relevance = excluded.relevance,
                        observed_at = excluded.observed_at
                    """,
                    (
                        run_id,
                        run["country"],
                        normalized,
                        keyword,
                        source,
                        row.get("popularity"),
                        row.get("difficulty"),
                        row.get("relevance"),
                        timestamp,
                    ),
                )
                added += 1
        return added

    def _external_by_keyword(self, run_id: int) -> dict[str, dict[str, Any]]:
        rows = self.connection.execute(
            """
            SELECT * FROM external_metrics
            WHERE run_id = ?
            ORDER BY observed_at ASC, source ASC
            """,
            (run_id,),
        ).fetchall()
        merged: dict[str, dict[str, Any]] = {}
        for row in rows:
            target = merged.setdefault(
                row["normalized"],
                {"popularity": None, "difficulty": None, "relevance": None, "sources": []},
            )
            for field in ("popularity", "difficulty", "relevance"):
                if row[field] is not None:
                    target[field] = row[field]
            target["sources"].append(row["source"])
        return merged

    def scored_keywords(self, run_id: int) -> list[dict[str, Any]]:
        run = self.get_run(run_id)
        external = self._external_by_keyword(run_id)
        rows = self.connection.execute(
            "SELECT * FROM keywords WHERE run_id = ? ORDER BY keyword COLLATE NOCASE",
            (run_id,),
        ).fetchall()
        output: list[dict[str, Any]] = []
        for row in rows:
            measured = external.get(row["normalized"], {})
            scores = combine_scores(
                auto_demand=row["auto_demand"],
                auto_winnability=row["auto_winnability"],
                auto_fit=row["auto_fit"],
                popularity=measured.get("popularity"),
                difficulty=measured.get("difficulty"),
                relevance=measured.get("relevance"),
            )
            output.append(
                {
                    "run_id": run_id,
                    "country": row["country"],
                    "keyword": row["keyword"],
                    "normalized": row["normalized"],
                    "hint_rank": row["hint_rank"],
                    "search_count": row["search_count"],
                    "own_rank": row["own_rank"],
                    "saturation": round(float(row["saturation"]), 1),
                    "incumbent_strength": round(float(row["incumbent_strength"]), 1),
                    "sources": measured.get("sources", []),
                    "measured": {
                        "popularity": measured.get("popularity"),
                        "difficulty": measured.get("difficulty"),
                        "relevance": measured.get("relevance"),
                    },
                    **scores.as_dict(),
                    "evidence": json.loads(row["evidence_json"]),
                }
            )
        return sorted(
            output,
            key=lambda item: (
                -float(item["opportunity"]),
                -float(item["demand"]),
                item["keyword"].casefold(),
            ),
        )

    def save_plan(
        self,
        *,
        run_id: int,
        brand: str,
        country: str,
        name: str,
        subtitle: str,
        keywords: str,
        plan: dict[str, Any],
    ) -> int:
        self.get_run(run_id)
        with self.connection:
            cursor = self.connection.execute(
                """
                INSERT INTO plans(
                    run_id, created_at, brand, country, name, subtitle, keywords, plan_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    utc_now(),
                    brand,
                    country.lower(),
                    name,
                    subtitle,
                    keywords,
                    json.dumps(plan, ensure_ascii=False),
                ),
            )
        return int(cursor.lastrowid)

    def keyword_history(self, normalized: str, country: str | None = None) -> list[sqlite3.Row]:
        sql = """
            SELECT r.created_at, k.country, k.keyword, k.own_rank, k.hint_rank,
                   k.search_count, k.incumbent_strength
            FROM keywords k JOIN runs r ON r.id = k.run_id
            WHERE k.normalized = ?
        """
        params: list[Any] = [normalize_text(normalized)]
        if country:
            sql += " AND k.country = ?"
            params.append(country.lower())
        sql += " ORDER BY r.id ASC"
        return list(self.connection.execute(sql, params).fetchall())

    def tracking_rows(self, run_id: int) -> list[dict[str, Any]]:
        self.get_run(run_id)
        rows = self.connection.execute(
            """
            SELECT keyword, hint_rank, auto_fit
            FROM keywords
            WHERE run_id = ?
            ORDER BY keyword COLLATE NOCASE
            """,
            (run_id,),
        ).fetchall()
        return [dict(row) for row in rows]

    def copy_metrics(self, source_run_id: int, target_run_id: int) -> int:
        source = self.get_run(source_run_id)
        self.get_run(target_run_id)
        cursor = self.connection.execute(
            """
            INSERT INTO external_metrics(
                run_id, country, normalized, keyword, source, popularity,
                difficulty, relevance, observed_at
            )
            SELECT ?, country, normalized, keyword, source, popularity,
                   difficulty, relevance, observed_at
            FROM external_metrics
            WHERE run_id = ?
            ON CONFLICT(run_id, normalized, source) DO UPDATE SET
                popularity = excluded.popularity,
                difficulty = excluded.difficulty,
                relevance = excluded.relevance,
                observed_at = excluded.observed_at
            """,
            (target_run_id, source_run_id),
        )
        self.connection.commit()
        return cursor.rowcount

    def compare_runs(self, before_id: int, after_id: int) -> list[dict[str, Any]]:
        self.get_run(before_id)
        self.get_run(after_id)
        before = {item["normalized"]: item for item in self.scored_keywords(before_id)}
        after = {item["normalized"]: item for item in self.scored_keywords(after_id)}
        changes: list[dict[str, Any]] = []
        for normalized in sorted(before.keys() | after.keys()):
            old = before.get(normalized)
            new = after.get(normalized)
            if old is None:
                changes.append(
                    {
                        "keyword": new["keyword"],
                        "status": "new",
                        "rank_before": None,
                        "rank_after": new["own_rank"],
                        "rank_change": None,
                        "opportunity_before": None,
                        "opportunity_after": new["opportunity"],
                        "opportunity_delta": None,
                        "confidence": new["confidence"],
                    }
                )
                continue
            if new is None:
                changes.append(
                    {
                        "keyword": old["keyword"],
                        "status": "removed",
                        "rank_before": old["own_rank"],
                        "rank_after": None,
                        "rank_change": None,
                        "opportunity_before": old["opportunity"],
                        "opportunity_after": None,
                        "opportunity_delta": None,
                        "confidence": old["confidence"],
                    }
                )
                continue
            old_rank, new_rank = old["own_rank"], new["own_rank"]
            rank_change = old_rank - new_rank if old_rank is not None and new_rank is not None else None
            opportunity_delta = round(float(new["opportunity"]) - float(old["opportunity"]), 1)
            if old_rank == new_rank and abs(opportunity_delta) < 0.1:
                continue
            status = "changed"
            if old_rank is None and new_rank is not None:
                status = "rank_new"
            elif old_rank is not None and new_rank is None:
                status = "rank_lost"
            elif rank_change is not None and rank_change > 0:
                status = "rank_up"
            elif rank_change is not None and rank_change < 0:
                status = "rank_down"
            changes.append(
                {
                    "keyword": new["keyword"],
                    "status": status,
                    "rank_before": old_rank,
                    "rank_after": new_rank,
                    "rank_change": rank_change,
                    "opportunity_before": old["opportunity"],
                    "opportunity_after": new["opportunity"],
                    "opportunity_delta": opportunity_delta,
                    "confidence": new["confidence"],
                }
            )
        return sorted(
            changes,
            key=lambda item: (
                item["status"] == "removed",
                -abs(float(item["opportunity_delta"] or 0)),
                -abs(int(item["rank_change"] or 0)),
                item["keyword"].casefold(),
            ),
        )

    def keyword_evidence(self, run_id: int) -> dict[str, dict[str, Any]]:
        """Return detailed public evidence indexed by normalized keyword."""
        self.get_run(run_id)
        rows = self.connection.execute(
            "SELECT normalized, results_json, rating_counts_json FROM keywords WHERE run_id = ?",
            (run_id,),
        ).fetchall()
        return {
            row["normalized"]: {
                "results": json.loads(row["results_json"]),
                "rating_counts": json.loads(row["rating_counts_json"]),
            }
            for row in rows
        }

    def history_matrix(self, country: str) -> dict[str, list[dict[str, Any]]]:
        runs = self.connection.execute(
            "SELECT id, created_at FROM runs WHERE country = ? ORDER BY id ASC",
            (country.lower(),),
        ).fetchall()
        history: dict[str, list[dict[str, Any]]] = {}
        for run in runs:
            for item in self.scored_keywords(run["id"]):
                history.setdefault(item["normalized"], []).append(
                    {
                        "run_id": run["id"],
                        "created_at": run["created_at"],
                        "opportunity": item["opportunity"],
                        "demand": item["demand"],
                        "winnability": item["winnability"],
                        "fit": item["fit"],
                        "own_rank": item["own_rank"],
                        "confidence": item["confidence"],
                    }
                )
        return history

