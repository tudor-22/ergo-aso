from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, TextIO

from . import __version__
from .apple import normalize_country
from .apple_ads import (
    APP_STORE_GENRES,
    AppleAdsClient,
    default_insight_range,
    load_apple_ads_config,
)
from .audit import SUPPORTED_LOCALES, audit_metadata
from .asc_api import AscClient, load_asc_config
from .asc_metadata import fetch_remote_metadata, write_remote_metadata
from .asc_push import (
    apply_remote_metadata_plan,
    plan_remote_metadata_push,
    verify_remote_metadata_push,
    write_push_result,
)
from .demo import create_demo
from .headings import (
    ScreenshotHeadingsTranslator,
    prepare_headings,
    translate_headings,
    write_headings,
)
from .metrics import load_metrics
from .planner import COUNTRY_LOCALES, build_plan, read_current_listing, write_plan
from .preflight import run_preflight
from .pricing import build_price_plan, load_factor_table, load_price_points, write_price_plan
from .research import ResearchOptions, run_research
from .rendering import run_screenshot_render
from .store import Store
from .swift_scan import scan_swift_tree
from .translation import (
    ChatCompletionsTranslator,
    load_provider_config,
    read_metadata_fields,
    translate_locale_batch,
    validate_translation,
    write_translated_locales,
)
from .tracking import TrackingOptions, track_snapshot
from .workspace import Workspace, effective_db_path
from .xcstrings import (
    XCODE_LOCALES,
    XcstringsTranslator,
    audit_catalog,
    prepare_catalog,
    translate_catalog,
    write_catalog,
)


SUPPORTED_PROTOCOLS = {"2024-11-05", "2025-03-26", "2025-06-18"}
LATEST_PROTOCOL = "2025-06-18"

