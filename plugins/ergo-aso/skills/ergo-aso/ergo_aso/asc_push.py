from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .asc_api import AscClient, AscError
from .asc_metadata import fetch_remote_metadata
from .audit import LIMITS


LOCAL_TO_API = {
    "name": ("app_info", "name", "appInfoLocalizations"),
    "subtitle": ("app_info", "subtitle", "appInfoLocalizations"),
    "privacy_url": ("app_info", "privacyPolicyUrl", "appInfoLocalizations"),
    "description": ("app_store_version", "description", "appStoreVersionLocalizations"),
    "keywords": ("app_store_version", "keywords", "appStoreVersionLocalizations"),
    "marketing_url": ("app_store_version", "marketingUrl", "appStoreVersionLocalizations"),
    "promotional_text": ("app_store_version", "promotionalText", "appStoreVersionLocalizations"),
    "support_url": ("app_store_version", "supportUrl", "appStoreVersionLocalizations"),
    "release_notes": ("app_store_version", "whatsNew", "appStoreVersionLocalizations"),
}
LIMIT_BY_FIELD = {
    "name": LIMITS["name"],
    "subtitle": LIMITS["subtitle"],
    "keywords": LIMITS["keywords"],
    "promotional_text": LIMITS["promotional_text"],
    "description": LIMITS["description"],
}


def _read_local(root: Path, locale: str, field: str) -> str | None:
    path = root / "fastlane" / "metadata" / locale / f"{field}.txt"
    if not path.exists():
        return None
    value = path.read_text(encoding="utf-8").strip()
    return value if value else None


def plan_remote_metadata_push(
    snapshot: dict[str, Any],
    *,
    root: str | Path,
) -> dict[str, Any]:
    workspace_root = Path(root).expanduser().resolve()
    ids = snapshot.get("localization_ids") or {}
    actions: list[dict[str, Any]] = []
    skipped: list[dict[str, str]] = []
    for locale, remote_fields in snapshot["locales"].items():
        for local_field, (surface, api_field, resource_type) in LOCAL_TO_API.items():
            local_value = _read_local(workspace_root, locale, local_field)
            if local_value is None:
                continue
            limit = LIMIT_BY_FIELD.get(local_field)
            if limit is not None and len(local_value) > limit:
                raise AscError(
                    f"{locale}/{local_field} is {len(local_value)} characters; limit is {limit}"
                )
            remote_value = str(remote_fields.get(local_field) or "").strip()
            if local_value == remote_value:
                continue
            localization_id = str((ids.get(surface) or {}).get(locale) or "")
            if not localization_id:
                skipped.append(
                    {
                        "locale": locale,
                        "field": local_field,
                        "reason": f"no existing {resource_type} resource for this locale",
                    }
                )
                continue
            actions.append(
                {
                    "surface": surface,
                    "resource_type": resource_type,
                    "id": localization_id,
                    "locale": locale,
                    "field": local_field,
                    "api_field": api_field,
                    "before": remote_value or None,
                    "after": local_value,
                }
            )
    metadata_root = workspace_root / "fastlane" / "metadata"
    if metadata_root.is_dir():
        remote_locales = set(snapshot["locales"])
        for locale_dir in sorted(path for path in metadata_root.iterdir() if path.is_dir()):
            if locale_dir.name in remote_locales:
                continue
            for local_field in LOCAL_TO_API:
                if _read_local(workspace_root, locale_dir.name, local_field) is not None:
                    skipped.append(
                        {
                            "locale": locale_dir.name,
                            "field": local_field,
                            "reason": "locale is not present in the selected remote snapshot",
                        }
                    )
    return {
        "app_id": snapshot["app_id"],
        "app_info": snapshot["app_info"],
        "version": snapshot["version"],
        "actions": actions,
        "skipped": skipped,
        "summary": {"changes": len(actions), "skipped": len(skipped)},
        "note": "Dry run only until --apply is explicit. Only existing localization resources are updated.",
    }


def apply_remote_metadata_plan(
    client: AscClient,
    plan: dict[str, Any],
) -> dict[str, Any]:
    responses: list[dict[str, Any]] = []
    error: str | None = None
    for action in plan["actions"]:
        path = f"/v1/{action['resource_type']}/{action['id']}"
        body = {
            "data": {
                "type": action["resource_type"],
                "id": action["id"],
                "attributes": {action["api_field"]: action["after"]},
            }
        }
        try:
            response = client.request("PATCH", path, body)
            responses.append(
                {
                    "locale": action["locale"],
                    "field": action["field"],
                    "response": response,
                }
            )
        except AscError as exc:
            error = str(exc)
            break
    return {"ok": error is None, "error": error, "responses": responses}


def verify_remote_metadata_push(
    client: AscClient,
    plan: dict[str, Any],
) -> dict[str, Any]:
    fresh = fetch_remote_metadata(
        client,
        app_id=plan["app_id"],
        version_id=plan["version"]["id"],
        app_info_id=plan["app_info"]["id"],
    )
    mismatches: list[dict[str, Any]] = []
    for action in plan["actions"]:
        actual = fresh["locales"].get(action["locale"], {}).get(action["field"])
        if str(actual or "").strip() != str(action["after"]).strip():
            mismatches.append(
                {
                    "locale": action["locale"],
                    "field": action["field"],
                    "expected": action["after"],
                    "actual": actual,
                }
            )
    return {
        "verified": not mismatches,
        "mismatches": mismatches,
        "remote_metadata": fresh,
    }


def write_push_result(
    result: dict[str, Any],
    *,
    root: str | Path,
) -> Path:
    workspace_root = Path(root).expanduser().resolve()
    directory = workspace_root / ".ergo-aso" / "remote"
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{result['app_id']}-push-latest.json"
    path.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path

