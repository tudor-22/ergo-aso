from __future__ import annotations

import csv
import json
import math
from collections import defaultdict
from pathlib import Path
from typing import Any


class PricingError(ValueError):
    pass


ALIASES = {
    "territory": ("territory", "country", "country_code", "region"),
    "product": ("product", "product_id", "sku"),
    "currency": ("currency", "currency_code"),
    "equalized_price": ("equalized_price", "localized_price", "local_price", "base_local_price"),
    "price_point_id": ("price_point_id", "price_point", "id"),
    "customer_price": ("customer_price", "price", "amount"),
}


def _load_rows(path: str | Path) -> list[dict[str, Any]]:
    source = Path(path).expanduser()
    try:
        text = source.read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise PricingError(f"could not read pricing input {source}: {exc}") from exc
    if source.suffix.lower() == ".json":
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise PricingError(f"{source} is not valid JSON: {exc}") from exc
        if isinstance(data, dict):
            data = data.get("rows") or data.get("price_points") or data.get("results")
        if not isinstance(data, list) or not all(isinstance(row, dict) for row in data):
            raise PricingError(f"{source} must contain a list of objects")
        return data
    if source.suffix.lower() in {".csv", ".tsv"}:
        delimiter = "\t" if source.suffix.lower() == ".tsv" else ","
        return list(csv.DictReader(text.splitlines(), delimiter=delimiter))
    raise PricingError(f"{source} must be CSV, TSV, or JSON")


def load_price_points(path: str | Path) -> list[dict[str, Any]]:
    return _load_rows(path)


def _column(row: dict[str, Any], target: str) -> str | None:
    lowered = {str(key).strip().lower().replace(" ", "_"): key for key in row}
    return next((lowered[name] for name in ALIASES[target] if name in lowered), None)


def _float(value: Any, field: str, row_number: int) -> float:
    try:
        number = float(str(value).strip())
    except (TypeError, ValueError) as exc:
        raise PricingError(f"row {row_number}: {field} must be numeric") from exc
    if not math.isfinite(number) or number < 0:
        raise PricingError(f"row {row_number}: {field} must be a finite non-negative number")
    return number


