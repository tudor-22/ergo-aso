from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from .apple import normalize_country
from .audit import SUPPORTED_LOCALES, audit_metadata
from .headings import load_headings
from .planner import COUNTRY_LOCALES, build_plan, read_current_listing
from .store import Store
from .swift_scan import scan_swift_tree
from .translation import TranslationError
from .workspace import Workspace, effective_db_path, load_workspace
from .xcstrings import ASC_TO_XCODE, audit_catalog, prepare_catalog


MANUAL_STEPS = [
    "Complete and publish the App Privacy survey in App Store Connect.",
    "Open Age Rating in the UI and confirm no required question is blank.",
    "Attach in-app purchases/subscriptions to the first version in the UI.",
    "Upload required IAP review screenshots.",
    "Confirm icon and every required screenshot slot are present.",
    "Answer the Health & Fitness Regulated Medical Device question if applicable.",
    "Submit the final version for review.",
]


@dataclass(frozen=True)
class Check:
    category: str
    name: str
    status: str
    detail: str
    data: dict[str, Any] | None = None

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def _check(category: str, name: str, status: str, detail: str, **data: Any) -> Check:
    return Check(category, name, status, detail, data or None)


def run_preflight(
    root: str | Path = ".",
    *,
    country: str | None = None,
    locales: list[str] | None = None,
    source_locale: str = "en-US",
    db: str | Path | None = None,
) -> dict[str, Any]:
    workspace = load_workspace(root, db)
    project = workspace.project
    selected_country = normalize_country(country or project.get("country") or "us")
    metadata_root = workspace.root / "fastlane" / "metadata"
    discovered_locales = (
        sorted(path.name for path in metadata_root.iterdir() if path.is_dir())
        if metadata_root.is_dir()
        else []
    )
    selected_locales = list(
        dict.fromkeys(
            locales
            or [
                source_locale,
                *[locale for locale in discovered_locales if locale != source_locale],
            ]
        )
    )
    checks: list[Check] = []
    checks.append(
        _check(
            "project",
            "Project initialized",
            "PASS" if workspace.project_path.exists() else "WARN",
            (
                f"Project config found for {selected_country.upper()}."
                if workspace.project_path.exists()
                else "No .ergo-aso/project.json; using command defaults."
            ),
        )
    )
    if project.get("app_id"):
        checks.append(_check("project", "App Store ID", "PASS", f"Using app ID {project['app_id']}."))
    else:
        checks.append(_check("project", "App Store ID", "WARN", "No project app ID is configured."))

    research_rows: list[dict[str, Any]] = []
    selected_run: dict[str, Any] | None = None
    state_path = effective_db_path(workspace)
    if state_path.exists():
        with Store(state_path) as store:
            run = store.latest_run(selected_country)
            if run is not None:
                selected_run = dict(run)
                research_rows = store.scored_keywords(run["id"])
    if selected_run is None:
        checks.append(
            _check(
                "research",
                "Storefront snapshot",
                "WARN",
                f"No research snapshot exists for {selected_country.upper()}.",
            )
        )
    else:
        counts = {"measured": 0, "mixed": 0, "public-signals": 0}
        measured_demand = 0
        sources: set[str] = set()
        for row in research_rows:
            counts[row["confidence"]] = counts.get(row["confidence"], 0) + 1
            sources.update(row.get("sources") or [])
            if row.get("measured", {}).get("popularity") is not None:
                measured_demand += 1
        checks.append(
            _check(
                "research",
                "Snapshot available",
                "PASS",
                f"Run #{selected_run['id']} has {len(research_rows)} candidates.",
                **counts,
            )
        )
        if counts["public-signals"] == len(research_rows):
            checks.append(
                _check(
                    "research",
                    "Demand provenance",
                    "WARN",
                    "All candidates are public-signals; no measured Apple Ads/provider popularity is present.",
                )
            )
        elif measured_demand < max(1, len(research_rows) // 2):
            checks.append(
                _check(
                    "research",
                    "Demand provenance",
                    "WARN",
                    f"{measured_demand} of {len(research_rows)} candidates have measured popularity.",
                )
            )
        else:
            checks.append(
                _check(
                    "research",
                    "Demand provenance",
                    "PASS",
                    f"{measured_demand} of {len(research_rows)} candidates have measured popularity.",
                    sources=sorted(sources),
                )
            )

    if not metadata_root.is_dir():
        checks.append(
            _check(
                "metadata",
                "Metadata directory",
                "FAIL",
                "fastlane/metadata does not exist.",
            )
        )
    else:
        audit = audit_metadata(workspace.root, source_locale=source_locale)
        summary = audit["summary"]
        checks.append(
            _check(
                "metadata",
                "Deterministic audit",
                "PASS" if summary["errors"] == 0 else "FAIL",
                f"{summary['locales']} locale(s), {summary['errors']} error(s), {summary['warnings']} warning(s).",
                findings=audit["findings"][:50],
            )
        )
        missing_targets: dict[str, list[str]] = {}
        for locale in selected_locales:
            directory = metadata_root / locale
            missing = [
                field
                for field in ("name", "description")
                if not (directory / f"{field}.txt").exists()
                or not (directory / f"{field}.txt").read_text(encoding="utf-8").strip()
            ]
            if missing:
                missing_targets[locale] = missing
        if missing_targets:
            checks.append(
                _check(
                    "metadata",
                    "Selected locale coverage",
                    "WARN",
                    f"{len(missing_targets)} selected locale(s) lack required source fields.",
                    missing=missing_targets,
                )
            )
        else:
            checks.append(
                _check(
                    "metadata",
                    "Selected locale coverage",
                    "PASS",
                    f"Required name/description files exist for {len(selected_locales)} selected locale(s).",
                )
            )
        if selected_run is not None and project.get("brand"):
            locale = COUNTRY_LOCALES.get(selected_country, selected_country)
            current = read_current_listing(workspace.root, locale)
            plan = build_plan(
                research_rows,
                brand=str(project["brand"]),
                country=selected_country,
                locale=locale,
                current_fields=current,
            )
            comparison = plan.get("current_listing")
            if comparison and comparison["coverage_delta"] > 0.05:
                checks.append(
                    _check(
                        "metadata",
                        "Listing opportunity",
                        "WARN",
                        f"Proposed metadata increases opportunity coverage by {comparison['coverage_delta']:.1f}.",
                        current=comparison["current"]["coverage_score"],
                        proposed=comparison["proposed"]["coverage_score"],
                    )
                )
            elif comparison:
                checks.append(
                    _check(
                        "metadata",
                        "Listing opportunity",
                        "PASS",
                        "Current listing already covers the proposed prioritized terms.",
                    )
                )

    headings_path = workspace.root / "headings.json"
    if headings_path.exists():
        try:
            headings = load_headings(headings_path)
            if source_locale not in headings:
                raise TranslationError(f"source locale {source_locale} is missing from headings.json")
            count = len(headings[source_locale])
            missing_headings = [locale for locale in selected_locales if locale not in headings]
            mismatched = [
                locale for locale in selected_locales
                if locale in headings and len(headings[locale]) != count
            ]
            if mismatched:
                checks.append(
                    _check(
                        "screenshots",
                        "Heading arrays",
                        "FAIL",
                        f"{len(mismatched)} locale(s) have a different heading count than {source_locale}.",
                        mismatched=mismatched,
                    )
                )
            elif missing_headings:
                checks.append(
                    _check(
                        "screenshots",
                        "Heading arrays",
                        "WARN",
                        f"{len(missing_headings)} selected locale(s) have no localized headings yet.",
                        missing=missing_headings,
                    )
                )
            else:
                checks.append(
                    _check(
                        "screenshots",
                        "Heading arrays",
                        "PASS",
                        f"{len(selected_locales)} selected locale(s) have {count} ordered headings.",
                    )
                )
            rendered = [
                locale
                for locale in selected_locales
                if (workspace.root / "out" / locale).is_dir()
                and any((workspace.root / "out" / locale).rglob("*.png"))
            ]
            checks.append(
                _check(
                    "screenshots",
                    "Rendered output",
                    "PASS" if len(rendered) == len(selected_locales) else "WARN",
                    f"{len(rendered)} of {len(selected_locales)} selected locale(s) have local rendered PNGs.",
                    missing=[locale for locale in selected_locales if locale not in rendered],
                )
            )
        except TranslationError as exc:
            checks.append(_check("screenshots", "Heading arrays", "FAIL", str(exc)))
    else:
        checks.append(
            _check(
                "screenshots",
                "Heading arrays",
                "INFO",
                "No headings.json; screenshot-heading localization is not configured in this workspace.",
            )
        )

    catalogs = [
        path
        for path in workspace.root.rglob("*.xcstrings")
        if ".ergo-aso" not in path.parts and ".git" not in path.parts
    ]
    if not catalogs:
        checks.append(
            _check(
                "in-app",
                "String Catalogs",
                "INFO",
                "No .xcstrings catalogs found; no String Catalog top-up checks were run.",
            )
        )
    else:
        target_xcode = list(
            dict.fromkeys(
                ASC_TO_XCODE.get(locale, locale) for locale in selected_locales
            )
        )
        missing_by_catalog: dict[str, dict[str, int]] = {}
        skipped_entries = 0
        catalog_errors: list[str] = []
        integrity_errors: list[dict[str, Any]] = []
        integrity_warnings: list[dict[str, Any]] = []
        for path in catalogs:
            try:
                plan = prepare_catalog(path, locales=target_xcode)
                missing: dict[str, int] = {
                    locale: 0 for locale in plan.targets
                }
                for entry_id, needed in plan.needed.items():
                    for locale in needed:
                        missing[locale] += 1
                missing = {locale: count for locale, count in missing.items() if count}
                if missing:
                    missing_by_catalog[str(path.relative_to(workspace.root))] = missing
                skipped_entries += len(plan.skipped)
                audit = audit_catalog(path)
                for finding in audit["findings"]:
                    located = {
                        "catalog": str(path.relative_to(workspace.root)),
                        **finding,
                    }
                    if finding["severity"] == "error":
                        integrity_errors.append(located)
                    else:
                        integrity_warnings.append(located)
            except TranslationError as exc:
                catalog_errors.append(f"{path}: {exc}")
        if catalog_errors:
            checks.append(
                _check(
                    "in-app",
                    "String Catalog coverage",
                    "FAIL",
                    f"{len(catalog_errors)} catalog(s) could not be inspected.",
                    errors=catalog_errors[:20],
                )
            )
        elif missing_by_catalog:
            total_missing = sum(
                count for locales in missing_by_catalog.values() for count in locales.values()
            )
            checks.append(
                _check(
                    "in-app",
                    "String Catalog coverage",
                    "WARN",
                    f"{total_missing} missing locale-string value(s) across {len(missing_by_catalog)} catalog(s).",
                    missing=missing_by_catalog,
                    skipped_entries=skipped_entries,
                )
            )
        else:
            checks.append(
                _check(
                    "in-app",
                    "String Catalog coverage",
                    "PASS",
                    f"Selected locale strings are covered across {len(catalogs)} catalog(s).",
                    skipped_entries=skipped_entries,
                )
            )
        if integrity_errors:
            checks.append(
                _check(
                    "in-app",
                    "String Catalog integrity",
                    "FAIL",
                    f"{len(integrity_errors)} existing translated value(s) violate protected-content/structure checks.",
                    errors=integrity_errors[:50],
                )
            )
        elif integrity_warnings:
            checks.append(
                _check(
                    "in-app",
                    "String Catalog integrity",
                    "WARN",
                    f"{len(integrity_warnings)} existing value(s) are identical to source.",
                    warnings=integrity_warnings[:50],
                )
            )
        else:
            checks.append(
                _check(
                    "in-app",
                    "String Catalog integrity",
                    "PASS",
                    "Existing translated String Catalog values passed protected-content checks.",
                )
            )

    swift = scan_swift_tree(workspace.root)
    swift_summary = swift["summary"]
    if swift_summary["swift_files"] == 0:
        checks.append(
            _check(
                "in-app",
                "Hardcoded Swift UI scan",
                "INFO",
                "No Swift source files found in the workspace.",
            )
        )
    elif swift_summary["findings"] == 0:
        checks.append(
            _check(
                "in-app",
                "Hardcoded Swift UI scan",
                "PASS",
                f"No direct hardcoded UI literal candidates found in {swift_summary['swift_files']} Swift file(s).",
            )
        )
    else:
        checks.append(
            _check(
                "in-app",
                "Hardcoded Swift UI scan",
                "WARN",
                f"{swift_summary['findings']} hardcoded UI literal candidate(s) found; "
                f"{swift_summary['interpolated_manual']} require manual format conversion.",
                examples=swift["findings"][:30],
            )
        )

    failed = sum(check.status == "FAIL" for check in checks)
    warned = sum(check.status == "WARN" for check in checks)
    status = "FAIL" if failed else "WARN" if warned else "PASS"
    return {
        "status": status,
        "root": str(workspace.root),
        "country": selected_country,
        "locales": selected_locales,
        "source_locale": source_locale,
        "summary": {
            "pass": sum(check.status == "PASS" for check in checks),
            "warn": warned,
            "fail": failed,
            "info": sum(check.status == "INFO" for check in checks),
        },
        "checks": [check.as_dict() for check in checks],
        "manual_steps": MANUAL_STEPS,
        "limitations": "Preflight is read-only and does not submit the app or prove semantic localization quality.",
    }


def render_preflight_markdown(report: dict[str, Any]) -> str:
    lines = [
        f"# Ergo ASO preflight — {report['status']}",
        "",
        f"- Workspace: `{report['root']}`",
        f"- Storefront: `{report['country']}`",
        f"- Source locale: `{report['source_locale']}`",
        f"- Checked locales: {', '.join(f'`{value}`' for value in report['locales'])}",
        "",
        "## Automated checks",
        "",
        "| Status | Area | Check | Result |",
        "|---|---|---|---|",
    ]
    for check in report["checks"]:
        detail = str(check["detail"]).replace("|", "\\|").replace("\n", " ")
        lines.append(f"| {check['status']} | {check['category']} | {check['name']} | {detail} |")
    lines.extend(["", "## Manual steps remaining", ""])
    lines.extend(f"{index}. {step}" for index, step in enumerate(report["manual_steps"], start=1))
    lines.extend(["", f"_{report['limitations']}_", ""])
    return "\n".join(lines)

