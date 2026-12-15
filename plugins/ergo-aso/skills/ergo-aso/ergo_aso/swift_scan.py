from __future__ import annotations

import re
from pathlib import Path
from typing import Any


EXCLUDED_DIRS = {".git", ".build", ".ergo-aso", "Pods", "Carthage", "DerivedData", "node_modules"}
DIRECT_PATTERNS = [
    ("Text", re.compile(r'\bText\(\s*"((?:[^"\\]|\\.)*)"\s*[,)]')),
    ("Button", re.compile(r'\bButton\(\s*"((?:[^"\\]|\\.)*)"\s*[,)]')),
    ("Label", re.compile(r'\bLabel\(\s*"((?:[^"\\]|\\.)*)"\s*,')),
    ("TextField", re.compile(r'\bTextField\(\s*"((?:[^"\\]|\\.)*)"\s*,')),
    ("SecureField", re.compile(r'\bSecureField\(\s*"((?:[^"\\]|\\.)*)"\s*,')),
    ("Toggle", re.compile(r'\bToggle\(\s*"((?:[^"\\]|\\.)*)"\s*,')),
    ("LocalizedStringKey", re.compile(r'\bLocalizedStringKey\(\s*"((?:[^"\\]|\\.)*)"\s*\)')),
    ("navigationTitle", re.compile(r'\.navigationTitle\(\s*"((?:[^"\\]|\\.)*)"\s*\)')),
    ("navigationBarTitle", re.compile(r'\.navigationBarTitle\(\s*"((?:[^"\\]|\\.)*)"\s*[,)]')),
    ("alert", re.compile(r'\.alert\(\s*"((?:[^"\\]|\\.)*)"\s*[,)]')),
    ("confirmationDialog", re.compile(r'\.confirmationDialog\(\s*"((?:[^"\\]|\\.)*)"\s*[,)]')),
    ("accessibilityLabel", re.compile(r'\.accessibilityLabel\(\s*"((?:[^"\\]|\\.)*)"\s*\)')),
]


def _decode_swift(value: str) -> str:
    def replace_unicode(match: re.Match[str]) -> str:
        return chr(int(match.group(1), 16))

    value = re.sub(r"\\u\{([0-9A-Fa-f]+)\}", replace_unicode, value)
    replacements = {"n": "\n", "r": "\r", "t": "\t", '"': '"', "\\": "\\", "'": "'"}
    return re.sub(r"\\(.)", lambda match: replacements.get(match.group(1), match.group(0)), value)


def scan_swift_file(path: str | Path) -> list[dict[str, Any]]:
    swift_path = Path(path).expanduser().resolve()
    try:
        lines = swift_path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return []
    findings: list[dict[str, Any]] = []
    in_block_comment = False
    for line_number, line in enumerate(lines, start=1):
        stripped = line.strip()
        if in_block_comment:
            if "*/" in stripped:
                in_block_comment = False
            continue
        if stripped.startswith("/*"):
            if "*/" not in stripped[2:]:
                in_block_comment = True
            continue
        if stripped.startswith("//"):
            continue
        for api, pattern in DIRECT_PATTERNS:
            for match in pattern.finditer(line):
                # Ignore obvious commented suffixes after the match.
                before = line[: match.start()]
                if "//" in before and before.rfind("//") > before.rfind('"'):
                    continue
                raw = match.group(1)
                interpolated = "\\(" in raw
                text = raw if interpolated else _decode_swift(raw)
                if not text.strip():
                    continue
                findings.append(
                    {
                        "path": str(swift_path),
                        "line": line_number,
                        "column": match.start() + 1,
                        "api": api,
                        "text": text,
                        "raw": raw,
                        "interpolated": interpolated,
                        "requires_manual_format_conversion": interpolated,
                    }
                )
    return findings


def scan_swift_tree(root: str | Path) -> dict[str, Any]:
    workspace = Path(root).expanduser().resolve()
    files: list[Path] = []
    if workspace.is_file() and workspace.suffix == ".swift":
        files = [workspace]
    elif workspace.is_dir():
        for path in workspace.rglob("*.swift"):
            if not any(part in EXCLUDED_DIRS for part in path.relative_to(workspace).parts):
                files.append(path)
    else:
        raise ValueError(f"{workspace} is not a .swift file or project directory")
    findings: list[dict[str, Any]] = []
    for path in sorted(files):
        for finding in scan_swift_file(path):
            try:
                finding["relative_path"] = str(path.relative_to(workspace))
            except ValueError:
                finding["relative_path"] = path.name
            findings.append(finding)
    unique = sorted({item["text"] for item in findings if not item["interpolated"]})
    return {
        "root": str(workspace),
        "summary": {
            "swift_files": len(files),
            "findings": len(findings),
            "translatable_literals": sum(not item["interpolated"] for item in findings),
            "interpolated_manual": sum(item["interpolated"] for item in findings),
            "unique_translatable_literals": len(unique),
        },
        "findings": findings,
        "unique_literals": unique,
        "limitations": (
            "Read-only conservative scan of common SwiftUI/UIKit call sites. "
            "It does not parse the full Swift AST and does not edit source."
        ),
    }

