from __future__ import annotations

import json
import struct
import zlib
from pathlib import Path
from typing import Any

from .dashboard import build_dashboard_data, write_dashboard
from .planner import read_current_listing
from .preflight import render_preflight_markdown, run_preflight
from .store import Store
from .workspace import create_workspace


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content.rstrip() + "\n", encoding="utf-8")


def _png_chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)


def _background_png(width: int, height: int, top: tuple[int, int, int], bottom: tuple[int, int, int]) -> bytes:
    rows = bytearray()
    for y in range(height):
        ratio = y / max(1, height - 1)
        color = bytes(
            int(top[index] + (bottom[index] - top[index]) * ratio) for index in range(3)
        )
        row = bytearray([0]) + bytearray(color * width)
        # A simple device-frame shape makes the synthetic asset visibly
        # screenshot-like without requiring Pillow or another dependency.
        if 620 <= y <= height - 90:
            left, right = int(width * 0.15), int(width * 0.85)
            row[1 + left * 3 : 1 + right * 3] = bytes((21, 32, 52)) * (right - left)
            if 660 <= y <= height - 130:
                inner_left, inner_right = left + 28, right - 28
                row[1 + inner_left * 3 : 1 + inner_right * 3] = bytes((239, 244, 250)) * (inner_right - inner_left)
        rows.extend(row)
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", header)
        + _png_chunk(b"IDAT", zlib.compress(bytes(rows), 6))
        + _png_chunk(b"IEND", b"")
    )


