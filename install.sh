#!/usr/bin/env bash
# Install the Ergo ASO skill for Codex.
#   ./install.sh                 -> ~/.agents/skills/ergo-aso   (user-level, all projects)
#   ./install.sh --project       -> ./.agents/skills/ergo-aso   (current directory only)
#   ./install.sh --dest <dir>    -> <dir>/ergo-aso              (custom skills directory)
#   ./install.sh --no-cli        -> install the skill without the ergo-aso command
#   ./install.sh --bin-dir <dir> -> put the ergo-aso command in a custom bin directory
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
SRC="$HERE/plugins/ergo-aso/skills/ergo-aso"
SKILLS_DIR="$HOME/.agents/skills"
BIN_DIR="$HOME/.local/bin"
INSTALL_CLI=1

while [ $# -gt 0 ]; do
  case "$1" in
    --project) SKILLS_DIR="$PWD/.agents/skills" ;;
    --dest)    shift; SKILLS_DIR="${1:?--dest needs a directory}" ;;
    --bin-dir) shift; BIN_DIR="${1:?--bin-dir needs a directory}" ;;
    --no-cli)  INSTALL_CLI=0 ;;
    -h|--help) sed -n '2,7p' "$0"; exit 0 ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
  shift
done

DEST="$SKILLS_DIR/ergo-aso"
[ -f "$SRC/SKILL.md" ] || { echo "can't find $SRC/SKILL.md — run this from a full clone" >&2; exit 1; }

mkdir -p "$SKILLS_DIR"
if [ -e "$DEST" ]; then
  # keep any renderer deps/fonts already fetched; replace everything else
  echo "Updating existing install at $DEST"
  find "$DEST" -mindepth 1 -maxdepth 1 ! -name renderer -exec rm -rf {} +
  mkdir -p "$DEST/renderer"
  (cd "$SRC/renderer" && find . -maxdepth 1 -type f -exec cp {} "$DEST/renderer/" \;)
  (cd "$SRC" && find . -mindepth 1 -maxdepth 1 ! -name renderer -exec cp -R {} "$DEST/" \;)
else
  cp -R "$SRC" "$DEST"
fi
chmod +x "$DEST/scripts/check_setup.sh" "$DEST/scripts/ergo-aso" "$DEST/renderer/fetch_fonts.sh" 2>/dev/null || true

echo "Installed Ergo ASO -> $DEST"
echo "Restart Codex (or start a new session), then say: \"do the ASO for my app\""
echo "Check prerequisites any time: $DEST/scripts/check_setup.sh"

if [ "$INSTALL_CLI" -eq 1 ]; then
  mkdir -p "$BIN_DIR"
  LAUNCHER="$BIN_DIR/ergo-aso"
  if [ -e "$LAUNCHER" ] && ! grep -q '# ergo-aso launcher' "$LAUNCHER" 2>/dev/null; then
    echo "Skipped CLI install: $LAUNCHER already exists and was not created by Ergo ASO" >&2
  else
    QUOTED_DEST="$(printf '%q' "$DEST")"
    TMP_LAUNCHER="$LAUNCHER.tmp.$$"
    {
      echo '#!/usr/bin/env bash'
      echo '# ergo-aso launcher'
      printf 'PYTHONPATH=%s${PYTHONPATH:+:$PYTHONPATH} exec python3 -m ergo_aso "$@"\n' "$QUOTED_DEST"
    } > "$TMP_LAUNCHER"
    chmod +x "$TMP_LAUNCHER"
    mv "$TMP_LAUNCHER" "$LAUNCHER"
    echo "Installed command -> $LAUNCHER"
    case ":$PATH:" in
      *":$BIN_DIR:"*) ;;
      *) echo "Add $BIN_DIR to PATH to run ergo-aso directly." ;;
    esac
  fi
fi
