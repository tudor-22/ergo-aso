from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import __version__
from .apple import AppleAPIError, AppleClient, normalize_country
from .apple_ads import (
    APP_STORE_GENRES,
    AppleAdsClient,
    AppleAdsError,
    DEFAULT_CONFIG_PATH as DEFAULT_ADS_CONFIG_PATH,
    default_insight_range,
    generate_keypair,
    load_apple_ads_config,
    save_apple_ads_config,
)
from .asc_api import (
    AscClient,
    AscError,
    load_asc_config,
    mutation_summary,
    validate_api_path,
)
from .asc_metadata import fetch_remote_metadata, write_remote_metadata
from .asc_push import (
    apply_remote_metadata_plan,
    plan_remote_metadata_push,
    verify_remote_metadata_push,
    write_push_result,
)
from .audit import audit_metadata
from .dashboard import build_dashboard_data, write_dashboard
from .demo import create_demo
from .headings import (
    ScreenshotHeadingsTranslator,
    prepare_headings,
    translate_headings,
    write_headings,
)
from .metrics import load_metrics
from .mcp_server import serve as serve_mcp
from .planner import COUNTRY_LOCALES, build_plan, read_current_listing, write_plan
from .preflight import render_preflight_markdown, run_preflight
from .pricing import build_price_plan, load_factor_table, load_price_points, write_price_plan
from .research import ResearchOptions, run_research
from .rendering import RenderError, run_screenshot_render
from .store import Store
from .translation import (
    ChatCompletionsTranslator,
    TranslationError,
    load_provider_config,
    read_metadata_fields,
    translate_locale_batch,
    validate_translation,
    write_translated_locales,
)
from .tracking import TrackingOptions, track_snapshot
from .swift_scan import scan_swift_tree
from .audit import SUPPORTED_LOCALES
from .workspace import create_workspace, effective_db_path, load_workspace
from .xcstrings import (
    XCODE_LOCALES,
    XcstringsTranslator,
    audit_catalog,
    prepare_catalog,
    translate_catalog,
    write_catalog,
)


