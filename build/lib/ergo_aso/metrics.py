from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any


ALIASES = {
    "keyword": ("keyword", "phrase", "term", "query"),
    "popularity": ("popularity", "search_popularity", "popularity_score", "volume_index"),
    "difficulty": ("difficulty", "keyword_difficulty", "difficulty_score"),
    "relevance": ("relevance", "fit", "relevance_score", "fit_score"),
    "country": ("country", "storefront", "locale"),
}


def _find_column(row: dict[str, Any], target: str) -> str | None:
    lowered = {str(key).strip().lower().replace(" ", "_"): key for key in row}
    for alias in ALIASES[target]:
        if alias in lowered:
            return lowered[alias]
    return None


def _number(value: Any, field: str, row_number: int) -> float | None:
    if value is None or str(value).strip() == "":
        return None
    try:
        number = float(str(value).strip().rstrip("%"))
    except ValueError as exc:
        raise ValueError(f"row {row_number}: {field} must be numeric, got {value!r}") from exc
    if not 0 <= number <= 100:
        raise ValueError(f"row {row_number}: {field} must be between 0 and 100, got {number}")
    return round(number, 2)


def parse_metric_rows(data: Any, *, country: str | None = None) -> list[dict[str, Any]]:
    if isinstance(data, dict):
        if isinstance(data.get("keywords"), list):
            data = data["keywords"]
        elif isinstance(data.get("results"), list):
            data = data["results"]
        else:
            data = [
                {"keyword": keyword, **(value if isinstance(value, dict) else {"popularity": value})}
                for keyword, value in data.items()
            ]
    if not isinstance(data, list):
        raise ValueError("metrics must be a list, an object with a keywords list, or a keyword map")
    output: list[dict[str, Any]] = []
    for row_number, original in enumerate(data, start=1):
        if not isinstance(original, dict):
            raise ValueError(f"row {row_number}: expected an object")
        columns = {target: _find_column(original, target) for target in ALIASES}
        if columns["keyword"] is None:
            raise ValueError(f"row {row_number}: missing keyword column")
        keyword = " ".join(str(original[columns["keyword"]]).split())
        if not keyword:
            raise ValueError(f"row {row_number}: keyword is empty")
        row_country = (
            str(original[columns["country"]]).strip().lower()
            if columns["country"] is not None and original[columns["country"]] not in {None, ""}
            else None
        )
        if country and row_country and row_country != country.lower():
            continue
        parsed = {
            "keyword": keyword,
            "popularity": _number(
                original[columns["popularity"]] if columns["popularity"] else None,
                "popularity",
                row_number,
            ),
            "difficulty": _number(
                original[columns["difficulty"]] if columns["difficulty"] else None,
                "difficulty",
                row_number,
            ),
            "relevance": _number(
                original[columns["relevance"]] if columns["relevance"] else None,
                "relevance",
                row_number,
            ),
        }
        if all(parsed[field] is None for field in ("popularity", "difficulty", "relevance")):
            raise ValueError(f"row {row_number}: no popularity, difficulty, or relevance value")
        output.append(parsed)
    return output


def load_metrics(path: str | Path, *, country: str | None = None) -> list[dict[str, Any]]:
    metric_path = Path(path).expanduser()
    text = metric_path.read_text(encoding="utf-8-sig")
    if metric_path.suffix.lower() == ".json":
        return parse_metric_rows(json.loads(text), country=country)
    if metric_path.suffix.lower() in {".csv", ".tsv"}:
        delimiter = "\t" if metric_path.suffix.lower() == ".tsv" else ","
        return parse_metric_rows(list(csv.DictReader(text.splitlines(), delimiter=delimiter)), country=country)
    raise ValueError("metrics file must be .json, .csv, or .tsv")