def normalize_price_points(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    output: list[dict[str, Any]] = []
    for row_number, row in enumerate(rows, start=1):
        columns = {name: _column(row, name) for name in ("territory", "product", "currency", "equalized_price", "price_point_id", "customer_price")}
        missing = [name for name in ("territory", "currency", "equalized_price", "price_point_id", "customer_price") if columns[name] is None]
        if missing:
            raise PricingError(f"row {row_number}: price-point file is missing {', '.join(missing)}")
        territory = str(row[columns["territory"]]).strip().upper()
        currency = str(row[columns["currency"]]).strip().upper()
        point_id = str(row[columns["price_point_id"]]).strip()
        product = str(row[columns["product"]]).strip() if columns["product"] else "app"
        if not territory or not currency or not point_id:
            raise PricingError(f"row {row_number}: territory, currency, and price_point_id cannot be empty")
        customer = _float(row[columns["customer_price"]], "customer_price", row_number)
        equalized = _float(row[columns["equalized_price"]], "equalized_price", row_number)
        if customer <= 0 or equalized <= 0:
            raise PricingError(f"row {row_number}: prices must be greater than zero")
        output.append(
            {
                "territory": territory,
                "product": product or "app",
                "currency": currency,
                "equalized_price": equalized,
                "price_point_id": point_id,
                "customer_price": customer,
            }
        )
    return output


def load_factor_table(
    path: str | Path,
    *,
    value_field: str,
) -> dict[str, float]:
    rows = _load_rows(path)
    output: dict[str, float] = {}
    for row_number, row in enumerate(rows, start=1):
        territory_key = _column(row, "territory")
        lowered = {str(key).strip().lower().replace(" ", "_"): key for key in row}
        value_key = next(
            (lowered[name] for name in (value_field, "ratio", "index", "value") if name in lowered),
            None,
        )
        if territory_key is None or value_key is None:
            raise PricingError(f"row {row_number}: factor file needs territory and {value_field}/ratio columns")
        territory = str(row[territory_key]).strip().upper()
        value = _float(row[value_key], value_field, row_number)
        if value <= 0:
            raise PricingError(f"row {row_number}: {value_field} must be greater than zero")
        output[territory] = value
    return output


def _factor(
    territory: str,
    *,
    model: str,
    gni: dict[str, float],
    ratios: dict[str, float],
    gni_high_threshold: float,
    gni_low_threshold: float,
    high_factor: float,
    mid_factor: float,
    low_factor: float,
) -> tuple[float | None, str]:
    if model == "uniform":
        return 1.0, "uniform"
    if model == "gni":
        value = gni.get(territory)
        if value is None:
            return None, "missing_gni"
        if value >= gni_high_threshold:
            return high_factor, "band_1"
        if value >= gni_low_threshold:
            return mid_factor, "band_2"
        return low_factor, "band_3"
    if model in {"bigmac", "netflix"}:
        value = ratios.get(territory)
        if value is None:
            return None, f"missing_{model}_ratio"
        return value, model
    raise PricingError(f"unsupported pricing model: {model}")


def build_price_plan(
    *,
    price_points: list[dict[str, Any]],
    model: str = "uniform",
    gni_rows: dict[str, float] | None = None,
    ratio_rows: dict[str, float] | None = None,
    gni_high_threshold: float = 20_000.0,
    gni_low_threshold: float = 6_000.0,
    high_factor: float = 1.0,
    mid_factor: float = 0.6,
    low_factor: float = 0.3,
    max_deviation_pct: float = 35.0,
) -> dict[str, Any]:
    points = normalize_price_points(price_points)
    gni = gni_rows or {}
    ratios = ratio_rows or {}
    if gni_high_threshold < gni_low_threshold:
        raise PricingError("GNI high threshold must be greater than or equal to the low threshold")
    if any(value <= 0 for value in (high_factor, mid_factor, low_factor)):
        raise PricingError("GNI band factors must be greater than zero")
    if max_deviation_pct < 0:
        raise PricingError("max deviation must be non-negative")
    groups: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for point in points:
        groups[(point["product"], point["territory"])].append(point)
    planned: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    for (product, territory), candidates in sorted(groups.items()):
        currencies = {candidate["currency"] for candidate in candidates}
        equalized_values = {candidate["equalized_price"] for candidate in candidates}
        if len(currencies) != 1:
            raise PricingError(f"{product}/{territory}: price points mix currencies {sorted(currencies)}")
        if len(equalized_values) != 1:
            raise PricingError(f"{product}/{territory}: equalized_price must be identical across candidate price points")
        currency = next(iter(currencies))
        equalized = next(iter(equalized_values))
        factor, classification = _factor(
            territory,
            model=model,
            gni=gni,
            ratios=ratios,
            gni_high_threshold=gni_high_threshold,
            gni_low_threshold=gni_low_threshold,
            high_factor=high_factor,
            mid_factor=mid_factor,
            low_factor=low_factor,
        )
        if factor is None:
            skipped.append(
                {
                    "product": product,
                    "territory": territory,
                    "currency": currency,
                    "equalized_price": equalized,
                    "reason": classification,
                }
            )
            continue
        target = equalized * factor
        nearest = min(
            candidates,
            key=lambda item: (
                abs(math.log(item["customer_price"] / target)),
                abs(item["customer_price"] - target),
                item["customer_price"],
                item["price_point_id"],
            ),
        )
        deviation = abs(nearest["customer_price"] - target) / target * 100.0
        row = {
            "product": product,
            "territory": territory,
            "currency": currency,
            "classification": classification,
            "factor": round(factor, 4),
            "equalized_price": round(equalized, 4),
            "target_price": round(target, 4),
            "selected_price": round(nearest["customer_price"], 4),
            "price_point_id": nearest["price_point_id"],
            "deviation_pct": round(deviation, 2),
        }
        if deviation > max_deviation_pct:
            row["reason"] = f"nearest available point deviates {deviation:.2f}% (limit {max_deviation_pct:.2f}%)"
            skipped.append(row)
        else:
            planned.append(row)
    planned.sort(key=lambda item: (item["product"], item["territory"]))
    skipped.sort(key=lambda item: (item["product"], item["territory"]))
    return {
        "model": model,
        "parameters": {
            "gni_high_threshold": gni_high_threshold,
            "gni_low_threshold": gni_low_threshold,
            "high_factor": high_factor,
            "mid_factor": mid_factor,
            "low_factor": low_factor,
            "max_deviation_pct": max_deviation_pct,
        },
        "summary": {
            "territory_products": len(groups),
            "planned": len(planned),
            "skipped": len(skipped),
        },
        "planned": planned,
        "skipped": skipped,
        "note": "Local review plan only. No App Store Connect prices were changed.",
    }


def write_price_plan(plan: dict[str, Any], root: str | Path) -> tuple[Path, Path]:
    directory = Path(root).expanduser().resolve() / ".ergo-aso" / "pricing"
    directory.mkdir(parents=True, exist_ok=True)
    stem = f"{plan['model']}-latest"
    json_path = directory / f"{stem}.json"
    csv_path = directory / f"{stem}.csv"
    json_path.write_text(json.dumps(plan, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    fields = [
        "product", "territory", "currency", "classification", "factor",
        "equalized_price", "target_price", "selected_price", "price_point_id",
        "deviation_pct", "reason",
    ]
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(plan["planned"])
        writer.writerows(plan["skipped"])
    return json_path, csv_path

