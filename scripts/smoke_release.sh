#!/usr/bin/env bash
# Build and install Ergo ASO like an end user, then exercise the entry points.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TMP="$(mktemp -d "${TMPDIR:-/tmp}/ergo-smoke.XXXXXX")"
trap 'rm -rf "$TMP"' EXIT

mkdir -p "$TMP/source"
tar -C "$ROOT" \
  --exclude=.git \
  --exclude=build \
  --exclude=dist \
  --exclude=.ergo-aso \
  --exclude='*.egg-info' \
  -cf - . | tar -C "$TMP/source" -xf -
python3 -m pip wheel --quiet --no-deps --wheel-dir "$TMP/wheels" "$TMP/source"
WHEEL="$(find "$TMP/wheels" -maxdepth 1 -name 'ergo_aso-*.whl' -print -quit)"
[ -n "$WHEEL" ] || { echo "wheel was not built" >&2; exit 1; }

python3 -m venv "$TMP/venv"
"$TMP/venv/bin/python" -m pip install --quiet --no-deps "$WHEEL"

VERSION="$("$TMP/venv/bin/ergo-aso" --version)"
echo "installed command: $VERSION"

"$TMP/venv/bin/ergo-aso" demo "$TMP/demo" --json > "$TMP/demo.json"
"$TMP/venv/bin/python" - "$TMP/demo.json" "$TMP/demo" <<'PY'
import json
import pathlib
import sys

result = json.loads(pathlib.Path(sys.argv[1]).read_text())
root = pathlib.Path(sys.argv[2])
assert result["run_id"] == 1
assert result["preflight_status"] == "WARN"
assert (root / "ergo-aso-report.html").is_file()
assert (root / "GlowUp" / "Localizable.xcstrings").is_file()
assert (root / "iphone_1.png").is_file()
print("installed demo: OK")
PY

{
  printf '%s\n' '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18"}}'
  printf '%s\n' '{"jsonrpc":"2.0","method":"notifications/initialized"}'
  printf '%s\n' '{"jsonrpc":"2.0","id":2,"method":"tools/list"}'
} | "$TMP/venv/bin/ergo-aso" --dir "$TMP/demo" mcp serve > "$TMP/mcp.jsonl"

"$TMP/venv/bin/python" - "$TMP/mcp.jsonl" <<'PY'
import json
import pathlib
import sys

rows = [json.loads(line) for line in pathlib.Path(sys.argv[1]).read_text().splitlines()]
assert rows[0]["result"]["protocolVersion"] == "2025-06-18"
assert rows[0]["result"]["serverInfo"]["name"] == "ergo-aso"
tools = {tool["name"] for tool in rows[1]["result"]["tools"]}
assert {"research_keywords", "run_preflight", "asc_push_metadata", "track_keyword_rankings"} <= tools
assert len(tools) >= 20
print(f"installed MCP: OK ({len(tools)} tools)")
PY

echo "release smoke test passed"