def _add_workspace_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--dir", default=".", help="project directory (default: current directory)")
    parser.add_argument("--db", help="override the SQLite state path")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ergo-aso",
        description="Local-first ASO research, metadata planning, and verification.",
    )
    parser.add_argument("--version", action="version", version=f"ergo-aso {__version__}")
    _add_workspace_args(parser)
    parser.add_argument("--config", help=f"Ergo config path (default: {DEFAULT_ADS_CONFIG_PATH})")
    sub = parser.add_subparsers(dest="command", required=True)

    init = sub.add_parser("init", help="create a local project and research defaults")
    init.add_argument("--app-id", help="App Store numeric app ID")
    init.add_argument("--brand", help="brand name kept verbatim in metadata")
    init.add_argument("--concept", help="plain-language description of what the app is for")
    init.add_argument("--country", help="two-letter App Store storefront (default: us or current project value)")
    init.add_argument("--seed", action="append", default=[], help="keyword seed; repeatable")
    init.add_argument("--json", action="store_true")

    research = sub.add_parser("research", help="collect public App Store evidence and rank opportunities")
    research.add_argument("--seed", action="append", help="keyword seed; repeatable")
    research.add_argument("--candidate", action="append", help="explicit candidate phrase; repeatable")
    research.add_argument("--competitor-id", action="append", help="App Store ID of a close competitor; repeatable")
    research.add_argument("--country", help="override project storefront")
    research.add_argument(
        "--countries",
        action="append",
        help="comma-separated Storefronts for a batch run (for example us,gb,de); repeatable",
    )
    research.add_argument("--concept", help="override project concept")
    research.add_argument("--app-id", help="override project app ID")
    research.add_argument("--max-candidates", type=int, default=25, help="candidate budget (default: 25)")
    research.add_argument("--result-limit", type=int, default=25, help="App Store results inspected per candidate")
    research.add_argument("--delay", type=float, default=0.15, help="pause between public requests (default: 0.15s)")
    research.add_argument("--json", action="store_true")

    track = sub.add_parser("track", help="recheck exact keywords in a snapshot and record rank history")
    track.add_argument("--run", type=int, help="source snapshot ID (default: latest for country)")
    track.add_argument("--country", help="select latest snapshot for this storefront")
    track.add_argument("--app-id", help="override project/snapshot app ID")
    track.add_argument("--max-keywords", type=int, default=200)
    track.add_argument("--result-limit", type=int, default=25)
    track.add_argument("--delay", type=float, default=0.15)
    track.add_argument("--json", action="store_true")

    report = sub.add_parser("report", help="show the latest or selected research snapshot")
    report.add_argument("--run", type=int, help="research run ID (default: latest)")
    report.add_argument("--country", help="use the latest run for this storefront")
    report.add_argument("--format", choices=("table", "json", "csv"), default="table")
    report.add_argument("--limit", type=int, default=50)

    metrics = sub.add_parser("metrics", help="bring measured keyword data into Ergo")
    metrics_sub = metrics.add_subparsers(dest="metrics_command", required=True)
    metrics_import = metrics_sub.add_parser("import", help="import CSV, TSV, or JSON metrics")
    metrics_import.add_argument("path", help="metrics file")
    metrics_import.add_argument("--source", help="data source label (default: filename)")
    metrics_import.add_argument("--country", help="only import rows for this storefront")
    metrics_import.add_argument("--run", type=int, help="research run ID (default: latest)")
    metrics_import.add_argument("--json", action="store_true")

    plan = sub.add_parser("plan", help="allocate scored keywords across name, subtitle, and keyword field")
    plan.add_argument("--brand", help="override project brand")
    plan.add_argument("--run", type=int, help="research run ID (default: latest)")
    plan.add_argument("--locale", help="fastlane metadata locale (default inferred from storefront)")
    plan.add_argument("--min-fit", type=float, default=55.0, help="exclude candidates below this fit score (default: 55)")
    plan.add_argument(
        "--current",
        action="store_true",
        help="compare the proposal with existing fastlane name/subtitle/keyword files",
    )
    plan.add_argument("--write", action="store_true", help="write fastlane metadata files and a plan manifest")
    plan.add_argument("--force", action="store_true", help="allow --write to replace different existing files")
    plan.add_argument("--json", action="store_true")

    history = sub.add_parser("history", help="show own-rank history for a keyword across research runs")
    history.add_argument("keyword")
    history.add_argument("--country")
    history.add_argument("--json", action="store_true")

    diff = sub.add_parser("diff", help="compare rank and opportunity changes between two snapshots")
    diff.add_argument("--from", dest="before", type=int, help="older run ID (default: second latest)")
    diff.add_argument("--to", dest="after", type=int, help="newer run ID (default: latest or --through)")
    diff.add_argument("--through", help="compare consecutive runs for a storefront")
    diff.add_argument("--json", action="store_true")

    dashboard = sub.add_parser("dashboard", help="write a self-contained HTML evidence report")
    dashboard.add_argument("--run", type=int, help="research run ID (default: latest)")
    dashboard.add_argument("--country", help="latest snapshot for this storefront")
    dashboard.add_argument("--brand", help="override project brand for the metadata plan")
    dashboard.add_argument("--output", help="HTML output path (default: <project>/ergo-aso-report.html)")
    dashboard.add_argument("--limit", type=int, default=200, help="maximum keywords included (default: 200)")
    dashboard.add_argument("--force", action="store_true", help="overwrite an existing non-Ergo HTML file")
    dashboard.add_argument("--json", action="store_true")

    audit = sub.add_parser("audit", help="run deterministic listing checks")
    audit_sub = audit.add_subparsers(dest="audit_command", required=True)
    metadata_audit = audit_sub.add_parser("metadata", help="audit fastlane metadata directories")
    metadata_audit.add_argument("--source-locale", default="en-US")
    metadata_audit.add_argument("--json", action="store_true")
    metadata_audit.add_argument("--strict", action="store_true", help="treat warnings as a failing exit status")
    catalog_audit = audit_sub.add_parser("xcstrings", help="audit existing String Catalog translations")
    catalog_audit.add_argument("path", nargs="?", default=".", help=".xcstrings file or project directory")
    catalog_audit.add_argument("--json", action="store_true")
    catalog_audit.add_argument("--strict", action="store_true", help="treat warnings as a failing exit status")

    mcp = sub.add_parser("mcp", help="expose this project to AI clients over local MCP stdio")
    mcp_sub = mcp.add_subparsers(dest="mcp_command", required=True)
    mcp_sub.add_parser("serve", help="start the local stdio MCP server")

    ads = sub.add_parser("ads", help="use first-party Apple Ads Platform API data")
    ads_sub = ads.add_subparsers(dest="ads_command", required=True)
    ads_keygen = ads_sub.add_parser("keygen", help="generate a local P-256 key pair for Apple Ads API access")
    ads_keygen.add_argument("--dest", default="~/.ergo-aso", help="directory for the generated key files")
    ads_keygen.add_argument("--force", action="store_true", help="replace existing generated key files")
    ads_keygen.add_argument("--json", action="store_true")
    ads_configure = ads_sub.add_parser("configure", help="save Apple Ads API identifiers in the local Ergo config")
    ads_configure.add_argument("--client-id", help="clientId shown by Apple Ads after uploading the public key")
    ads_configure.add_argument("--team-id", help="teamId shown by Apple Ads")
    ads_configure.add_argument("--key-id", help="keyId shown by Apple Ads")
    ads_configure.add_argument("--private-key", help="path to the matching Apple Ads private key")
    ads_configure.add_argument("--ad-account-id", help="numeric ad account ID to use in X-AP-Context")
    ads_configure.add_argument("--json", action="store_true")
    ads_accounts = ads_sub.add_parser("accounts", help="verify OAuth and list accessible Apple Ads accounts")
    ads_accounts.add_argument("--json", action="store_true")
    ads_status = ads_sub.add_parser("status", help="verify Apple Ads OAuth and show the authenticated API user")
    ads_status.add_argument("--json", action="store_true")
    ads_suggest = ads_sub.add_parser(
        "suggest",
        help="fetch Apple Ads keyword suggestions and import their popularity into a snapshot",
    )
    ads_suggest.add_argument("--app-id", help="App Store Adam ID (default: project app ID)")
    ads_suggest.add_argument("--term", action="append", help="seed term; repeatable (default: project seeds)")
    ads_suggest.add_argument("--country", help="Storefront (default: project country)")
    ads_suggest.add_argument("--run", type=int, help="target snapshot (default: latest for storefront)")
    ads_suggest.add_argument("--page-size", type=int, default=100)
    ads_suggest.add_argument("--limit", type=int, default=200, help="maximum suggestions imported")
    ads_suggest.add_argument("--json", action="store_true")
    ads_lookup = ads_sub.add_parser(
        "lookup",
        help="look up relative popularity for exact phrases and import it into a snapshot",
    )
    ads_lookup.add_argument("--phrase", action="append", required=True, help="exact phrase; repeatable")
    ads_lookup.add_argument("--run", type=int, help="target snapshot (default: latest for project country)")
    ads_lookup.add_argument("--json", action="store_true")
    ads_insights = ads_sub.add_parser(
        "insights",
        help="import Apple's top search-term popularity for a Storefront and App Store genre",
    )
    ads_insights.add_argument("--country", help="Storefront (default: project country)")
    ads_insights.add_argument("--genre", required=True, choices=sorted(APP_STORE_GENRES))
    ads_insights.add_argument("--period", choices=("month", "week"), default="month")
    ads_insights.add_argument("--start", help="UTC start date YYYY-MM-DD (default: latest complete period)")
    ads_insights.add_argument("--end", help="UTC end date YYYY-MM-DD (default: latest complete period)")
    ads_insights.add_argument("--run", type=int, help="target snapshot (default: latest for Storefront)")
    ads_insights.add_argument("--page-size", type=int, default=5000)
    ads_insights.add_argument("--limit", type=int, default=500, help="maximum terms imported")
    ads_insights.add_argument("--json", action="store_true")

    translate = sub.add_parser(
        "translate",
        help="batch-translate fastlane metadata through an OpenAI-compatible API",
    )
    translate.add_argument("--source-locale", default="en-US")
    translate.add_argument(
        "--locale",
        action="append",
        help="target locale, or comma-separated locales; repeatable",
    )
    translate.add_argument("--all", action="store_true", help="translate all other supported App Store locales")
    translate.add_argument("--provider", choices=("deepseek", "openai"))
    translate.add_argument("--base-url", help="OpenAI-compatible API base URL")
    translate.add_argument("--model", help="provider model")
    translate.add_argument("--key-file", help="file containing the provider API key")
    translate.add_argument("--glossary", help="JSON file of sense/domain context or locale-specific mappings")
    translate.add_argument("--brand", help="brand styling/context (default: project brand)")
    translate.add_argument("--concurrency", type=int, default=4)
    translate.add_argument("--timeout", type=float)
    translate.add_argument("--write", action="store_true", help="write validated translations to fastlane metadata")
    translate.add_argument("--force", action="store_true", help="replace different existing target translations")
    translate.add_argument(
        "--partial",
        action="store_true",
        help="with --write, write validated locales even when other locales fail",
    )
    translate.add_argument("--json", action="store_true")

    localize = sub.add_parser("localize", help="localize Xcode project resources")
    localize_sub = localize.add_subparsers(dest="localize_command", required=True)
    xcstrings = localize_sub.add_parser(
        "xcstrings",
        help="translate missing values in one or more Xcode String Catalogs safely",
    )
    xcstrings.add_argument("path", nargs="?", default=".", help=".xcstrings file or project directory")
    xcstrings.add_argument("--locale", action="append", help="Xcode/ASC locale, or comma-separated list")
    xcstrings.add_argument("--all", action="store_true", help="target every supported Xcode locale")
    xcstrings.add_argument("--provider", choices=("deepseek", "openai"))
    xcstrings.add_argument("--base-url")
    xcstrings.add_argument("--model")
    xcstrings.add_argument("--key-file")
    xcstrings.add_argument("--glossary")
    xcstrings.add_argument("--brand")
    xcstrings.add_argument("--concurrency", type=int, default=4)
    xcstrings.add_argument("--batch-size", type=int, default=60)
    xcstrings.add_argument("--timeout", type=float)
    xcstrings.add_argument(
        "--repair-identical",
        action="store_true",
        help="also translate existing values that are identical to the source",
    )
    xcstrings.add_argument("--write", action="store_true", help="merge validated translations and write the catalog")
    xcstrings.add_argument("--partial", action="store_true", help="write successful locales when others fail")
    xcstrings.add_argument("--json", action="store_true")

    headings = localize_sub.add_parser(
        "headings",
        help="translate missing screenshot headings in headings.json",
    )
    headings.add_argument("path", nargs="?", default="headings.json", help="headings JSON path")
    headings.add_argument("--source-locale", default="en-US")
    headings.add_argument("--locale", action="append", help="target locale, or comma-separated list")
    headings.add_argument("--all", action="store_true", help="target all other supported App Store locales")
    headings.add_argument("--provider", choices=("deepseek", "openai"))
    headings.add_argument("--base-url")
    headings.add_argument("--model")
    headings.add_argument("--key-file")
    headings.add_argument("--glossary")
    headings.add_argument("--brand")
    headings.add_argument("--concurrency", type=int, default=4)
    headings.add_argument("--timeout", type=float)
    headings.add_argument(
        "--replace-existing",
        action="store_true",
        help="replace existing heading arrays after validating the full replacement",
    )
    headings.add_argument("--write", action="store_true", help="write validated headings.json atomically")
    headings.add_argument("--partial", action="store_true", help="write successful locales when others fail")
    headings.add_argument("--json", action="store_true")

    swift_scan = localize_sub.add_parser(
        "scan-swift",
        help="read-only scan for hardcoded, user-visible SwiftUI/UIKit string literals",
    )
    swift_scan.add_argument("path", nargs="?", default=".", help=".swift file or project directory")
    swift_scan.add_argument("--output", help="write scan JSON to this path")
    swift_scan.add_argument("--json", action="store_true")

    preflight = sub.add_parser(
        "preflight",
        help="run a read-only release-readiness audit across the whole workspace",
    )
    preflight.add_argument("--country", help="Storefront to inspect (default: project country)")
    preflight.add_argument("--locale", action="append", help="target metadata locale, or comma-separated list")
    preflight.add_argument("--source-locale", default="en-US")
    preflight.add_argument("--output", help="write Markdown or JSON preflight report to this path")
    preflight.add_argument("--strict", action="store_true", help="return a failing status on warnings")
    preflight.add_argument("--json", action="store_true")

    pricing = sub.add_parser("pricing", help="build reviewable worldwide price plans")
    pricing_sub = pricing.add_subparsers(dest="pricing_command", required=True)
    pricing_plan = pricing_sub.add_parser(
        "plan",
        help="select nearest discrete App Store price points for a pricing model",
    )
    pricing_plan.add_argument("--price-points", required=True, help="CSV/TSV/JSON exported discrete price points")
    pricing_plan.add_argument(
        "--model",
        choices=("uniform", "gni", "bigmac", "netflix"),
        default="uniform",
    )
    pricing_plan.add_argument("--gni", help="CSV/TSV/JSON territory,gni_per_capita_usd")
    pricing_plan.add_argument("--ratios", help="CSV/TSV/JSON territory,ratio for Big Mac or Netflix model")
    pricing_plan.add_argument("--gni-high-threshold", type=float, default=20_000)
    pricing_plan.add_argument("--gni-low-threshold", type=float, default=6_000)
    pricing_plan.add_argument("--high-factor", type=float, default=1.0)
    pricing_plan.add_argument("--mid-factor", type=float, default=0.6)
    pricing_plan.add_argument("--low-factor", type=float, default=0.3)
    pricing_plan.add_argument("--max-deviation-pct", type=float, default=35.0)
    pricing_plan.add_argument("--write", action="store_true", help="save JSON and CSV plan under .ergo-aso/pricing")
    pricing_plan.add_argument("--json", action="store_true")

    render = sub.add_parser("render", help="validate and render localized screenshots")
    render_sub = render.add_subparsers(dest="render_command", required=True)
    screenshots = render_sub.add_parser(
        "screenshots",
        help="validate project inputs and invoke the bundled Playwright renderer",
    )
    screenshots.add_argument("path", nargs="?", default=".", help="project directory containing headings/app/backgrounds")
    screenshots.add_argument("--device", help="render only this configured device class")
    screenshots.add_argument("--locale", help="render only this locale")
    screenshots.add_argument("--timeout", type=float, default=300.0)
    screenshots.add_argument(
        "--fail-on-shrink",
        action="store_true",
        help="return a failing status when any heading had to shrink",
    )
    screenshots.add_argument("--json", action="store_true")

    demo = sub.add_parser(
        "demo",
        help="generate a complete offline synthetic workspace to explore Ergo ASO",
    )
    demo.add_argument("destination", nargs="?", default="ergo-aso-demo")
    demo.add_argument("--force", action="store_true", help="overwrite known files in a non-empty directory")
    demo.add_argument("--json", action="store_true")

    asc = sub.add_parser("asc", help="call the App Store Connect API safely")
    asc_sub = asc.add_subparsers(dest="asc_command", required=True)
    asc_status = asc_sub.add_parser("status", help="verify App Store Connect credentials with a read-only request")
    asc_status.add_argument("--json", action="store_true")
    asc_get = asc_sub.add_parser("get", help="perform a read-only App Store Connect GET request")
    asc_get.add_argument("path")
    asc_get.add_argument("--all", action="store_true", help="follow pagination links and merge data arrays")
    asc_get.add_argument("--output", help="write JSON response to this path")
    asc_request = asc_sub.add_parser("request", help="dry-run or explicitly apply an API mutation with read-back")
    asc_request.add_argument("method", choices=("GET", "POST", "PATCH", "PUT", "DELETE"))
    asc_request.add_argument("path")
    asc_request.add_argument("--body-file", help="JSON request body")
    asc_request.add_argument("--apply", action="store_true", help="actually send a mutation")
    asc_request.add_argument("--verify-path", help="GET this path after applying and include read-back data")
    asc_request.add_argument("--output", help="write result JSON to this path")
    asc_request.add_argument("--json", action="store_true")
    asc_pull = asc_sub.add_parser(
        "pull-metadata",
        help="pull the current live/pre-release listing into a remote snapshot and optionally fastlane files",
    )
    asc_pull.add_argument("--app-id", help="App Store Connect app ID (default: project app ID)")
    asc_pull.add_argument("--platform", default="IOS")
    asc_pull.add_argument("--version-id", help="specific appStoreVersion ID")
    asc_pull.add_argument("--version", help="version string such as 2.1.0")
    asc_pull.add_argument("--app-info-id", help="specific appInfo ID")
    asc_pull.add_argument("--write", action="store_true", help="write pulled fields to fastlane/metadata")
    asc_pull.add_argument("--force", action="store_true", help="replace different local metadata files")
    asc_pull.add_argument("--json", action="store_true")
    asc_push = asc_sub.add_parser(
        "push-metadata",
        help="dry-run or explicitly apply local fastlane changes to existing remote localizations, then read back",
    )
    asc_push.add_argument("--app-id", help="App Store Connect app ID (default: project app ID)")
    asc_push.add_argument("--platform", default="IOS")
    asc_push.add_argument("--version-id")
    asc_push.add_argument("--version", help="version string such as 2.1.0")
    asc_push.add_argument("--app-info-id")
    asc_push.add_argument("--apply", action="store_true", help="send PATCH requests; otherwise dry-run")
    asc_push.add_argument("--json", action="store_true")

    sub.add_parser("doctor", help="check local App Store Connect and renderer prerequisites")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "init":
            return _cmd_init(args)
        if args.command == "research":
            return _cmd_research(args)
        if args.command == "track":
            return _cmd_track(args)
        if args.command == "report":
            return _cmd_report(args)
        if args.command == "metrics":
            return _cmd_metrics_import(args)
        if args.command == "plan":
            return _cmd_plan(args)
        if args.command == "history":
            return _cmd_history(args)
        if args.command == "diff":
            return _cmd_diff(args)
        if args.command == "dashboard":
            return _cmd_dashboard(args)
        if args.command == "audit":
            return _cmd_audit(args)
        if args.command == "mcp":
            return serve_mcp(_workspace(args))
        if args.command == "ads":
            return _cmd_ads(args)
        if args.command == "translate":
            return _cmd_translate(args)
        if args.command == "localize":
            return _cmd_localize(args)
        if args.command == "preflight":
            return _cmd_preflight(args)
        if args.command == "pricing":
            return _cmd_pricing(args)
        if args.command == "render":
            return _cmd_render(args)
        if args.command == "demo":
            return _cmd_demo(args)
        if args.command == "asc":
            return _cmd_asc(args)
        if args.command == "doctor":
            return _cmd_doctor()
    except (ValueError, AppleAPIError, AppleAdsError, AscError, TranslationError, RenderError, FileExistsError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 0


def _workspace(args: argparse.Namespace):
    return load_workspace(args.dir, args.db)


def _store(args: argparse.Namespace) -> Store:
    return Store(effective_db_path(_workspace(args)))


def _cmd_init(args: argparse.Namespace) -> int:
    existing = _workspace(args).project
    seeds = args.seed if args.seed else list(existing.get("seeds") or [])
    concept = args.concept if args.concept is not None else existing.get("concept")
    if not seeds and concept:
        seeds = [concept]
    workspace = create_workspace(
        args.dir,
        app_id=args.app_id if args.app_id is not None else existing.get("app_id"),
        brand=args.brand if args.brand is not None else existing.get("brand"),
        concept=concept,
        country=normalize_country(args.country or existing.get("country") or "us"),
        seeds=seeds,
    )
    with Store(effective_db_path(workspace)):
        pass
    output = {
        "project": str(workspace.project_path),
        "database": str(workspace.db_path),
        "settings": workspace.project,
    }
    if args.json:
        print(json.dumps(output, indent=2, ensure_ascii=False))
    else:
        print(f"Initialized Ergo ASO in {workspace.data_dir}")
        if workspace.project.get("seeds"):
            print("Next: ergo-aso research")
        else:
            print('Next: ergo-aso research --seed "your core use case"')
    return 0


def _cmd_research(args: argparse.Namespace) -> int:
    workspace = _workspace(args)
    project = workspace.project
    seeds = args.seed if args.seed is not None else list(project.get("seeds") or [])
    candidates = args.candidate or []
    if not seeds and not candidates:
        raise ValueError('research needs --seed or a project configured with --seed (for example --seed "habit tracker")')
    if args.country and args.countries:
        raise ValueError("use either --country or --countries, not both")
    batch = [
        normalize_country(value)
        for raw in (args.countries or [])
        for value in str(raw).split(",")
        if value.strip()
    ]
    countries = list(dict.fromkeys(batch)) if batch else [normalize_country(args.country or project.get("country") or "us")]
    base = {
        "seeds": seeds,
        "candidates": candidates,
        "concept": args.concept if args.concept is not None else project.get("concept"),
        "app_id": args.app_id if args.app_id is not None else project.get("app_id"),
        "competitor_ids": args.competitor_id or [],
        "max_candidates": max(1, args.max_candidates),
        "result_limit": max(1, min(200, args.result_limit)),
        "request_delay": max(0.0, args.delay),
    }
    results: list[dict[str, Any]] = []
    with Store(effective_db_path(workspace)) as store:
        for country in countries:
            options = ResearchOptions(country=country, **base)
            try:
                result = run_research(options, store)
            except AppleAPIError as exc:
                raise AppleAPIError(f"{country}: {exc}") from exc
            results.append({"country": country, **result})
    if args.json:
        output: Any = results[0] if len(results) == 1 else results
        print(json.dumps(output, indent=2, ensure_ascii=False))
    else:
        for index, result in enumerate(results):
            if len(results) > 1:
                if index:
                    print()
                print(f"{result['country'].upper()} Storefront")
                _print_keyword_table(result["keywords"][:10])
            else:
                _print_keyword_table(result["keywords"])
            measured = sum(item["confidence"] == "measured" for item in result["keywords"])
            print(
                f"\nRun #{result['run_id']} · {len(result['keywords'])} candidates · "
                f"{measured} measured · {result['country'].upper()}"
            )
        if len(results) > 1:
            print("\nBatch complete. Use report --country <code>, dashboard --country <code>, or diff --through <code>.")
    return 0


def _cmd_track(args: argparse.Namespace) -> int:
    with _store(args) as store:
        if args.run:
            run = store.get_run(args.run)
        else:
            country = normalize_country(args.country) if args.country else None
            run = store.latest_run(country)
        if run is None:
            raise ValueError("no research snapshot exists to track — run research first")
        result = track_snapshot(
            TrackingOptions(
                run_id=int(run["id"]),
                max_keywords=max(1, min(2000, args.max_keywords)),
                result_limit=max(1, min(200, args.result_limit)),
                request_delay=max(0.0, args.delay),
                app_id=args.app_id,
            ),
            store,
        )
    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        print(
            f"Tracked {result['tracked']} keyword(s) in {result['country'].upper()} · "
            f"run #{result['source_run_id']} → #{result['run_id']} · "
            f"{result['rank_up']} up, {result['rank_down']} down · "
            f"{result['metrics_copied']} measured row(s) carried forward"
        )
        if result["changes"]:
            print(f"{'Status':<10} {'Rank':>11} {'Opp Δ':>8}  Keyword")
            for item in result["changes"]:
                rank = (
                    f"{item['rank_before']}→{item['rank_after']}"
                    if item["rank_before"] is not None and item["rank_after"] is not None
                    else f"{item['rank_before'] or '—'}→{item['rank_after'] or '—'}"
                )
                delta = "—" if item["opportunity_delta"] is None else f"{item['opportunity_delta']:+.1f}"
                print(f"{item['status']:<10} {rank:>11} {delta:>8}  {item['keyword']}")
    return 0


def _cmd_report(args: argparse.Namespace) -> int:
    with _store(args) as store:
        run = (
            store.get_run(args.run)
            if args.run
            else store.latest_run(normalize_country(args.country) if args.country else None)
        )
        if run is None:
            raise ValueError("no research runs yet — run `ergo-aso research` first")
        rows = store.scored_keywords(run["id"])[: max(0, args.limit)]
    if args.format == "json":
        print(
            json.dumps(
                {
                    "run_id": run["id"],
                    "created_at": run["created_at"],
                    "country": run["country"],
                    "concept": run["concept"],
                    "app_id": run["app_id"],
                    "keywords": rows,
                },
                indent=2,
                ensure_ascii=False,
            )
        )
    elif args.format == "csv":
        _print_keyword_csv(rows)
    else:
        _print_keyword_table(rows)
    return 0


def _cmd_metrics_import(args: argparse.Namespace) -> int:
    with _store(args) as store:
        run = store.get_run(args.run) if args.run else store.latest_run()
        if run is None:
            raise ValueError("no research runs yet — run research first or pass an existing --run")
        country = args.country or run["country"]
        rows = load_metrics(args.path, country=country)
        source = args.source or Path(args.path).stem
        added = store.add_metrics(run["id"], rows, source=source)
        top = store.scored_keywords(run["id"])[:10]
    output = {"run_id": run["id"], "country": country, "source": source, "imported": added}
    if args.json:
        print(json.dumps({**output, "top_keywords": top}, indent=2, ensure_ascii=False))
    else:
        print(f"Imported {added} measured keyword rows from {source} into run #{run['id']}.")
        _print_keyword_table(top)
    return 0


def _cmd_plan(args: argparse.Namespace) -> int:
    workspace = _workspace(args)
    brand = args.brand if args.brand is not None else workspace.project.get("brand")
    if not brand:
        raise ValueError("planning needs --brand or a project initialized with --brand")
    with Store(effective_db_path(workspace)) as store:
        run = store.get_run(args.run) if args.run else store.latest_run()
        if run is None:
            raise ValueError("no research runs yet — run research before planning")
        locale = args.locale or COUNTRY_LOCALES.get(run["country"], run["country"])
        current_fields = read_current_listing(workspace.root, locale) if args.current else None
        plan = build_plan(
            store.scored_keywords(run["id"]),
            brand=brand,
            country=run["country"],
            locale=locale,
            min_fit=max(0.0, min(100.0, args.min_fit)),
            current_fields=current_fields,
        )
        written: list[str] = []
        if args.write:
            written = [str(path) for path in write_plan(plan, workspace.root, force=args.force)]
            store.save_plan(
                run_id=run["id"],
                brand=plan["brand"],
                country=plan["country"],
                name=plan["name"],
                subtitle=plan["subtitle"],
                keywords=plan["keywords"],
                plan=plan,
            )
    if args.json:
        print(json.dumps({**plan, "written": written}, indent=2, ensure_ascii=False))
    else:
        print(f"Name ({plan['characters']['name']}/30): {plan['name']}")
        print(f"Subtitle ({plan['characters']['subtitle']}/30): {plan['subtitle']}")
        print(f"Keywords ({plan['characters']['keywords']}/100): {plan['keywords']}")
        print(f"Evidence confidence: {plan['evidence']['confidence']}")
        print(f"Warning: {plan['evidence']['warning']}")
        if args.current and "current_listing" not in plan:
            print(f"No existing {locale} name/subtitle/keyword files were found to compare.")
        if "current_listing" in plan:
            comparison = plan["current_listing"]
            print(
                f"Listing coverage: {comparison['current']['coverage_score']:.1f} → "
                f"{comparison['proposed']['coverage_score']:.1f} "
                f"({comparison['coverage_delta']:+.1f}) · changed fields: "
                f"{', '.join(comparison['changed_fields']) or 'none'}"
            )
        if written:
            print("Wrote:")
            for path in written:
                print(f"  {path}")
    return 0


def _cmd_history(args: argparse.Namespace) -> int:
    with _store(args) as store:
        rows = [
            dict(row)
            for row in store.keyword_history(
                args.keyword, normalize_country(args.country) if args.country else None
            )
        ]
    if args.json:
        print(json.dumps(rows, indent=2, ensure_ascii=False))
    else:
        if not rows:
            print("No observations for that keyword.")
            return 0
        print(f"{'Captured':<22} {'Country':<8} {'Own rank':>9} {'Hints':>6} {'Results':>8}")
        for row in rows:
            print(
                f"{row['created_at']:<22} {row['country']:<8} {str(row['own_rank'] or '—'):>9} "
                f"{str(row['hint_rank'] if row['hint_rank'] is not None else '—'):>6} {row['search_count']:>8}"
            )
    return 0


def _cmd_diff(args: argparse.Namespace) -> int:
    with _store(args) as store:
        if args.before is not None or args.after is not None:
            if args.before is None or args.after is None:
                raise ValueError("pass both --from and --to when selecting runs explicitly")
            before_id, after_id = args.before, args.after
        else:
            country = normalize_country(args.through) if args.through else None
            runs = [run for run in store.list_runs(100) if not country or run["country"] == country]
            if len(runs) < 2:
                raise ValueError("diff needs two snapshots for the selected storefront")
            after_id, before_id = runs[0]["id"], runs[1]["id"]
        changes = store.compare_runs(before_id, after_id)
    if args.json:
        print(json.dumps({"from": before_id, "to": after_id, "changes": changes}, indent=2, ensure_ascii=False))
    else:
        print(f"Snapshot #{before_id} → #{after_id}: {len(changes)} change(s)")
        if changes:
            print(f"{'Status':<10} {'Rank':>11} {'Opp Δ':>8} {'Confidence':<15} Keyword")
            for item in changes:
                rank = (
                    f"{item['rank_before']}→{item['rank_after']}"
                    if item["rank_before"] is not None and item["rank_after"] is not None
                    else f"{item['rank_before'] or '—'}→{item['rank_after'] or '—'}"
                )
                delta = "—" if item["opportunity_delta"] is None else f"{item['opportunity_delta']:+.1f}"
                print(
                    f"{item['status']:<10} {rank:>11} {delta:>8} "
                    f"{item['confidence']:<15} {item['keyword']}"
                )
    return 0


def _cmd_dashboard(args: argparse.Namespace) -> int:
    workspace = _workspace(args)
    brand = args.brand if args.brand is not None else workspace.project.get("brand")
    with Store(effective_db_path(workspace)) as store:
        if args.run:
            run = store.get_run(args.run)
        else:
            country = normalize_country(args.country) if args.country else None
            run = store.latest_run(country)
        if run is None:
            raise ValueError("no research snapshots exist — run research before building a dashboard")
        locale = COUNTRY_LOCALES.get(run["country"], run["country"])
        current_fields = read_current_listing(workspace.root, locale)
        data = build_dashboard_data(
            store,
            run["id"],
            brand=brand,
            limit=max(1, args.limit),
            current_fields=current_fields,
        )
    output = Path(args.output).expanduser() if args.output else workspace.root / "ergo-aso-report.html"
    if not output.is_absolute():
        output = workspace.root / output
    target = write_dashboard(data, output, force=args.force)
    if args.json:
        print(
            json.dumps(
                {
                    "path": str(target),
                    "run_id": run["id"],
                    "country": run["country"],
                    "counts": data["counts"],
                    "has_plan": bool(data["plan"]),
                    "changes": len(data["diff"]),
                },
                indent=2,
            )
        )
    else:
        print(f"Dashboard written: {target}")
        print("Open it in any browser; the report is self-contained and makes no network requests.")
    return 0


def _cmd_audit(args: argparse.Namespace) -> int:
    workspace = _workspace(args)
    if args.audit_command == "xcstrings":
        source = Path(args.path).expanduser()
        if not source.is_absolute():
            source = workspace.root / source
        source = source.resolve()
        if source.is_dir():
            paths = sorted(source.rglob("*.xcstrings"))
        elif source.is_file() and source.suffix == ".xcstrings":
            paths = [source]
        else:
            raise ValueError(f"{source} is not a .xcstrings file or project directory")
        if not paths:
            raise ValueError(f"no .xcstrings files found under {source}")
        catalogs = [audit_catalog(path) for path in paths]
        overall = {"ok": all(item["summary"]["ok"] for item in catalogs), "catalogs": catalogs}
        if args.json:
            print(json.dumps(overall, indent=2, ensure_ascii=False))
        else:
            for report in catalogs:
                summary = report["summary"]
                print(
                    f"{report['path']}: {summary['strings']} strings · "
                    f"{summary['translations_checked']} translations · "
                    f"{summary['errors']} error(s), {summary['warnings']} warning(s), "
                    f"{summary['skipped']} skipped"
                )
                for finding in report["findings"]:
                    print(
                        f"  {finding['severity'].upper():<7} {finding['locale']:<8} "
                        f"[{finding['key']}] {finding['message']}"
                    )
        failed = any(not item["summary"]["ok"] for item in catalogs) or (
            args.strict and any(item["summary"]["warnings"] for item in catalogs)
        )
        return 1 if failed else 0
    report = audit_metadata(workspace.root, source_locale=args.source_locale)
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        summary = report["summary"]
        print(
            f"Metadata audit: {summary['locales']} locale(s), "
            f"{summary['errors']} error(s), {summary['warnings']} warning(s)"
        )
        for finding in report["findings"]:
            location = "/".join(value for value in (finding["locale"], finding["field"]) if value)
            print(f"  {finding['severity'].upper():<7} {finding['code']:<26} {location or 'root'}: {finding['message']}")
        print(report["limitations"])
    if report["summary"]["errors"] or (args.strict and report["summary"]["warnings"]):
        return 1
    return 0


def _ads_config_path(args: argparse.Namespace) -> Path:
    return Path(args.config).expanduser() if getattr(args, "config", None) else DEFAULT_ADS_CONFIG_PATH


def _ads_client(args: argparse.Namespace) -> AppleAdsClient:
    return AppleAdsClient(load_apple_ads_config(path=_ads_config_path(args)))


def _cmd_ads(args: argparse.Namespace) -> int:
    if args.ads_command == "keygen":
        private_key, public_key, public_pem = generate_keypair(args.dest, force=args.force)
        output = {
            "private_key_path": str(private_key),
            "public_key_path": str(public_key),
            "public_key": public_pem,
        }
        if args.json:
            print(json.dumps(output, indent=2))
        else:
            print(f"Private key (keep secret): {private_key}")
            print(f"Public key: {public_key}")
            print("Upload this public key in Apple Ads → Account Settings → API, then run:")
            print("  ergo-aso ads configure --client-id ... --team-id ... --key-id ...")
            print(public_pem, end="")
        return 0

    if args.ads_command == "configure":
        values: dict[str, Any] = {
            "client_id": args.client_id,
            "team_id": args.team_id,
            "key_id": args.key_id,
            "private_key_path": args.private_key,
            "ad_account_id": args.ad_account_id,
        }
        if not any(value is not None for value in values.values()):
            raise ValueError(
                "ads configure needs at least one of --client-id, --team-id, --key-id, "
                "--private-key, or --ad-account-id"
            )
        if args.private_key:
            key_path = Path(args.private_key).expanduser().resolve()
            if not key_path.is_file():
                raise ValueError(f"private key does not exist: {key_path}")
            values["private_key_path"] = str(key_path)
        if args.ad_account_id and not str(args.ad_account_id).strip().isdigit():
            raise ValueError("--ad-account-id must be Apple's numeric account ID")
        target = save_apple_ads_config(values, path=_ads_config_path(args))
        output = {
            "config": str(target),
            "saved": {key: value for key, value in values.items() if value is not None},
        }
        if args.json:
            print(json.dumps(output, indent=2))
        else:
            print(f"Saved Apple Ads settings in {target}")
            print("Next: ergo-aso ads accounts")
        return 0

    client = _ads_client(args)
    if args.ads_command == "accounts":
        accounts = _ads_accounts(client.accounts())
        if args.json:
            print(json.dumps({"accounts": accounts}, indent=2))
        else:
            if not accounts:
                print("No Apple Ads ad accounts were returned for this API user.")
            else:
                print(f"{'Ad account ID':<16} {'Name':<28} Roles")
                for account in accounts:
                    print(
                        f"{account['ad_account_id']:<16} {account['name'][:27]:<28} "
                        f"{', '.join(account['roles'])}"
                    )
                print("Configure one with: ergo-aso ads configure --ad-account-id <id>")
        return 0

    if args.ads_command == "status":
        identity = client.me()
        accounts = _ads_accounts(client.accounts())
        output = {
            "authenticated": bool(identity),
            "user": identity,
            "accessible_accounts": accounts,
            "configured_ad_account_id": client.config.ad_account_id,
        }
        if args.json:
            print(json.dumps(output, indent=2))
        else:
            print(f"Authenticated API user: {identity.get('userId', 'unknown')} · organization {identity.get('orgId', 'unknown')}")
            print(f"Accessible ad accounts: {len(accounts)} · configured account: {client.config.ad_account_id or 'not set'}")
        return 0

    workspace = _workspace(args)
    project = workspace.project
    if args.ads_command == "insights":
        country = normalize_country(args.country or project.get("country") or "us")
        if bool(args.start) != bool(args.end):
            raise ValueError("ads insights needs both --start and --end, or neither for the latest complete period")
        if args.start and args.end:
            start, end, granularity = args.start, args.end, "MONTHLY" if args.period == "month" else "WEEKLY_SUN_SAT"
        else:
            start, end, granularity = default_insight_range(
                args.period, today=datetime.now(timezone.utc).date()
            )
        rows = client.search_term_popularity(
            country=country,
            genre=args.genre,
            start=start,
            end=end,
            granularity=granularity,
            page_size=max(1, args.page_size),
            max_results=max(1, args.limit),
        )
        with Store(effective_db_path(workspace)) as store:
            run = store.get_run(args.run) if args.run else store.latest_run(country)
            if run is None:
                run_id = store.save_research(
                    country=country,
                    seeds=[],
                    concept=project.get("concept"),
                    app_id=project.get("app_id"),
                    params={
                        "origin": "apple-ads-insights",
                        "genre": args.genre,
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
        output = {
            "run_id": run_id,
            "country": country,
            "genre": args.genre,
            "start": start,
            "end": end,
            "granularity": granularity,
            "source": "apple-ads-insights",
            "imported": imported,
            "keywords": top,
        }
        if args.json:
            print(json.dumps(output, indent=2, ensure_ascii=False))
        else:
            print(
                f"Imported {imported} Apple Ads search-term scores into run #{run_id} "
                f"({country.upper()} · {args.genre} · {start} → {end})."
            )
            print("Popularity comes from Apple's 1–100 country-wide insight scale; confidence is mixed until measured difficulty is added.")
            _print_keyword_table(top)
        return 0

    if args.ads_command == "suggest":
        app_id = args.app_id or project.get("app_id")
        if not app_id:
            raise ValueError("ads suggest needs --app-id or a project initialized with --app-id")
        country = normalize_country(args.country or project.get("country") or "us")
        terms = args.term if args.term is not None else list(project.get("seeds") or [])
        rows = client.keyword_suggestions(
            str(app_id),
            country=country,
            terms=[str(value) for value in terms] or None,
            page_size=max(1, args.page_size),
            max_results=max(1, args.limit),
        )
        with Store(effective_db_path(workspace)) as store:
            run = store.get_run(args.run) if args.run else store.latest_run(country)
            if run is None:
                run_id = store.save_research(
                    country=country,
                    seeds=[str(value) for value in terms],
                    concept=project.get("concept"),
                    app_id=str(app_id),
                    params={"origin": "apple-ads-suggest"},
                    records=[],
                )
            else:
                run_id = int(run["id"])
            imported = store.add_metrics(
                run_id,
                [{"keyword": row["keyword"], "popularity": row["popularity"]} for row in rows],
                source="apple-ads",
            )
            top = store.scored_keywords(run_id)[:25]
        output = {
            "run_id": run_id,
            "country": country,
            "source": "apple-ads",
            "imported": imported,
            "keywords": top,
        }
        if args.json:
            print(json.dumps(output, indent=2, ensure_ascii=False))
        else:
            print(
                f"Imported {imported} Apple Ads keyword-popularity scores into run #{run_id} "
                f"for {country.upper()}. Confidence is mixed until measured difficulty is added."
            )
            _print_keyword_table(top)
        return 0

    if args.ads_command == "lookup":
        rows = client.phrase_popularity([str(value) for value in args.phrase])
        country = normalize_country(project.get("country") or "us")
        with Store(effective_db_path(workspace)) as store:
            run = store.get_run(args.run) if args.run else store.latest_run(country)
            if run is None:
                run_id = store.save_research(
                    country=country,
                    seeds=[str(value) for value in args.phrase],
                    concept=project.get("concept"),
                    app_id=project.get("app_id"),
                    params={"origin": "apple-ads-lookup"},
                    records=[],
                )
            else:
                run_id = int(run["id"])
            imported = store.add_metrics(
                run_id,
                [{"keyword": row["keyword"], "popularity": row["popularity"]} for row in rows],
                source="apple-ads-phrases",
            )
            top = store.scored_keywords(run_id)[:25]
        note = (
            "Apple's exact phrase-suggestion contract returns relative popularity without "
            "a Storefront filter; prefer ads suggest for a country-scoped signal."
        )
        output = {
            "run_id": run_id,
            "source": "apple-ads-phrases",
            "imported": imported,
            "scope_note": note,
            "keywords": top,
        }
        if args.json:
            print(json.dumps(output, indent=2, ensure_ascii=False))
        else:
            print(f"Imported {imported} exact phrase-popularity scores into run #{run_id}.")
            print(note)
            _print_keyword_table(top)
        return 0

    raise ValueError(f"unknown ads command: {args.ads_command}")


def _ads_accounts(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    output: list[dict[str, Any]] = []
    for row in rows:
        account = row.get("adAccount") if isinstance(row, dict) else None
        if not isinstance(account, dict) or account.get("id") is None:
            continue
        output.append(
            {
                "ad_account_id": str(account["id"]),
                "name": str(account.get("name") or ""),
                "org_id": str(account.get("orgId") or ""),
                "roles": [str(role) for role in row.get("roles", [])],
            }
        )
    return output


def _translation_translator(config) -> ChatCompletionsTranslator:
    return ChatCompletionsTranslator(config)


def _cmd_translate(args: argparse.Namespace) -> int:
    workspace = _workspace(args)
    raw_locales = [
        value.strip()
        for raw in (args.locale or [])
        for value in str(raw).split(",")
        if value.strip()
    ]
    if args.all:
        raw_locales = sorted(SUPPORTED_LOCALES)
    locales = [
        locale
        for locale in dict.fromkeys(raw_locales)
        if locale != args.source_locale
    ]
    if not locales:
        raise ValueError("translate needs --locale <code>, --locale code1,code2, or --all")
    unsupported = [locale for locale in locales if locale not in SUPPORTED_LOCALES]
    if unsupported:
        raise ValueError(f"unsupported App Store locale(s): {', '.join(unsupported)}")
    source_fields = read_metadata_fields(workspace.root, args.source_locale)
    source_errors = validate_translation(source_fields, source_fields, args.source_locale)
    if source_errors:
        raise ValueError("source metadata is invalid: " + "; ".join(source_errors))
    glossary: dict[str, Any] = {}
    if args.glossary:
        glossary_path = Path(args.glossary).expanduser().resolve()
        try:
            loaded = json.loads(glossary_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError(f"could not read glossary JSON at {glossary_path}: {exc}") from exc
        if not isinstance(loaded, dict):
            raise ValueError("glossary JSON must be an object")
        glossary = loaded
    provider_config = load_provider_config(
        config_path=_ads_config_path(args),
        provider=args.provider,
        base_url=args.base_url,
        model=args.model,
        key_file=args.key_file,
        timeout=args.timeout,
    )
    translator = _translation_translator(provider_config)
    brand = args.brand if args.brand is not None else workspace.project.get("brand")
    batch = translate_locale_batch(
        source_fields=source_fields,
        locales=locales,
        translator=translator,
        brand=brand,
        glossary=glossary,
        workers=max(1, args.concurrency),
    )
    batch["source_locale"] = args.source_locale
    batch["provider"] = provider_config.provider
    batch["model"] = provider_config.model
    written: list[str] = []
    if args.write and (batch["ok"] or args.partial):
        try:
            written = [
                str(path)
                for path in write_translated_locales(
                    batch,
                    root=workspace.root,
                    force=args.force,
                )
            ]
            batch["written"] = written
            manifest_dir = workspace.root / ".ergo-aso" / "translations"
            manifest_dir.mkdir(parents=True, exist_ok=True)
            manifest = manifest_dir / f"{args.source_locale}-latest.json"
            manifest.write_text(json.dumps(batch, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        except FileExistsError as exc:
            batch["write_error"] = str(exc)
    elif args.write and not args.partial and not batch["ok"]:
        batch["write_error"] = "validation failed; no files were written (use --partial to write successful locales only)"
    if args.json:
        print(json.dumps(batch, indent=2, ensure_ascii=False))
    else:
        print(
            f"Translated {batch['succeeded']} locale(s); {batch['failed']} failed "
            f"with {provider_config.provider}/{provider_config.model}."
        )
        for locale, result in batch["locales"].items():
            status = "OK" if result["ok"] else "FAIL"
            chars = " · ".join(f"{field} {count}" for field, count in result["characters"].items())
            print(f"  {status:<4} {locale:<8} {chars}")
            for error in result["errors"]:
                print(f"       {error}")
            for warning in result.get("warnings", []):
                print(f"       warning: {warning}")
        if written:
            print(f"Wrote {len(written)} metadata file(s).")
        if batch.get("write_error"):
            print(f"Write skipped: {batch['write_error']}")
        if not args.write:
            print("Preview only. Re-run with --write to create validated fastlane metadata files.")
    return 0 if batch["ok"] and not batch.get("write_error") else 1


def _xcstrings_translator(config, batch_size: int) -> XcstringsTranslator:
    return XcstringsTranslator(config, batch_size=batch_size)


def _cmd_localize(args: argparse.Namespace) -> int:
    if args.localize_command == "headings":
        return _cmd_localize_headings(args)
    if args.localize_command == "scan-swift":
        workspace = _workspace(args)
        path = Path(args.path).expanduser()
        if not path.is_absolute():
            path = workspace.root / path
        report = scan_swift_tree(path)
        if args.output:
            output_path = Path(args.output).expanduser()
            if not output_path.is_absolute():
                output_path = workspace.root / output_path
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            report["output"] = str(output_path)
        if args.json:
            print(json.dumps(report, indent=2, ensure_ascii=False))
        else:
            summary = report["summary"]
            print(
                f"Scanned {summary['swift_files']} Swift file(s): "
                f"{summary['findings']} visible literal candidate(s), "
                f"{summary['unique_translatable_literals']} unique, "
                f"{summary['interpolated_manual']} interpolated/manual"
            )
            for item in report["findings"]:
                marker = "MANUAL" if item["interpolated"] else "CANDIDATE"
                print(
                    f"  {marker:<9} {item['relative_path']}:{item['line']}:{item['column']} "
                    f"[{item['api']}] {item['raw']}"
                )
            print(report["limitations"])
        return 0
    workspace = _workspace(args)
    source = Path(args.path).expanduser()
    if not source.is_absolute():
        source = workspace.root / source
    source = source.resolve()
    if source.is_dir():
        paths = sorted(source.rglob("*.xcstrings"))
    elif source.is_file() and source.suffix == ".xcstrings":
        paths = [source]
    else:
        raise ValueError(f"{source} is not a .xcstrings file or project directory")
    if not paths:
        raise ValueError(f"no .xcstrings files found under {source}")
    raw_locales = [
        value.strip()
        for raw in (args.locale or [])
        for value in str(raw).split(",")
        if value.strip()
    ]
    if args.all:
        raw_locales = sorted(XCODE_LOCALES)
    if not raw_locales:
        raise ValueError("localize xcstrings needs --locale <code> or --all")
    glossary: dict[str, Any] = {}
    if args.glossary:
        glossary_path = Path(args.glossary).expanduser().resolve()
        try:
            loaded = json.loads(glossary_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError(f"could not read glossary JSON at {glossary_path}: {exc}") from exc
        if not isinstance(loaded, dict):
            raise ValueError("glossary JSON must be an object")
        glossary = loaded
    config = load_provider_config(
        config_path=_ads_config_path(args),
        provider=args.provider,
        base_url=args.base_url,
        model=args.model,
        key_file=args.key_file,
        timeout=args.timeout,
    )
    translator = _xcstrings_translator(config, max(1, args.batch_size))
    reports: list[dict[str, Any]] = []
    manifest_dir = workspace.root / ".ergo-aso" / "localizations"
    for catalog_path in paths:
        try:
            plan = prepare_catalog(
                catalog_path,
                locales=raw_locales,
                repair_identical=args.repair_identical,
            )
            batch = translate_catalog(
                plan,
                translator,
                workers=max(1, args.concurrency),
                glossary=glossary,
                brand=args.brand if args.brand is not None else workspace.project.get("brand"),
            )
        except TranslationError as exc:
            reports.append(
                {
                    "catalog": str(catalog_path),
                    "ok": False,
                    "errors": [str(exc)],
                }
            )
            continue
        report: dict[str, Any] = {
            "catalog": str(catalog_path),
            "source_language": plan.source_language,
            "targets": plan.targets,
            "entry_count": len(plan.entries),
            "skipped": plan.skipped,
            **batch,
        }
        report["catalog"] = str(catalog_path)
        if args.write:
            try:
                report["write"] = write_catalog(
                    plan,
                    batch,
                    workspace_root=workspace.root,
                    partial=args.partial,
                )
            except TranslationError as exc:
                report["write_error"] = str(exc)
                report["ok"] = False
        reports.append(report)
        if args.write and report.get("write", {}).get("written"):
            manifest_dir.mkdir(parents=True, exist_ok=True)
            digest = hashlib.sha256(str(catalog_path).encode()).hexdigest()[:12]
            manifest = manifest_dir / f"{digest}-latest.json"
            manifest.write_text(
                json.dumps(
                    {
                        key: value
                        for key, value in report.items()
                        if key not in {"locales"}
                    },
                    indent=2,
                    ensure_ascii=False,
                )
                + "\n",
                encoding="utf-8",
            )
    overall = {"ok": all(report.get("ok", False) for report in reports), "catalogs": reports}
    if args.json:
        print(json.dumps(overall, indent=2, ensure_ascii=False))
    else:
        for report in reports:
            status = "OK" if report.get("ok") else "FAIL"
            print(
                f"{status} {report['catalog']} · entries {report.get('entry_count', 0)} · "
                f"locales {report.get('succeeded', 0)} ok/{report.get('failed', 0)} failed · "
                f"skipped {len(report.get('skipped', []))}"
            )
            for locale, result in report.get("locales", {}).items():
                print(f"  {locale:<8} {'OK' if result['ok'] else 'FAIL'} · {len(result['translations'])} translated")
                for error in result.get("errors", [])[:5]:
                    key = f" [{error['key']}]" if error.get("key") else ""
                    print(f"           {key} {error['message']}")
            if report.get("write"):
                write = report["write"]
                print(
                    f"  wrote {write.get('applied', 0)} value(s); backup: {write.get('backup')}"
                    if write.get("written")
                    else "  no catalog changes were needed"
                )
            if report.get("write_error"):
                print(f"  write skipped: {report['write_error']}")
        if not args.write:
            print("Preview only. Re-run with --write to merge validated values and create a backup.")
    return 0 if overall["ok"] else 1


def _headings_translator(config) -> ScreenshotHeadingsTranslator:
    return ScreenshotHeadingsTranslator(config)


def _cmd_localize_headings(args: argparse.Namespace) -> int:
    workspace = _workspace(args)
    path = Path(args.path).expanduser()
    if not path.is_absolute():
        path = workspace.root / path
    raw_locales = [
        value.strip()
        for raw in (args.locale or [])
        for value in str(raw).split(",")
        if value.strip()
    ]
    if args.all:
        raw_locales = sorted(SUPPORTED_LOCALES)
    if not raw_locales:
        raise ValueError("localize headings needs --locale <code> or --all")
    glossary: dict[str, Any] = {}
    if args.glossary:
        glossary_path = Path(args.glossary).expanduser().resolve()
        try:
            loaded = json.loads(glossary_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError(f"could not read glossary JSON at {glossary_path}: {exc}") from exc
        if not isinstance(loaded, dict):
            raise ValueError("glossary JSON must be an object")
        glossary = loaded
    plan = prepare_headings(
        path,
        source_locale=args.source_locale,
        locales=raw_locales,
        replace_existing=args.replace_existing,
    )
    if not plan.targets:
        batch = {"ok": True, "locales": {}, "succeeded": 0, "failed": 0, "heading_count": len(plan.source_headings)}
    else:
        config = load_provider_config(
            config_path=_ads_config_path(args),
            provider=args.provider,
            base_url=args.base_url,
            model=args.model,
            key_file=args.key_file,
            timeout=args.timeout,
        )
        batch = translate_headings(
            plan,
            _headings_translator(config),
            workers=max(1, args.concurrency),
            brand=args.brand if args.brand is not None else workspace.project.get("brand"),
            glossary=glossary,
        )
        batch["provider"] = config.provider
        batch["model"] = config.model
    batch["source_locale"] = args.source_locale
    batch["path"] = str(plan.path)
    batch["targets"] = plan.targets
    if args.write:
        try:
            batch["write"] = write_headings(
                plan,
                batch,
                workspace_root=workspace.root,
                partial=args.partial,
            )
            if batch["write"].get("written"):
                manifest_dir = workspace.root / ".ergo-aso" / "localizations"
                manifest_dir.mkdir(parents=True, exist_ok=True)
                manifest = manifest_dir / "headings-latest.json"
                manifest.write_text(
                    json.dumps(
                        {key: value for key, value in batch.items() if key != "locales"},
                        indent=2,
                        ensure_ascii=False,
                    )
                    + "\n",
                    encoding="utf-8",
                )
        except TranslationError as exc:
            batch["write_error"] = str(exc)
            batch["ok"] = False
    if args.json:
        print(json.dumps(batch, indent=2, ensure_ascii=False))
    else:
        print(
            f"{'OK' if batch['ok'] else 'FAIL'} {plan.path} · "
            f"{batch['succeeded']} locale(s) ok · {batch['failed']} failed · "
            f"{batch['heading_count']} heading(s) per locale"
        )
        for locale, result in batch["locales"].items():
            print(f"  {locale:<8} {'OK' if result['ok'] else 'FAIL'}")
            for error in result.get("errors", []):
                index = f" heading {error['index']}" if error.get("index") else ""
                print(f"           {index}: {error['message']}")
            for warning in result.get("warnings", []):
                print(f"           warning heading {warning['index']}: {warning['message']}")
        if batch.get("write"):
            write = batch["write"]
            print(
                f"Wrote {write.get('locales', 0)} locale(s); backup: {write.get('backup')}"
                if write.get("written")
                else "No headings.json changes were needed."
            )
        if batch.get("write_error"):
            print(f"Write skipped: {batch['write_error']}")
        if not args.write:
            print("Preview only. Re-run with --write before running the screenshot renderer.")
    return 0 if batch["ok"] and not batch.get("write_error") else 1


def _cmd_preflight(args: argparse.Namespace) -> int:
    workspace = _workspace(args)
    locales = [
        value.strip()
        for raw in (args.locale or [])
        for value in str(raw).split(",")
        if value.strip()
    ]
    report = run_preflight(
        workspace.root,
        country=args.country,
        locales=locales or None,
        source_locale=args.source_locale,
        db=effective_db_path(workspace) if args.db else None,
    )
    if args.output:
        output = Path(args.output).expanduser()
        if not output.is_absolute():
            output = workspace.root / output
        output.parent.mkdir(parents=True, exist_ok=True)
        content = (
            json.dumps(report, indent=2, ensure_ascii=False)
            if output.suffix.lower() == ".json"
            else render_preflight_markdown(report)
        )
        temporary = output.with_name(f".{output.name}.tmp-{os.getpid()}")
        temporary.write_text(str(content).rstrip() + "\n", encoding="utf-8")
        os.replace(temporary, output)
        report["report_path"] = str(output)
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print(
            f"Preflight {report['status']}: {report['summary']['pass']} pass, "
            f"{report['summary']['warn']} warn, {report['summary']['fail']} fail, "
            f"{report['summary']['info']} info."
        )
        for check in report["checks"]:
            print(f"  {check['status']:<4} {check['category']:<10} {check['name']}: {check['detail']}")
        if report.get("report_path"):
            print(f"Report: {report['report_path']}")
        print("Manual App Review steps remain; use --json or --output for the full list.")
    failed = report["status"] == "FAIL" or (args.strict and report["status"] == "WARN")
    return 1 if failed else 0


def _cmd_pricing(args: argparse.Namespace) -> int:
    workspace = _workspace(args)

    def resolve(value: str) -> Path:
        path = Path(value).expanduser()
        return path if path.is_absolute() else workspace.root / path

    points = load_price_points(resolve(args.price_points))
    gni: dict[str, float] = {}
    ratios: dict[str, float] = {}
    if args.model == "gni":
        if not args.gni:
            raise ValueError("pricing model gni needs --gni territory,gni_per_capita_usd")
        gni = load_factor_table(resolve(args.gni), value_field="gni_per_capita_usd")
    elif args.model in {"bigmac", "netflix"}:
        if not args.ratios:
            raise ValueError(f"pricing model {args.model} needs --ratios territory,ratio")
        ratios = load_factor_table(resolve(args.ratios), value_field="ratio")
    plan = build_price_plan(
        price_points=points,
        model=args.model,
        gni_rows=gni,
        ratio_rows=ratios,
        gni_high_threshold=args.gni_high_threshold,
        gni_low_threshold=args.gni_low_threshold,
        high_factor=args.high_factor,
        mid_factor=args.mid_factor,
        low_factor=args.low_factor,
        max_deviation_pct=args.max_deviation_pct,
    )
    if args.write:
        json_path, csv_path = write_price_plan(plan, workspace.root)
        plan["files"] = {"json": str(json_path), "csv": str(csv_path)}
    if args.json:
        print(json.dumps(plan, indent=2, ensure_ascii=False))
    else:
        summary = plan["summary"]
        print(
            f"Pricing plan ({plan['model']}): {summary['planned']} planned, "
            f"{summary['skipped']} skipped from {summary['territory_products']} territory-product groups."
        )
        print(f"{'Territory':<10} {'Product':<14} {'Class':<12} {'Target':>10} {'Selected':>10} {'Δ%':>7}  Currency")
        for row in plan["planned"]:
            print(
                f"{row['territory']:<10} {row['product'][:13]:<14} {row['classification']:<12} "
                f"{row['target_price']:>10.2f} {row['selected_price']:>10.2f} {row['deviation_pct']:>7.2f}  {row['currency']}"
            )
        if plan["skipped"]:
            print("\nSkipped:")
            for row in plan["skipped"]:
                print(f"  {row['product']} / {row['territory']}: {row['reason']}")
        print(f"\n{plan['note']}")
        if plan.get("files"):
            print(f"Saved: {plan['files']['json']} and {plan['files']['csv']}")
    return 0


def _cmd_render(args: argparse.Namespace) -> int:
    workspace = _workspace(args)
    project = Path(args.path).expanduser()
    if not project.is_absolute():
        project = workspace.root / project
    result = run_screenshot_render(
        project,
        device=args.device,
        locale=args.locale,
        timeout=max(1.0, args.timeout),
        fail_on_shrink=args.fail_on_shrink,
    )
    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        if result.get("stdout"):
            print(result["stdout"], end="" if result["stdout"].endswith("\n") else "\n")
        if result.get("stderr"):
            print(result["stderr"], file=sys.stderr, end="" if result["stderr"].endswith("\n") else "\n")
        if result["warnings"]:
            print("Warnings:")
            for warning in result["warnings"]:
                print(f"  - {warning}")
        print(
            f"Renderer {'succeeded' if result['ok'] else 'failed'} · "
            f"{len(result['fit'])} fit-log row(s) · {len(result['shrunk'])} shrunk"
        )
    return 0 if result["ok"] else 1


def _cmd_demo(args: argparse.Namespace) -> int:
    result = create_demo(args.destination, force=args.force)
    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        print(f"Created synthetic Ergo ASO demo at {result['root']}")
        print(f"Dashboard: {result['dashboard']}")
        print(f"Preflight: {result['preflight_status']} (details in preflight.md/json)")
        print("All demo data is synthetic. Next, open the dashboard or run:")
        print(f"  ergo-aso --dir {result['root']} preflight --locale en-US,de-DE,es-ES")
    return 0


def _asc_client(args: argparse.Namespace) -> AscClient:
    return AscClient(load_asc_config(config_path=_ads_config_path(args)))


def _write_json_output(
    workspace_root: Path,
    output: str | None,
    value: Any,
) -> Path | None:
    if not output:
        return None
    path = Path(output).expanduser()
    if not path.is_absolute():
        path = workspace_root / path
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp-{os.getpid()}")
    temporary.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(temporary, path)
    return path


def _cmd_asc(args: argparse.Namespace) -> int:
    workspace = _workspace(args)
    if args.asc_command == "pull-metadata":
        app_id = args.app_id or workspace.project.get("app_id")
        if not app_id:
            raise ValueError("asc pull-metadata needs --app-id or a project initialized with --app-id")
        client = _asc_client(args)
        snapshot = fetch_remote_metadata(
            client,
            app_id=str(app_id),
            platform=args.platform,
            version_id=args.version_id,
            version_string=args.version,
            app_info_id=args.app_info_id,
        )
        write_result = write_remote_metadata(
            snapshot,
            root=workspace.root,
            write=args.write,
            force=args.force,
        )
        output = {"snapshot": snapshot, "write": write_result}
        if args.json:
            print(json.dumps(output, indent=2, ensure_ascii=False))
        else:
            locales = snapshot["locales"]
            fields = sum(len(values) for values in locales.values())
            print(
                f"Pulled {fields} field(s) across {len(locales)} locale(s) · "
                f"appInfo {snapshot['app_info']['id']} · version {snapshot['version']['id']}"
            )
            if args.write:
                print(f"Wrote {len(write_result['written'])} local file(s).")
                if write_result.get("backup"):
                    print(f"Backup: {write_result['backup']}")
            else:
                print(
                    f"Preview only · {len(write_result['would_change'])} existing file(s) would change · "
                    "re-run with --write."
                )
        return 0
    if args.asc_command == "push-metadata":
        app_id = args.app_id or workspace.project.get("app_id")
        if not app_id:
            raise ValueError("asc push-metadata needs --app-id or a project initialized with --app-id")
        client = _asc_client(args)
        snapshot = fetch_remote_metadata(
            client,
            app_id=str(app_id),
            platform=args.platform,
            version_id=args.version_id,
            version_string=args.version,
            app_info_id=args.app_info_id,
        )
        plan = plan_remote_metadata_push(snapshot, root=workspace.root)
        result: dict[str, Any] = {"app_id": str(app_id), "plan": plan, "applied": False}
        success = True
        if args.apply:
            execution = apply_remote_metadata_plan(client, plan)
            verification = verify_remote_metadata_push(client, plan)
            result.update(
                {
                    "applied": bool(execution["responses"]),
                    "execution": execution,
                    "verification": verification,
                }
            )
            success = execution["ok"] and verification["verified"]
            result["ok"] = success
            result["result_path"] = str(write_push_result(result, root=workspace.root))
        else:
            result["ok"] = True
            result["dry_run"] = True
        if args.json:
            print(json.dumps(result, indent=2, ensure_ascii=False))
        else:
            summary = plan["summary"]
            print(
                f"{'DRY RUN' if not args.apply else 'APPLY'} · "
                f"{summary['changes']} remote field change(s), {summary['skipped']} skipped"
            )
            for action in plan["actions"]:
                print(f"  PATCH {action['locale']}/{action['field']}: {action['before']!r} → {action['after']!r}")
            for skipped in plan["skipped"]:
                print(f"  SKIP {skipped['locale']}/{skipped['field']}: {skipped['reason']}")
            if args.apply:
                print(
                    f"Applied {len(result['execution']['responses'])} request(s) · "
                    f"read-back {'verified' if result['verification']['verified'] else 'FAILED'}"
                )
                if result["execution"].get("error"):
                    print(f"Execution error: {result['execution']['error']}")
                if result["verification"]["mismatches"]:
                    print(f"Mismatches: {len(result['verification']['mismatches'])}")
                print(f"Result: {result['result_path']}")
            else:
                print("No request was sent. Re-run with --apply to execute and read back.")
        return 0 if success else 1
    if args.asc_command == "status":
        client = _asc_client(args)
        response = client.request("GET", "/v1/apps?limit=1")
        result = {
            "authenticated": True,
            "key_id": client.config.key_id,
            "issuer_id": client.config.issuer_id,
            "apps_returned": len(response.get("data") or []),
        }
        if args.json:
            print(json.dumps(result, indent=2))
        else:
            print(
                f"App Store Connect authentication succeeded · key {client.config.key_id} · "
                f"{result['apps_returned']} app(s) returned"
            )
        return 0

    if args.asc_command == "get":
        validate_api_path(args.path)
        client = _asc_client(args)
        response = client.get_all(args.path) if args.all else client.request("GET", args.path)
        path = _write_json_output(workspace.root, args.output, response)
        if path:
            print(f"Saved App Store Connect response: {path}")
        else:
            print(json.dumps(response, indent=2, ensure_ascii=False))
        return 0

    method = args.method.upper()
    clean_path = validate_api_path(args.path)
    verify_path = validate_api_path(args.verify_path) if args.verify_path else None
    body: Any = None
    if args.body_file:
        body_path = Path(args.body_file).expanduser()
        if not body_path.is_absolute():
            body_path = workspace.root / body_path
        try:
            size = body_path.stat().st_size
            if size > 5 * 1024 * 1024:
                raise ValueError("request body exceeds the 5 MB safety limit")
            body = json.loads(body_path.read_text(encoding="utf-8"))
        except OSError as exc:
            raise ValueError(f"could not read request body {body_path}: {exc}") from exc
        except json.JSONDecodeError as exc:
            raise ValueError(f"request body is not valid JSON: {exc}") from exc
    if method == "GET":
        response = _asc_client(args).request("GET", clean_path)
        output_path = _write_json_output(workspace.root, args.output, response)
        if output_path:
            print(f"Saved App Store Connect response: {output_path}")
        else:
            print(json.dumps(response, indent=2, ensure_ascii=False))
        return 0
    summary = mutation_summary(method, clean_path, body)
    if not args.apply:
        result = {
            "dry_run": True,
            "applied": False,
            **summary,
            "note": "No request was sent. Re-run with --apply and a --verify-path for read-back.",
        }
    else:
        client = _asc_client(args)
        response = client.request(method, clean_path, body)
        result = {
            "dry_run": False,
            "applied": True,
            **summary,
            "response": response,
            "readback_performed": bool(verify_path),
        }
        if verify_path:
            result["readback"] = client.request("GET", verify_path)
        else:
            result["warning"] = "No --verify-path was supplied; the mutation has NOT been read back."
    output_path = _write_json_output(workspace.root, args.output, result)
    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    elif not args.apply:
        print(f"DRY RUN: would send {method} {clean_path} ({summary.get('data_type') or 'request body'})")
        print("No request was sent. Use --apply to execute.")
    else:
        print(
            f"Applied {method} {clean_path} · "
            + ("read-back performed" if verify_path else "NOT read back")
        )
    if output_path:
        print(f"Saved result: {output_path}")
    return 0


def _cmd_doctor() -> int:
    skill_root = Path(__file__).resolve().parents[1]
    script = skill_root / "scripts" / "check_setup.sh"
    if not script.exists():
        print(f"error: setup checker not found at {script}", file=sys.stderr)
        return 2
    return subprocess.call(["bash", str(script)])


def _print_keyword_table(rows: list[dict[str, Any]]) -> None:
    if not rows:
        print("No candidates.")
        return
    print(
        f"{'Opportunity':>11} {'Demand':>7} {'Win':>5} {'Fit':>5} "
        f"{'Hints#':>6} {'Own#':>5}  {'Confidence':<15} Keyword"
    )
    for row in rows:
        hints = "—" if row["hint_rank"] is None else str(row["hint_rank"])
        own = "—" if row["own_rank"] is None else str(row["own_rank"])
        print(
            f"{row['opportunity']:>11.1f} {row['demand']:>7.1f} {row['winnability']:>5.1f} "
            f"{row['fit']:>5.1f} {hints:>6} {own:>5}  {row['confidence']:<15} {row['keyword']}"
        )


def _print_keyword_csv(rows: list[dict[str, Any]]) -> None:
    output = io.StringIO()
    fields = [
        "keyword", "country", "opportunity", "demand", "winnability", "fit",
        "confidence", "hint_rank", "own_rank", "search_count", "saturation",
        "incumbent_strength", "sources",
    ]
    writer = csv.DictWriter(output, fieldnames=fields, extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        writer.writerow({**row, "sources": ";".join(row.get("sources") or [])})
    print(output.getvalue(), end="")