TOOLS: list[dict[str, Any]] = [
    {
        "name": "get_project_summary",
        "description": (
            "Show the local Ergo ASO project settings and recent research snapshots. "
            "Use this first to discover available run IDs and storefronts."
        ),
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
        "annotations": {"readOnlyHint": True, "openWorldHint": False},
    },
    {
        "name": "research_keywords",
        "description": (
            "Collect a new public App Store snapshot for keyword seeds: Apple autocomplete, "
            "visible search results, competitor vocabulary, rating barriers, and own-app rank. "
            "Public-signal demand is explicitly not Apple Ads popularity. This can make several "
            "dozen public requests; lower max_candidates for a fast call."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "seeds": {"type": "array", "items": {"type": "string", "minLength": 1}, "maxItems": 20},
                "candidates": {"type": "array", "items": {"type": "string", "minLength": 1}, "maxItems": 100},
                "competitor_ids": {"type": "array", "items": {"type": "string"}, "maxItems": 20},
                "country": {"type": "string", "default": "us"},
                "countries": {
                    "type": "array",
                    "items": {"type": "string", "minLength": 2},
                    "maxItems": 20,
                    "description": "Multiple Storefronts for a batch; mutually exclusive with country",
                },
                "concept": {"type": "string"},
                "app_id": {"type": "string"},
                "max_candidates": {"type": "integer", "minimum": 1, "maximum": 100, "default": 25},
                "result_limit": {"type": "integer", "minimum": 1, "maximum": 200, "default": 25},
                "request_delay": {"type": "number", "minimum": 0, "maximum": 5, "default": 0.15},
            },
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "openWorldHint": True},
    },
    {
        "name": "get_keyword_opportunities",
        "description": (
            "Read a ranked snapshot of keyword opportunities with demand, winnability, fit, "
            "opportunity, provenance, and confidence. Does not make network requests."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "run_id": {"type": "integer", "minimum": 1},
                "country": {"type": "string"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 500, "default": 50},
            },
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "openWorldHint": False},
    },
    {
        "name": "import_keyword_metrics",
        "description": (
            "Import measured popularity, difficulty, and optional relevance from a local "
            "CSV, TSV, or JSON file into a research snapshot. Re-scores the snapshot and labels "
            "the provenance as measured or mixed."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Path relative to the project directory, or an absolute path"},
                "source": {"type": "string", "description": "Provider label such as astro or apple-ads"},
                "country": {"type": "string"},
                "run_id": {"type": "integer", "minimum": 1},
            },
            "required": ["path", "source"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "openWorldHint": False},
    },
    {
        "name": "import_apple_ads_suggestions",
        "description": (
            "Query the first-party Apple Ads Platform API for keyword suggestions and their "
            "relative 0–100 popularity, scoped to one App Store country or region, then import "
            "them into a local snapshot. Requires Apple Ads API credentials configured locally "
            "with `ergo-aso ads configure`. This is read-only at Apple; it never creates or "
            "changes an ad campaign."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "app_id": {"type": "string", "description": "App Store Adam ID; defaults to the project app ID"},
                "terms": {
                    "type": "array",
                    "items": {"type": "string", "minLength": 1},
                    "maxItems": 20,
                    "description": "Seed terms; defaults to project seeds",
                },
                "country": {"type": "string", "description": "Storefront; defaults to project country"},
                "run_id": {"type": "integer", "minimum": 1, "description": "Target snapshot; defaults to latest for the Storefront"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 2000, "default": 200},
            },
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "openWorldHint": True},
    },
    {
        "name": "import_apple_ads_insights",
        "description": (
            "Import Apple's first-party top search terms for an App Store country/region and "
            "genre, with country-wide 1–100 relative popularity. Useful for seedless discovery. "
            "Dates default to the latest complete UTC week or month. This only reads Apple's "
            "Insights endpoint and updates the local snapshot."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "country": {"type": "string", "description": "Storefront; defaults to project country"},
                "genre": {
                    "type": "string",
                    "enum": sorted(APP_STORE_GENRES),
                    "description": "Apple App Store genre enum",
                },
                "period": {"type": "string", "enum": ["month", "week"], "default": "month"},
                "start": {"type": "string", "description": "UTC start date YYYY-MM-DD; defaults with end"},
                "end": {"type": "string", "description": "UTC end date YYYY-MM-DD; defaults with start"},
                "run_id": {"type": "integer", "minimum": 1},
                "limit": {"type": "integer", "minimum": 1, "maximum": 20000, "default": 500},
            },
            "required": ["genre"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "openWorldHint": True},
    },
    {
        "name": "plan_metadata",
        "description": (
            "Allocate eligible keywords across the 30/30/100-character name, subtitle, and "
            "keyword fields. By default it only returns a plan. Set write=true only when the "
            "user wants fastlane metadata files written; force=true is never implicit."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "brand": {"type": "string", "minLength": 1},
                "run_id": {"type": "integer", "minimum": 1},
                "locale": {"type": "string"},
                "min_fit": {"type": "number", "minimum": 0, "maximum": 100, "default": 55},
                "compare_current": {
                    "type": "boolean",
                    "default": False,
                    "description": "Compare against existing fastlane name/subtitle/keyword files",
                },
                "write": {"type": "boolean", "default": False},
                "force": {"type": "boolean", "default": False},
            },
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": True, "openWorldHint": False},
    },
    {
        "name": "audit_metadata",
        "description": (
            "Run deterministic checks on fastlane metadata: field limits, duplicate surface "
            "words, product-name placement, protected URLs/emails/placeholders, and translation "
            "drift. It cannot prove semantic translation quality."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "source_locale": {"type": "string", "default": "en-US"},
            },
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "openWorldHint": False},
    },
    {
        "name": "translate_metadata",
        "description": (
            "Translate existing fastlane metadata into one or more App Store locales through "
            "the locally configured DeepSeek/OpenAI-compatible provider. Previews by default. "
            "Set write=true only when the user wants validated fastlane files created; force "
            "is never implicit and partial writes require explicit partial=true."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "source_locale": {"type": "string", "default": "en-US"},
                "locales": {
                    "type": "array",
                    "items": {"type": "string"},
                    "maxItems": 50,
                    "description": "Target App Store locales",
                },
                "all": {"type": "boolean", "default": False, "description": "Translate all other 49 locales"},
                "provider": {"type": "string", "enum": ["deepseek", "openai"]},
                "model": {"type": "string"},
                "base_url": {"type": "string"},
                "glossary": {"type": "object", "description": "Sense/domain context or locale mappings"},
                "brand": {"type": "string"},
                "concurrency": {"type": "integer", "minimum": 1, "maximum": 12, "default": 4},
                "write": {"type": "boolean", "default": False},
                "force": {"type": "boolean", "default": False},
                "partial": {"type": "boolean", "default": False},
            },
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": True, "openWorldHint": True},
    },
    {
        "name": "get_keyword_history",
        "description": "Return own-rank and public evidence history for one normalized keyword across snapshots.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "keyword": {"type": "string", "minLength": 1},
                "country": {"type": "string"},
            },
            "required": ["keyword"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "openWorldHint": False},
    },
    {
        "name": "localize_xcstrings",
        "description": (
            "Translate missing values in an Xcode String Catalog through the locally configured "
            "OpenAI-compatible provider. Preserves existing translations and complex plural/device "
            "variations, validates placeholders/atoms, previews by default, and writes atomically "
            "with a backup only when write=true."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": ".xcstrings file or project directory; defaults to project"},
                "locales": {
                    "type": "array",
                    "items": {"type": "string"},
                    "maxItems": 60,
                },
                "all": {"type": "boolean", "default": False},
                "provider": {"type": "string", "enum": ["deepseek", "openai"]},
                "model": {"type": "string"},
                "base_url": {"type": "string"},
                "glossary": {"type": "object"},
                "brand": {"type": "string"},
                "concurrency": {"type": "integer", "minimum": 1, "maximum": 12, "default": 4},
                "batch_size": {"type": "integer", "minimum": 1, "maximum": 100, "default": 60},
                "repair_identical": {"type": "boolean", "default": False},
                "write": {"type": "boolean", "default": False},
                "partial": {"type": "boolean", "default": False},
            },
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": True, "openWorldHint": True},
    },
    {
        "name": "localize_screenshot_headings",
        "description": (
            "Translate missing App Store screenshot-heading arrays in headings.json through the "
            "locally configured provider. Preserves screenshot order and existing locales, "
            "validates protected content and renderer length, previews by default, and writes "
            "atomically with a backup only when write=true."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "headings.json path; defaults to project headings.json"},
                "source_locale": {"type": "string", "default": "en-US"},
                "locales": {
                    "type": "array",
                    "items": {"type": "string"},
                    "maxItems": 50,
                },
                "all": {"type": "boolean", "default": False},
                "provider": {"type": "string", "enum": ["deepseek", "openai"]},
                "model": {"type": "string"},
                "base_url": {"type": "string"},
                "glossary": {"type": "object"},
                "brand": {"type": "string"},
                "concurrency": {"type": "integer", "minimum": 1, "maximum": 12, "default": 4},
                "replace_existing": {"type": "boolean", "default": False},
                "write": {"type": "boolean", "default": False},
                "partial": {"type": "boolean", "default": False},
            },
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": True, "openWorldHint": True},
    },
    {
        "name": "run_preflight",
        "description": (
            "Run a read-only release-readiness audit across research provenance, metadata, "
            "selected locale coverage, screenshot headings/rendering, String Catalog coverage, "
            "and remaining manual App Review steps."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "country": {"type": "string"},
                "locales": {"type": "array", "items": {"type": "string"}, "maxItems": 50},
                "source_locale": {"type": "string", "default": "en-US"},
            },
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
    },
    {
        "name": "plan_worldwide_pricing",
        "description": (
            "Build a local, reviewable per-territory price plan from an exported discrete App Store "
            "price-point catalog and optional GNI/Big Mac/Netflix ratio table. Selects the nearest "
            "local points, reports deviations/skips, and never changes App Store Connect prices."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "price_points_path": {"type": "string"},
                "model": {"type": "string", "enum": ["uniform", "gni", "bigmac", "netflix"], "default": "uniform"},
                "gni_path": {"type": "string"},
                "ratios_path": {"type": "string"},
                "gni_high_threshold": {"type": "number", "minimum": 0, "default": 20000},
                "gni_low_threshold": {"type": "number", "minimum": 0, "default": 6000},
                "high_factor": {"type": "number", "exclusiveMinimum": 0, "default": 1.0},
                "mid_factor": {"type": "number", "exclusiveMinimum": 0, "default": 0.6},
                "low_factor": {"type": "number", "exclusiveMinimum": 0, "default": 0.3},
                "max_deviation_pct": {"type": "number", "minimum": 0, "default": 35},
                "write": {"type": "boolean", "default": False},
            },
            "required": ["price_points_path"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "openWorldHint": False},
    },
    {
        "name": "render_screenshots",
        "description": (
            "Validate headings/app colors/background PNG dimensions, invoke the bundled Playwright "
            "renderer, and return structured fit-log and shrink warnings. Writes only rendered PNGs "
            "inside the selected project's out directory."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "default": "."},
                "device": {"type": "string"},
                "locale": {"type": "string"},
                "timeout": {"type": "number", "minimum": 1, "maximum": 3600, "default": 300},
                "fail_on_shrink": {"type": "boolean", "default": False},
            },
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "openWorldHint": False},
    },
    {
        "name": "create_demo_workspace",
        "description": (
            "Generate a complete offline synthetic Ergo ASO demo workspace with research, "
            "three locales, metadata, screenshot assets, String Catalog, pricing inputs, dashboard, "
            "and preflight. Refuses a non-empty destination unless force=true."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "destination": {"type": "string", "default": "ergo-aso-demo"},
                "force": {"type": "boolean", "default": False},
            },
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": True, "openWorldHint": False},
    },
    {
        "name": "asc_pull_metadata",
        "description": (
            "Read the current/pre-release App Store Connect appInfo and version localizations "
            "into a locale snapshot. Previews locally by default; write=true writes fastlane "
            "metadata with backups, and force=true is required to replace different existing files. "
            "Never mutates App Store Connect."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "app_id": {"type": "string", "description": "Defaults to project app ID"},
                "platform": {"type": "string", "default": "IOS"},
                "version_id": {"type": "string"},
                "version": {"type": "string", "description": "Version string such as 2.1.0"},
                "app_info_id": {"type": "string"},
                "write": {"type": "boolean", "default": False},
                "force": {"type": "boolean", "default": False},
            },
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": True, "openWorldHint": True},
    },
    {
        "name": "asc_push_metadata",
        "description": (
            "Diff local fastlane metadata against existing App Store Connect localization resources. "
            "Always dry-run by default. Only apply=true sends PATCH requests; the tool then fetches "
            "fresh remote state and verifies every intended field. It never creates missing localization "
            "resources and never changes screenshots, pricing, or review state."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "app_id": {"type": "string"},
                "platform": {"type": "string", "default": "IOS"},
                "version_id": {"type": "string"},
                "version": {"type": "string"},
                "app_info_id": {"type": "string"},
                "apply": {"type": "boolean", "default": False},
            },
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": True, "openWorldHint": True},
    },
    {
        "name": "audit_xcstrings",
        "description": (
            "Audit existing Xcode String Catalog translations for protected placeholder/atom/line-break "
            "corruption and identical-to-source values. Read-only; plural/device variations are reported "
            "as skipped."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "default": "."},
            },
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
    },
    {
        "name": "track_keyword_rankings",
        "description": (
            "Re-search the exact keywords in an existing snapshot, record a new local history run, "
            "carry measured provider metrics forward, and return rank moves. Uses public App Store "
            "search results and never changes remote state."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "run_id": {"type": "integer", "minimum": 1},
                "country": {"type": "string"},
                "app_id": {"type": "string"},
                "max_keywords": {"type": "integer", "minimum": 1, "maximum": 2000, "default": 200},
                "result_limit": {"type": "integer", "minimum": 1, "maximum": 200, "default": 25},
                "request_delay": {"type": "number", "minimum": 0, "maximum": 5, "default": 0.15},
            },
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "openWorldHint": True},
    },
    {
        "name": "scan_swift_literals",
        "description": (
            "Read-only conservative scan of Swift files for hardcoded user-visible literals at "
            "common SwiftUI/UIKit call sites. Labels interpolated strings for manual format "
            "conversion and never edits source."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "default": "."},
            },
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
    },
]


