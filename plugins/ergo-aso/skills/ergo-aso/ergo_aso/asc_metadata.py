from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .asc_api import AscClient, AscError


INFO_FIELDS = {
    "name": "name.txt",
    "subtitle": "subtitle.txt",
    "privacyPolicyUrl": "privacy_url.txt",
}
VERSION_FIELDS = {
    "description": "description.txt",
    "keywords": "keywords.txt",
    "marketingUrl": "marketing_url.txt",
    "promotionalText": "promotional_text.txt",
    "supportUrl": "support_url.txt",
    "whatsNew": "release_notes.txt",
}


def _parse_created(value: Any) -> str:
    return str(value or "")


def fetch_remote_metadata(
    client: AscClient,
    *,
    app_id: str,
    platform: str = "IOS",
    version_id: str | None = None,
    version_string: str | None = None,
    app_info_id: str | None = None,
) -> dict[str, Any]:
    infos = client.get_all(f"/v1/apps/{app_id}/appInfos?limit=20").get("data") or []
    if not infos:
        raise AscError(f"App Store Connect returned no appInfos for app {app_id}")
    if app_info_id:
        selected_info = next((item for item in infos if str(item.get("id")) == str(app_info_id)), None)
        if selected_info is None:
            raise AscError(f"appInfo {app_info_id} was not returned for app {app_id}")
    else:
        selected_info = next(
            (item for item in infos if (item.get("attributes") or {}).get("state") == "PRE_RELEASE"),
            infos[0],
        )
    info_id = str(selected_info["id"])
    info_rows = client.get_all(
        f"/v1/appInfos/{info_id}/appInfoLocalizations?limit=200"
    ).get("data") or []

    if version_id:
        version_response = client.request("GET", f"/v1/appStoreVersions/{version_id}")
        selected_version = version_response.get("data")
        if not isinstance(selected_version, dict):
            raise AscError(f"App Store version {version_id} was not returned")
    else:
        versions = client.get_all(f"/v1/apps/{app_id}/appStoreVersions?limit=200").get("data") or []
        candidates = [
            item
            for item in versions
            if (item.get("attributes") or {}).get("platform") in {platform, None}
        ]
        if version_string:
            candidates = [
                item
                for item in candidates
                if str((item.get("attributes") or {}).get("versionString")) == str(version_string)
            ]
        if not candidates:
            raise AscError(
                f"no App Store version matched platform={platform}"
                + (f", version={version_string}" if version_string else "")
            )
        candidates.sort(
            key=lambda item: _parse_created((item.get("attributes") or {}).get("createdDate")),
            reverse=True,
        )
        selected_version = candidates[0]
    selected_version_id = str(selected_version["id"])
    version_rows = client.get_all(
        f"/v1/appStoreVersions/{selected_version_id}/appStoreVersionLocalizations?limit=200"
    ).get("data") or []

    locales: dict[str, dict[str, str]] = {}
    info_localization_ids: dict[str, str] = {}
    version_localization_ids: dict[str, str] = {}
    for row in info_rows:
        attributes = row.get("attributes") or {}
        locale = str(attributes.get("locale") or "").strip()
        if not locale:
            continue
        info_localization_ids[locale] = str(row.get("id") or "")
        target = locales.setdefault(locale, {})
        for api_field, filename in INFO_FIELDS.items():
            value = attributes.get(api_field)
            if isinstance(value, str) and value.strip():
                target[filename.removesuffix(".txt")] = value
    for row in version_rows:
        attributes = row.get("attributes") or {}
        locale = str(attributes.get("locale") or "").strip()
        if not locale:
            continue
        version_localization_ids[locale] = str(row.get("id") or "")
        target = locales.setdefault(locale, {})
        for api_field, filename in VERSION_FIELDS.items():
            value = attributes.get(api_field)
            if isinstance(value, str) and value.strip():
                target[filename.removesuffix(".txt")] = value
    return {
        "app_id": str(app_id),
        "app_info": {
            "id": info_id,
            "state": (selected_info.get("attributes") or {}).get("state"),
        },
        "version": {
            "id": selected_version_id,
            "version_string": (selected_version.get("attributes") or {}).get("versionString"),
            "platform": (selected_version.get("attributes") or {}).get("platform"),
            "state": (selected_version.get("attributes") or {}).get("appStoreState")
            or (selected_version.get("attributes") or {}).get("state"),
        },
        "locales": {locale: locales[locale] for locale in sorted(locales)},
        "localization_ids": {
            "app_info": info_localization_ids,
            "app_store_version": version_localization_ids,
        },
    }


def write_remote_metadata(
    snapshot: dict[str, Any],
    *,
    root: str | Path,
    write: bool = False,
    force: bool = False,
) -> dict[str, Any]:
    workspace_root = Path(root).expanduser().resolve()
    metadata_root = workspace_root / "fastlane" / "metadata"
    planned: list[tuple[Path, str]] = []
    for locale, fields in snapshot["locales"].items():
        for field, value in fields.items():
            path = metadata_root / locale / f"{field}.txt"
            planned.append((path, value.strip() + "\n"))
    conflicts = [
        path
        for path, content in planned
        if path.exists() and path.read_text(encoding="utf-8") != content
    ]
    result: dict[str, Any] = {
        "locale_count": len(snapshot["locales"]),
        "file_count": len(planned),
        "would_change": [str(path.relative_to(workspace_root)) for path in conflicts],
        "written": [],
        "backup": None,
    }
    if not write:
        result["dry_run"] = True
        return result
    if conflicts and not force:
        raise FileExistsError(
            "refusing to replace different local metadata without --force: "
            + ", ".join(str(path.relative_to(workspace_root)) for path in conflicts[:10])
        )
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup_root = workspace_root / ".ergo-aso" / "backups" / "remote-metadata" / timestamp
    changed_existing = [path for path in conflicts if path.exists()]
    for path in changed_existing:
        backup = backup_root / path.relative_to(workspace_root)
        backup.parent.mkdir(parents=True, exist_ok=True)
        backup.write_bytes(path.read_bytes())
    written: list[str] = []
    for path, content in planned:
        if path.exists() and path.read_text(encoding="utf-8") == content:
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(f".{path.name}.tmp-{os.getpid()}")
        temporary.write_text(content, encoding="utf-8")
        os.replace(temporary, path)
        written.append(str(path.relative_to(workspace_root)))
    manifest_root = workspace_root / ".ergo-aso" / "remote"
    manifest_root.mkdir(parents=True, exist_ok=True)
    manifest = manifest_root / f"{snapshot['app_id']}-latest.json"
    manifest.write_text(
        json.dumps({"snapshot": snapshot, "write": {**result, "written": written}}, indent=2, ensure_ascii=False)
        + "\n",
        encoding="utf-8",
    )
    result.update(
        {
            "dry_run": False,
            "written": written,
            "backup": str(backup_root) if changed_existing else None,
            "manifest": str(manifest),
        }
    )
    return result