def create_demo(destination: str | Path, *, force: bool = False) -> dict[str, Any]:
    root = Path(destination).expanduser().resolve()
    if root.exists() and any(root.iterdir()) and not force:
        raise FileExistsError(f"demo destination is not empty: {root}; pass --force to overwrite demo files")
    root.mkdir(parents=True, exist_ok=True)
    workspace = create_workspace(
        root,
        app_id="1234567890",
        brand="Glow Up",
        concept="calorie tracker, macro counter, food diary, meal scanner",
        country="us",
        seeds=["calorie tracker", "macro counter"],
    )
    research = [
        ("calorie tracker", 0, 1, 85, 55, 96),
        ("macro counter", 1, 4, 75, 40, 92),
        ("food diary", 2, 8, 70, 45, 90),
        ("meal scanner", 4, 12, 65, 35, 90),
        ("weight loss tracker", 7, None, 72, 68, 52),
    ]
    with Store(workspace.db_path) as store:
        records = []
        for keyword, hint, own, popularity, difficulty, relevance in research:
            results = [
                {
                    "position": 1,
                    "trackName": "Calorie Tracker",
                    "subtitle": "Macro Counter & Food Diary",
                    "sellerName": "Demo Developer",
                    "averageUserRating": 4.8,
                    "userRatingCount": 125000,
                },
                {
                    "position": 2,
                    "trackName": "Demo Competitor",
                    "subtitle": "Meal Scanner and Macro Log",
                    "sellerName": "Example Studio",
                    "averageUserRating": 4.6,
                    "userRatingCount": 18000,
                },
            ]
            records.append(
                {
                    "keyword": keyword,
                    "hint_rank": hint,
                    "search_count": len(results),
                    "own_rank": own,
                    "saturation": 72,
                    "incumbent_strength": 78,
                    "rating_counts": [125000, 18000],
                    "results": results,
                    "auto_demand": max(20, 100 - hint * 9),
                    "auto_winnability": 60 if own is None else 90,
                    "auto_fit": relevance,
                    "evidence": {
                        "country": "us",
                        "autocomplete_rank": hint,
                        "note": "Synthetic demo fixture; not live market evidence.",
                    },
                }
            )
        run_id = store.save_research(
            country="us",
            seeds=["calorie tracker", "macro counter"],
            concept=workspace.project["concept"],
            app_id="1234567890",
            params={"origin": "ergo-demo-generator"},
            records=records,
            created_at="2026-12-15T12:00:00Z",
        )
        store.add_metrics(
            run_id,
            [
                {
                    "keyword": keyword,
                    "popularity": popularity,
                    "difficulty": difficulty,
                    "relevance": relevance,
                }
                for keyword, _, _, popularity, difficulty, relevance in research
            ],
            source="demo-fixture",
            observed_at="2026-12-15T12:00:00Z",
        )

    metadata = {
        "en-US": {
            "name": "Calorie Tracker — Glow Up",
            "subtitle": "Macro Counter",
            "keywords": "food diary,meal scanner",
            "promotional_text": "See your day at a glance.",
            "description": "Track calories and macros at https://example.com/help. Email help@example.com. Works with Apple Watch.",
        },
        "de-DE": {
            "name": "Kalorienzähler — Glow Up",
            "subtitle": "Makro-Zähler",
            "keywords": "ernährungstagebuch,mahlzeiten scanner",
            "promotional_text": "Deinen Tag auf einen Blick sehen.",
            "description": "Kalorien und Makros unter https://example.com/help erfassen. Schreib an help@example.com. Funktioniert mit Apple Watch.",
        },
        "es-ES": {
            "name": "Contador de calorías — Glow Up",
            "subtitle": "Contador de macros",
            "keywords": "diario de comida,escáner de comidas",
            "promotional_text": "Consulta tu día de un vistazo.",
            "description": "Registra calorías y macros en https://example.com/help. Escribe a help@example.com. Funciona con Apple Watch.",
        },
    }
    for locale, fields in metadata.items():
        for field, value in fields.items():
            _write(root / "fastlane" / "metadata" / locale / f"{field}.txt", value)

    headings = {
        "en-US": ["Track every calorie", "See your macros at a glance"],
        "de-DE": ["Jede Kalorie erfassen", "Makros auf einen Blick"],
        "es-ES": ["Registra cada caloría", "Tus macros de un vistazo"],
    }
    _write(root / "headings.json", json.dumps(headings, indent=2, ensure_ascii=False))
    app = {"name": "Glow Up", "colors": {"odd": "#FFFFFF", "even": "#16243E"}}
    _write(root / "app.json", json.dumps(app, indent=2))
    for index, colors in enumerate(
        [((19, 45, 82), (14, 118, 142)), ((242, 246, 251), (210, 228, 240))],
        start=1,
    ):
        (root / f"iphone_{index}.png").write_bytes(
            _background_png(1284, 2778, colors[0], colors[1])
        )

    catalog = {
        "sourceLanguage": "en",
        "version": "1.0",
        "strings": {
            "Settings": {
                "comment": "Navigation title",
                "localizations": {
                    "en": {"stringUnit": {"state": "translated", "value": "Settings"}},
                    "de": {"stringUnit": {"state": "translated", "value": "Einstellungen"}},
                    "es": {"stringUnit": {"state": "translated", "value": "Ajustes"}},
                },
            },
            "Welcome, %@!": {
                "comment": "Greeting",
                "localizations": {
                    "en": {"stringUnit": {"state": "translated", "value": "Welcome, %@!"}},
                    "de": {"stringUnit": {"state": "translated", "value": "Willkommen, %@!"}},
                    "es": {"stringUnit": {"state": "translated", "value": "¡Bienvenido, %@!"}},
                },
            },
        },
    }
    _write(
        root / "GlowUp" / "Localizable.xcstrings",
        json.dumps(catalog, indent=2, ensure_ascii=False),
    )
    _write(
        root / "examples" / "price-points.csv",
        """territory,product,currency,equalized_price,price_point_id,customer_price
US,monthly,USD,4.99,us_399,3.99
US,monthly,USD,4.99,us_499,4.99
DE,monthly,EUR,4.99,de_399,3.99
DE,monthly,EUR,4.99,de_499,4.99
IN,monthly,INR,399,in_129,129
IN,monthly,INR,399,in_199,199""",
    )
    _write(
        root / "examples" / "gni.csv",
        """territory,gni_per_capita_usd
US,75000
DE,45000
IN,2500""",
    )
    _write(
        root / "DEMO_README.md",
        """# Ergo ASO synthetic demo

Every value in this workspace is synthetic and exists to demonstrate the
workflow. It is not market evidence for a real app.

Try:

```bash
ergo-aso --dir . report --country us
ergo-aso --dir . plan --current
ergo-aso --dir . dashboard
ergo-aso --dir . pricing plan --price-points examples/price-points.csv --model gni --gni examples/gni.csv --write
ergo-aso --dir . preflight --locale en-US,de-DE,es-ES --output preflight.md
```
""",
    )
    with Store(workspace.db_path) as store:
        dashboard = build_dashboard_data(
            store,
            run_id,
            brand="Glow Up",
            current_fields=read_current_listing(root, "en-US"),
        )
    dashboard_path = write_dashboard(dashboard, root / "ergo-aso-report.html", force=True)
    preflight = run_preflight(root, locales=["en-US", "de-DE", "es-ES"])
    _write(root / "preflight.json", json.dumps(preflight, indent=2, ensure_ascii=False))
    _write(root / "preflight.md", render_preflight_markdown(preflight))
    return {
        "root": str(root),
        "run_id": run_id,
        "dashboard": str(dashboard_path),
        "preflight_status": preflight["status"],
        "locales": ["en-US", "de-DE", "es-ES"],
        "note": "Synthetic demo data only; not live market evidence.",
    }