class ToolInputError(ValueError):
    pass


def tool_dispatch(
    workspace: Workspace,
    name: str,
    arguments: dict[str, Any],
    *,
    research_runner=run_research,
) -> dict[str, Any]:
    if name == "get_project_summary":
        with Store(effective_db_path(workspace)) as store:
            runs = [
                {
                    "id": row["id"],
                    "created_at": row["created_at"],
                    "country": row["country"],
                    "seeds": json.loads(row["seeds_json"]),
                    "concept": row["concept"],
                    "app_id": row["app_id"],
                }
                for row in store.list_runs(20)
            ]
        return {"project": workspace.project, "runs": runs}

    if name == "research_keywords":
        project = workspace.project
        seeds = [str(value) for value in arguments.get("seeds", [])]
        candidates = [str(value) for value in arguments.get("candidates", [])]
        if not seeds and not candidates:
            raise ToolInputError("research_keywords needs at least one seed or candidate")
        if arguments.get("country") and arguments.get("countries"):
            raise ToolInputError("research_keywords accepts country or countries, not both")
        requested_countries = arguments.get("countries") or (
            [arguments["country"]] if arguments.get("country") else [project.get("country") or "us"]
        )
        countries = list(dict.fromkeys(normalize_country(str(value)) for value in requested_countries))
        base = {
            "seeds": seeds,
            "candidates": candidates,
            "concept": arguments.get("concept", project.get("concept")),
            "app_id": str(arguments.get("app_id") or project.get("app_id") or "") or None,
            "competitor_ids": [str(value) for value in arguments.get("competitor_ids", [])],
            "max_candidates": max(1, min(100, int(arguments.get("max_candidates", 25)))),
            "result_limit": max(1, min(200, int(arguments.get("result_limit", 25)))),
            "request_delay": max(0.0, min(5.0, float(arguments.get("request_delay", 0.15)))),
        }
        results: list[dict[str, Any]] = []
        with Store(effective_db_path(workspace)) as store:
            for country in countries:
                result = research_runner(ResearchOptions(country=country, **base), store)
                results.append({"country": country, **result})
        return results[0] if len(results) == 1 else {"runs": results}

    if name == "get_keyword_opportunities":
        with Store(effective_db_path(workspace)) as store:
            run = _select_run(store, arguments)
            rows = store.scored_keywords(run["id"])
        limit = max(1, min(500, int(arguments.get("limit", 50))))
        return {
            "run_id": run["id"],
            "created_at": run["created_at"],
            "country": run["country"],
            "concept": run["concept"],
            "app_id": run["app_id"],
            "keywords": rows[:limit],
        }

    if name == "import_keyword_metrics":
        relative = arguments.get("path")
        source = str(arguments.get("source") or "").strip()
        if not relative or not source:
            raise ToolInputError("import_keyword_metrics needs path and source")
        path = Path(str(relative)).expanduser()
        if not path.is_absolute():
            path = workspace.root / path
        with Store(effective_db_path(workspace)) as store:
            run = _select_run(store, arguments)
            country = normalize_country(arguments.get("country") or run["country"])
            rows = load_metrics(path, country=country)
            imported = store.add_metrics(run["id"], rows, source=source)
            top = store.scored_keywords(run["id"])[:25]
        return {"run_id": run["id"], "country": country, "source": source, "imported": imported, "keywords": top}

    if name == "import_apple_ads_suggestions":
        project = workspace.project
        app_id = str(arguments.get("app_id") or project.get("app_id") or "").strip()
        if not app_id:
            raise ToolInputError("import_apple_ads_suggestions needs app_id or a project configured with an app ID")
        country = normalize_country(arguments.get("country") or project.get("country") or "us")
        terms = [str(value) for value in (arguments.get("terms") or project.get("seeds") or [])]
        client = AppleAdsClient(load_apple_ads_config())
        suggestions = client.keyword_suggestions(
            app_id,
            country=country,
            terms=terms or None,
            max_results=max(1, min(2000, int(arguments.get("limit", 200)))),
        )
        with Store(effective_db_path(workspace)) as store:
            if arguments.get("run_id") is not None:
                run = store.get_run(int(arguments["run_id"]))
            else:
                run = store.latest_run(country)
            if run is None:
                run_id = store.save_research(
                    country=country,
                    seeds=terms,
                    concept=project.get("concept"),
                    app_id=app_id,
                    params={"origin": "apple-ads-mcp-suggest"},
                    records=[],
                )
            else:
                run_id = int(run["id"])
            imported = store.add_metrics(
                run_id,
                [{"keyword": row["keyword"], "popularity": row["popularity"]} for row in suggestions],
                source="apple-ads",
            )
            top = store.scored_keywords(run_id)[:50]
        return {
            "run_id": run_id,
            "country": country,
            "source": "apple-ads",
            "imported": imported,
            "keywords": top,
        }

    if name == "import_apple_ads_insights":
        project = workspace.project
        country = normalize_country(arguments.get("country") or project.get("country") or "us")
        genre = str(arguments.get("genre") or "").upper()
        period = str(arguments.get("period") or "month")
        start, end = arguments.get("start"), arguments.get("end")
        if bool(start) != bool(end):
            raise ToolInputError("import_apple_ads_insights needs both start and end, or neither")
        if start and end:
            granularity = "MONTHLY" if period == "month" else "WEEKLY_SUN_SAT"
        else:
            start, end, granularity = default_insight_range(
                period, today=datetime.now(timezone.utc).date()
            )
        client = AppleAdsClient(load_apple_ads_config())
        rows = client.search_term_popularity(
            country=country,
            genre=genre,
            start=str(start),
            end=str(end),
            granularity=granularity,
            max_results=max(1, min(20000, int(arguments.get("limit", 500)))),
        )
        with Store(effective_db_path(workspace)) as store:
            if arguments.get("run_id") is not None:
                run = store.get_run(int(arguments["run_id"]))
            else:
                run = store.latest_run(country)
            if run is None:
                run_id = store.save_research(
                    country=country,
                    seeds=[],
                    concept=project.get("concept"),
                    app_id=project.get("app_id"),
                    params={
                        "origin": "apple-ads-mcp-insights",
                        "genre": genre,
                        "granularity": granularity,
                        "start": start,
                        "end": end,
                    },
                    records=[],
                )
            else:
                run_id = int(run["id"])
            imported = store.add_metrics(
                run_id,
                [{"keyword": row["keyword"], "popularity": row["popularity"]} for row in rows],
                source="apple-ads",
            )
            top = store.scored_keywords(run_id)[:50]
        return {
            "run_id": run_id,
            "country": country,
            "genre": genre,
            "start": start,
            "end": end,
            "granularity": granularity,
            "source": "apple-ads-insights",
            "imported": imported,
            "keywords": top,
        }

    if name == "plan_metadata":
        brand = str(arguments.get("brand") or workspace.project.get("brand") or "").strip()
        if not brand:
            raise ToolInputError("plan_metadata needs brand or a project configured with a brand")
        with Store(effective_db_path(workspace)) as store:
            run = _select_run(store, arguments)
            locale = arguments.get("locale") or COUNTRY_LOCALES.get(run["country"], run["country"])
            current_fields = (
                read_current_listing(workspace.root, locale)
                if arguments.get("compare_current", False)
                else None
            )
            plan = build_plan(
                store.scored_keywords(run["id"]),
                brand=brand,
                country=run["country"],
                locale=locale,
                min_fit=max(0.0, min(100.0, float(arguments.get("min_fit", 55)))),
                current_fields=current_fields,
            )
            written: list[str] = []
            if arguments.get("write", False):
                written = [
                    str(path)
                    for path in write_plan(plan, workspace.root, force=bool(arguments.get("force", False)))
                ]
                store.save_plan(
                    run_id=run["id"],
                    brand=plan["brand"],
                    country=plan["country"],
                    name=plan["name"],
                    subtitle=plan["subtitle"],
                    keywords=plan["keywords"],
                    plan=plan,
                )
        return {**plan, "written": written}

    if name == "audit_metadata":
        return audit_metadata(
            workspace.root,
            source_locale=str(arguments.get("source_locale") or "en-US"),
        )

    if name == "translate_metadata":
        source_locale = str(arguments.get("source_locale") or "en-US")
        locales = [str(value) for value in (arguments.get("locales") or [])]
        if arguments.get("all", False):
            locales = sorted(SUPPORTED_LOCALES)
        locales = [locale for locale in dict.fromkeys(locales) if locale != source_locale]
        if not locales:
            raise ToolInputError("translate_metadata needs locales or all=true")
        source_fields = read_metadata_fields(workspace.root, source_locale)
        source_errors = validate_translation(source_fields, source_fields, source_locale)
        if source_errors:
            raise ToolInputError("source metadata is invalid: " + "; ".join(source_errors))
        config = load_provider_config(
            config_path=Path("~/.ergo-aso/config.json").expanduser(),
            provider=arguments.get("provider"),
            base_url=arguments.get("base_url"),
            model=arguments.get("model"),
        )
        batch = translate_locale_batch(
            source_fields=source_fields,
            locales=locales,
            translator=_translation_translator(config),
            brand=arguments.get("brand") or workspace.project.get("brand"),
            glossary=arguments.get("glossary") or {},
            workers=max(1, min(12, int(arguments.get("concurrency", 4)))),
        )
        batch["source_locale"] = source_locale
        batch["provider"] = config.provider
        batch["model"] = config.model
        if arguments.get("write", False) and (batch["ok"] or arguments.get("partial", False)):
            try:
                written = [
                    str(path)
                    for path in write_translated_locales(
                        batch,
                        root=workspace.root,
                        force=bool(arguments.get("force", False)),
                    )
                ]
                batch["written"] = written
            except FileExistsError as exc:
                batch["write_error"] = str(exc)
        elif arguments.get("write", False) and not batch["ok"]:
            batch["write_error"] = "validation failed; no files written without partial=true"
        return batch

    if name == "localize_xcstrings":
        raw_path = str(arguments.get("path") or workspace.root)
        source = Path(raw_path).expanduser()
        if not source.is_absolute():
            source = workspace.root / source
        source = source.resolve()
        if source.is_dir():
            paths = sorted(source.rglob("*.xcstrings"))
        elif source.is_file() and source.suffix == ".xcstrings":
            paths = [source]
        else:
            raise ToolInputError(f"{source} is not a .xcstrings file or project directory")
        if not paths:
            raise ToolInputError(f"no .xcstrings files found under {source}")
        locales = [str(value) for value in (arguments.get("locales") or [])]
        if arguments.get("all", False):
            locales = sorted(XCODE_LOCALES)
        if not locales:
            raise ToolInputError("localize_xcstrings needs locales or all=true")
        config = load_provider_config(
            config_path=Path("~/.ergo-aso/config.json").expanduser(),
            provider=arguments.get("provider"),
            base_url=arguments.get("base_url"),
            model=arguments.get("model"),
        )
        translator = _xcstrings_translator(
            config, max(1, min(100, int(arguments.get("batch_size", 60))))
        )
        reports = []
        for catalog_path in paths:
            try:
                plan = prepare_catalog(
                    catalog_path,
                    locales=locales,
                    repair_identical=bool(arguments.get("repair_identical", False)),
                )
                batch = translate_catalog(
                    plan,
                    translator,
                    workers=max(1, min(12, int(arguments.get("concurrency", 4)))),
                    glossary=arguments.get("glossary") or {},
                    brand=arguments.get("brand") or workspace.project.get("brand"),
                )
                report = {
                    "catalog": str(catalog_path),
                    "source_language": plan.source_language,
                    "targets": plan.targets,
                    "entry_count": len(plan.entries),
                    "skipped": plan.skipped,
                    **batch,
                }
                if arguments.get("write", False):
                    try:
                        report["write"] = write_catalog(
                            plan,
                            batch,
                            workspace_root=workspace.root,
                            partial=bool(arguments.get("partial", False)),
                        )
                    except Exception as exc:
                        report["write_error"] = str(exc)
                        report["ok"] = False
                reports.append(report)
            except Exception as exc:
                reports.append({"catalog": str(catalog_path), "ok": False, "errors": [str(exc)]})
        return {"ok": all(report.get("ok", False) for report in reports), "catalogs": reports}

    if name == "audit_xcstrings":
        source = Path(str(arguments.get("path") or ".")).expanduser()
        if not source.is_absolute():
            source = workspace.root / source
        source = source.resolve()
        if source.is_dir():
            paths = sorted(source.rglob("*.xcstrings"))
        elif source.is_file() and source.suffix == ".xcstrings":
            paths = [source]
        else:
            raise ToolInputError(f"{source} is not a .xcstrings file or project directory")
        if not paths:
            raise ToolInputError(f"no .xcstrings files found under {source}")
        catalogs = [audit_catalog(path) for path in paths]
        return {"ok": all(item["summary"]["ok"] for item in catalogs), "catalogs": catalogs}

    if name == "localize_screenshot_headings":
        raw_path = str(arguments.get("path") or "headings.json")
        path = Path(raw_path).expanduser()
        if not path.is_absolute():
            path = workspace.root / path
        source_locale = str(arguments.get("source_locale") or "en-US")
        locales = [str(value) for value in (arguments.get("locales") or [])]
        if arguments.get("all", False):
            locales = sorted(SUPPORTED_LOCALES)
        if not locales:
            raise ToolInputError("localize_screenshot_headings needs locales or all=true")
        plan = prepare_headings(
            path,
            source_locale=source_locale,
            locales=locales,
            replace_existing=bool(arguments.get("replace_existing", False)),
        )
        config = load_provider_config(
            config_path=Path("~/.ergo-aso/config.json").expanduser(),
            provider=arguments.get("provider"),
            base_url=arguments.get("base_url"),
            model=arguments.get("model"),
        )
        batch = translate_headings(
            plan,
            _headings_translator(config),
            workers=max(1, min(12, int(arguments.get("concurrency", 4)))),
            brand=arguments.get("brand") or workspace.project.get("brand"),
            glossary=arguments.get("glossary") or {},
        )
        batch["provider"] = config.provider
        batch["model"] = config.model
        batch["source_locale"] = source_locale
        batch["path"] = str(plan.path)
        if arguments.get("write", False):
            try:
                batch["write"] = write_headings(
                    plan,
                    batch,
                    workspace_root=workspace.root,
                    partial=bool(arguments.get("partial", False)),
                )
            except Exception as exc:
                batch["write_error"] = str(exc)
                batch["ok"] = False
        return batch

    if name == "run_preflight":
        return run_preflight(
            workspace.root,
            country=arguments.get("country") or workspace.project.get("country"),
            locales=arguments.get("locales") or None,
            source_locale=str(arguments.get("source_locale") or "en-US"),
            db=effective_db_path(workspace),
        )

    if name == "plan_worldwide_pricing":
        def resolve_pricing_path(value: str) -> Path:
            path = Path(value).expanduser()
            return path if path.is_absolute() else workspace.root / path

        model = str(arguments.get("model") or "uniform")
        points = load_price_points(resolve_pricing_path(str(arguments.get("price_points_path") or "")))
        gni = {}
        ratios = {}
        if model == "gni":
            if not arguments.get("gni_path"):
                raise ToolInputError("gni model needs gni_path")
            gni = load_factor_table(
                resolve_pricing_path(str(arguments["gni_path"])),
                value_field="gni_per_capita_usd",
            )
        elif model in {"bigmac", "netflix"}:
            if not arguments.get("ratios_path"):
                raise ToolInputError(f"{model} model needs ratios_path")
            ratios = load_factor_table(
                resolve_pricing_path(str(arguments["ratios_path"])),
                value_field="ratio",
            )
        plan = build_price_plan(
            price_points=points,
            model=model,
            gni_rows=gni,
            ratio_rows=ratios,
            gni_high_threshold=float(arguments.get("gni_high_threshold", 20000)),
            gni_low_threshold=float(arguments.get("gni_low_threshold", 6000)),
            high_factor=float(arguments.get("high_factor", 1.0)),
            mid_factor=float(arguments.get("mid_factor", 0.6)),
            low_factor=float(arguments.get("low_factor", 0.3)),
            max_deviation_pct=float(arguments.get("max_deviation_pct", 35)),
        )
        if arguments.get("write", False):
            json_path, csv_path = write_price_plan(plan, workspace.root)
            plan["files"] = {"json": str(json_path), "csv": str(csv_path)}
        return plan

    if name == "render_screenshots":
        path = Path(str(arguments.get("path") or ".")).expanduser()
        if not path.is_absolute():
            path = workspace.root / path
        return run_screenshot_render(
            path,
            device=arguments.get("device"),
            locale=arguments.get("locale"),
            timeout=max(1.0, min(3600.0, float(arguments.get("timeout", 300)))),
            fail_on_shrink=bool(arguments.get("fail_on_shrink", False)),
        )

    if name == "create_demo_workspace":
        destination = Path(str(arguments.get("destination") or "ergo-aso-demo")).expanduser()
        if not destination.is_absolute():
            destination = workspace.root / destination
        return create_demo(destination, force=bool(arguments.get("force", False)))

    if name == "asc_pull_metadata":
        app_id = str(arguments.get("app_id") or workspace.project.get("app_id") or "").strip()
        if not app_id:
            raise ToolInputError("asc_pull_metadata needs app_id or a project configured with an app ID")
        client = AscClient(load_asc_config())
        snapshot = fetch_remote_metadata(
            client,
            app_id=app_id,
            platform=str(arguments.get("platform") or "IOS"),
            version_id=arguments.get("version_id"),
            version_string=arguments.get("version"),
            app_info_id=arguments.get("app_info_id"),
        )
        write_result = write_remote_metadata(
            snapshot,
            root=workspace.root,
            write=bool(arguments.get("write", False)),
            force=bool(arguments.get("force", False)),
        )
        return {"snapshot": snapshot, "write": write_result}

    if name == "asc_push_metadata":
        app_id = str(arguments.get("app_id") or workspace.project.get("app_id") or "").strip()
        if not app_id:
            raise ToolInputError("asc_push_metadata needs app_id or a project configured with an app ID")
        client = AscClient(load_asc_config())
        snapshot = fetch_remote_metadata(
            client,
            app_id=app_id,
            platform=str(arguments.get("platform") or "IOS"),
            version_id=arguments.get("version_id"),
            version_string=arguments.get("version"),
            app_info_id=arguments.get("app_info_id"),
        )
        plan = plan_remote_metadata_push(snapshot, root=workspace.root)
        result: dict[str, Any] = {"app_id": app_id, "plan": plan, "applied": False, "dry_run": True}
        if arguments.get("apply", False):
            execution = apply_remote_metadata_plan(client, plan)
            verification = verify_remote_metadata_push(client, plan)
            result.update(
                {
                    "applied": bool(execution["responses"]),
                    "dry_run": False,
                    "execution": execution,
                    "verification": verification,
                    "ok": execution["ok"] and verification["verified"],
                }
            )
            result["result_path"] = str(write_push_result(result, root=workspace.root))
        return result

    if name == "track_keyword_rankings":
        with Store(effective_db_path(workspace)) as store:
            run = _select_run(store, arguments)
            return track_snapshot(
                TrackingOptions(
                    run_id=int(run["id"]),
                    max_keywords=max(1, min(2000, int(arguments.get("max_keywords", 200)))),
                    result_limit=max(1, min(200, int(arguments.get("result_limit", 25)))),
                    request_delay=max(0.0, min(5.0, float(arguments.get("request_delay", 0.15)))),
                    app_id=arguments.get("app_id"),
                ),
                store,
            )

    if name == "scan_swift_literals":
        path = Path(str(arguments.get("path") or ".")).expanduser()
        if not path.is_absolute():
            path = workspace.root / path
        return scan_swift_tree(path)

    if name == "get_keyword_history":
        keyword = str(arguments.get("keyword") or "").strip()
        if not keyword:
            raise ToolInputError("get_keyword_history needs keyword")
        country = arguments.get("country")
        with Store(effective_db_path(workspace)) as store:
            rows = [
                dict(row)
                for row in store.keyword_history(
                    keyword, normalize_country(country) if country else None
                )
            ]
        return {"keyword": keyword, "observations": rows}

    raise ToolInputError(f"unknown tool: {name}")


