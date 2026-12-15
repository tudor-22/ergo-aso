from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any, Callable


class RenderError(RuntimeError):
    pass


FIT_RE = re.compile(
    r"^\s+(?P<locale>.+)/(?P<device>[^/]+)_(?P<shot>\d+): "
    r"(?P<size>\d+)px · (?P<lines>\d+) lines"
    r"(?:\s+\(shrunk from (?P<base>\d+)\))?\s*$"
)


def renderer_root() -> Path:
    return Path(__file__).resolve().parents[1] / "renderer"


def load_renderer_config(path: str | Path | None = None) -> dict[str, Any]:
    config_path = Path(path) if path else renderer_root() / "config.json"
    try:
        config = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RenderError(f"could not read renderer config {config_path}: {exc}") from exc
    if not isinstance(config, dict) or not isinstance(config.get("devices"), dict):
        raise RenderError(f"{config_path} is missing a devices object")
    return config


def png_dimensions(path: str | Path) -> tuple[int, int]:
    png_path = Path(path)
    try:
        with png_path.open("rb") as handle:
            header = handle.read(24)
    except OSError as exc:
        raise RenderError(f"could not read PNG {png_path}: {exc}") from exc
    if len(header) < 24 or header[:8] != b"\x89PNG\r\n\x1a\n" or header[12:16] != b"IHDR":
        raise RenderError(f"{png_path} is not a valid PNG with an IHDR header")
    return int.from_bytes(header[16:20], "big"), int.from_bytes(header[20:24], "big")


def validate_render_inputs(
    project_dir: str | Path,
    *,
    device: str | None = None,
    locale: str | None = None,
    config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    root = Path(project_dir).expanduser().resolve()
    config = config or load_renderer_config()
    headings_path = root / "headings.json"
    app_path = root / "app.json"
    try:
        headings = json.loads(headings_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RenderError(f"could not read headings.json: {exc}") from exc
    if not isinstance(headings, dict) or not headings:
        raise RenderError("headings.json must be a non-empty locale-to-array object")
    for locale_name, values in headings.items():
        if not isinstance(values, list) or not all(isinstance(value, str) for value in values):
            raise RenderError(f"headings.json locale {locale_name} must contain an array of strings")
    try:
        app = json.loads(app_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RenderError(f"could not read app.json: {exc}") from exc
    colors = app.get("colors") if isinstance(app, dict) else None
    if not isinstance(colors, dict) or not colors.get("odd") or not colors.get("even"):
        raise RenderError("app.json must define colors.odd and colors.even")
    selected_locales = [locale] if locale else list(headings)
    missing_locales = [value for value in selected_locales if value not in headings]
    if missing_locales:
        raise RenderError(f"selected locale(s) missing from headings.json: {', '.join(missing_locales)}")
    selected_devices = [device] if device else list(config["devices"])
    unknown_devices = [value for value in selected_devices if value not in config["devices"]]
    if unknown_devices:
        raise RenderError(f"unknown renderer device(s): {', '.join(unknown_devices)}")
    devices: dict[str, dict[str, Any]] = {}
    for name in selected_devices:
        spec = config["devices"][name]
        backgrounds = []
        index = 1
        while (root / f"{name}_{index}.png").exists():
            path = root / f"{name}_{index}.png"
            width, height = png_dimensions(path)
            if (width, height) != (int(spec["width"]), int(spec["height"])):
                raise RenderError(
                    f"{path.name} is {width}×{height}; renderer expects "
                    f"{spec['width']}×{spec['height']}"
                )
            backgrounds.append(str(path))
            index += 1
        if not backgrounds:
            continue
        extra = sorted(root.glob(f"{name}_*.png"))
        unexpected = [
            str(path)
            for path in extra
            if path.name not in {Path(value).name for value in backgrounds}
        ]
        if unexpected:
            raise RenderError(
                f"non-contiguous {name} backgrounds would be silently skipped: "
                + ", ".join(Path(value).name for value in unexpected)
            )
        devices[name] = {"count": len(backgrounds), "backgrounds": backgrounds}
    if not devices:
        raise RenderError("no background PNGs match the selected device(s)")
    max_count = max(spec["count"] for spec in devices.values())
    locale_lengths = {}
    for value in selected_locales:
        count = len(headings[value])
        locale_lengths[value] = count
        if count < max_count:
            raise RenderError(
                f"{value} has {count} headings but {max_count} are needed for the selected backgrounds"
            )
    warnings = [
        f"{value} has {count} headings but only {max_count} will be rendered"
        for value, count in locale_lengths.items()
        if count > max_count
    ]
    return {
        "project_dir": str(root),
        "devices": devices,
        "locales": selected_locales,
        "headings_count": max_count,
        "warnings": warnings,
    }


def parse_fit_log(output: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for line in output.splitlines():
        match = FIT_RE.match(line)
        if not match:
            continue
        base = int(match.group("base")) if match.group("base") else None
        size = int(match.group("size"))
        rows.append(
            {
                "locale": match.group("locale"),
                "device": match.group("device"),
                "shot": int(match.group("shot")),
                "size_px": size,
                "lines": int(match.group("lines")),
                "base_size_px": base,
                "shrunk": base is not None and size < base,
            }
        )
    return rows


def run_screenshot_render(
    project_dir: str | Path,
    *,
    device: str | None = None,
    locale: str | None = None,
    timeout: float = 300.0,
    fail_on_shrink: bool = False,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    node_binary: str | None = None,
) -> dict[str, Any]:
    validation = validate_render_inputs(project_dir, device=device, locale=locale)
    node = node_binary or shutil.which("node")
    if not node:
        raise RenderError("node is not installed or not on PATH")
    script = renderer_root() / "render.js"
    if not script.exists():
        raise RenderError(f"renderer script not found at {script}")
    command = [node, str(script), str(Path(project_dir).expanduser().resolve())]
    if device:
        command.append(device)
    if locale:
        if not device:
            command.append("")
        command.append(locale)
    try:
        process = runner(
            command,
            cwd=str(renderer_root()),
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RenderError(f"screenshot renderer could not run: {exc}") from exc
    fit = parse_fit_log(process.stdout or "")
    shrunk = [row for row in fit if row["shrunk"]]
    ok = process.returncode == 0 and not (fail_on_shrink and shrunk)
    return {
        "ok": ok,
        "returncode": process.returncode,
        "stdout": process.stdout,
        "stderr": process.stderr,
        "validation": validation,
        "fit": fit,
        "shrunk": shrunk,
        "warnings": list(validation["warnings"])
        + [
            f"{row['locale']}/{row['device']}_{row['shot']} shrunk from "
            f"{row['base_size_px']}px to {row['size_px']}px"
            for row in shrunk
        ],
    }