def _select_run(store: Store, arguments: dict[str, Any]) -> Any:
    if arguments.get("run_id") is not None:
        run_id = int(arguments["run_id"])
        if run_id < 1:
            raise ToolInputError("run_id must be positive")
        return store.get_run(run_id)
    country = arguments.get("country")
    run = store.latest_run(normalize_country(country) if country else None)
    if run is None:
        raise ToolInputError("no research snapshots exist; call research_keywords first")
    return run


def _translation_translator(config) -> ChatCompletionsTranslator:
    return ChatCompletionsTranslator(config)


def _xcstrings_translator(config, batch_size: int) -> XcstringsTranslator:
    return XcstringsTranslator(config, batch_size=batch_size)


def _headings_translator(config) -> ScreenshotHeadingsTranslator:
    return ScreenshotHeadingsTranslator(config)


def _response(request_id: Any, result: Any) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def _error(request_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


def handle_message(workspace: Workspace, message: dict[str, Any], *, research_runner=run_research) -> dict[str, Any] | None:
    method = message.get("method")
    request_id = message.get("id")
    params = message.get("params") or {}
    if method and method.startswith("notifications/"):
        return None
    try:
        if method == "initialize":
            requested = str(params.get("protocolVersion") or "")
            protocol = requested if requested in SUPPORTED_PROTOCOLS else LATEST_PROTOCOL
            return _response(
                request_id,
                {
                    "protocolVersion": protocol,
                    "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": {"name": "ergo-aso", "version": __version__},
                    "instructions": (
                        "Ergo ASO is local-first. Start with get_project_summary. Public Apple "
                        "signals are not measured popularity; preserve the confidence labels."
                    ),
                },
            )
        if method == "ping":
            return _response(request_id, {})
        if method == "tools/list":
            return _response(request_id, {"tools": TOOLS})
        if method == "tools/call":
            name = str(params.get("name") or "")
            arguments = params.get("arguments") or {}
            if not isinstance(arguments, dict):
                return _error(request_id, -32602, "tools/call arguments must be an object")
            known = {tool["name"] for tool in TOOLS}
            if name not in known:
                return _error(request_id, -32602, f"unknown tool: {name}")
            try:
                value = tool_dispatch(workspace, name, arguments, research_runner=research_runner)
            except Exception as exc:
                return _response(
                    request_id,
                    {
                        "content": [{"type": "text", "text": str(exc)}],
                        "isError": True,
                    },
                )
            return _response(
                request_id,
                {
                    "content": [{"type": "text", "text": json.dumps(value, ensure_ascii=False)}],
                    "structuredContent": value,
                    "isError": False,
                },
            )
        return _error(request_id, -32601, f"method not found: {method}")
    except Exception as exc:
        return _error(request_id, -32603, str(exc))


def serve(
    workspace: Workspace,
    *,
    stdin: TextIO = sys.stdin,
    stdout: TextIO = sys.stdout,
    research_runner=run_research,
) -> int:
    for raw_line in stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            response = _error(None, -32700, "parse error")
        else:
            if not isinstance(message, dict):
                response = _error(None, -32600, "request must be an object")
            else:
                response = handle_message(workspace, message, research_runner=research_runner)
        if response is not None:
            stdout.write(json.dumps(response, ensure_ascii=False, separators=(",", ":")) + "\n")
            stdout.flush()
    return 0

