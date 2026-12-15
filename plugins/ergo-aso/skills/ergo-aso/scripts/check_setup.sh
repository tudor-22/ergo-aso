#!/usr/bin/env bash
# Ergo ASO setup check. Prints one PASS/WARN/FAIL line per prerequisite and a
# fix command for anything missing. Never prints key material.
set -uo pipefail

CFG_DIR="$HOME/.ergo-aso"
CFG="$CFG_DIR/config.json"
FAILS=0

pass() { echo "  PASS  $1"; }
warn() { echo "  WARN  $1"; }
fail() { echo "  FAIL  $1"; FAILS=$((FAILS+1)); }

json() { # $1 = jq-ish dotted path, best-effort with python3
  python3 -c "
import json,sys
try:
    cfg = json.load(open('$CFG'))
    v = cfg
    for k in '$1'.split('.'):
        v = v.get(k, None) if isinstance(v, dict) else None
    print(v if v is not None else '')
except Exception:
    print('')
" 2>/dev/null
}

echo "ergo-aso setup check"
echo

# ── config file ──────────────────────────────────────────────────────────────
if [ -f "$CFG" ]; then
  pass "config exists ($CFG)"
  perms=$(stat -f "%Lp" "$CFG" 2>/dev/null || stat -c "%a" "$CFG" 2>/dev/null)
  [ "$perms" = "600" ] && pass "config permissions 600" || warn "config permissions are $perms — run: chmod 600 $CFG"
else
  fail "no config at $CFG — run the setup wizard (Phase 0 in SKILL.md)"
fi

# ── App Store Connect key ────────────────────────────────────────────────────
KEY_ID="${ASC_KEY_ID:-$(json asc.key_id)}"
ISSUER_ID="${ASC_ISSUER_ID:-$(json asc.issuer_id)}"
P8="${ASC_P8:-$(json asc.p8_path)}"
P8="${P8:-$CFG_DIR/AuthKey.p8}"
P8="${P8/#\~/$HOME}"

[ -n "$KEY_ID" ]    && pass "ASC key id set"    || fail "ASC key id missing (asc.key_id in config)"
[ -n "$ISSUER_ID" ] && pass "ASC issuer id set" || fail "ASC issuer id missing (asc.issuer_id in config)"
if [ -f "$P8" ]; then
  pass "ASC private key present"
  perms=$(stat -f "%Lp" "$P8" 2>/dev/null || stat -c "%a" "$P8" 2>/dev/null)
  [ "$perms" = "600" ] && pass "private key permissions 600" || warn "private key permissions are $perms — run: chmod 600 $P8"
else
  fail "ASC private key not found at $P8"
fi

# live round-trip (only if everything present)
if [ -n "$KEY_ID" ] && [ -n "$ISSUER_ID" ] && [ -f "$P8" ] && command -v ruby >/dev/null; then
  code=$(ruby "$(dirname "$0")/asc.rb" GET '/v1/apps?limit=1' 2>/dev/null | head -1)
  case "$code" in
    "HTTP 200") pass "ASC API round-trip (HTTP 200)" ;;
    "HTTP 401") fail "ASC API auth rejected (HTTP 401) — key id / issuer id / p8 don't match" ;;
    *)          warn "ASC API round-trip inconclusive ($code)" ;;
  esac
fi

# ── translation engine ───────────────────────────────────────────────────────
ENGINE="$(json translation.engine)"
case "$ENGINE" in
  codex|subagents)
    pass "translation engine: Codex (no external API needed)" ;;
  deepseek|openai)
    KEY_PATH="$(json translation.api_key_path)"; KEY_PATH="${KEY_PATH/#\~/$HOME}"
    ENV_KEY=""
    if [ "$ENGINE" = "deepseek" ]; then
      ENV_KEY="${DEEPSEEK_API_KEY:-${ERGO_TRANSLATION_API_KEY:-}}"
    else
      ENV_KEY="${OPENAI_API_KEY:-${ERGO_TRANSLATION_API_KEY:-}}"
    fi
    if [ -n "$ENV_KEY" ] || { [ -n "$KEY_PATH" ] && [ -s "$KEY_PATH" ]; }; then
      pass "translation engine: $ENGINE (authentication available)"
      if [ "$ENGINE" = "deepseek" ]; then
        # a valid key on an empty account fails every call with HTTP 402 —
        # check the balance BEFORE a long run, not during one
        if [ -n "$ENV_KEY" ]; then CHECK_KEY="$ENV_KEY"; else CHECK_KEY="$(cat "$KEY_PATH")"; fi
        bal=$(curl -s -m 10 -H "Authorization: Bearer $CHECK_KEY" https://api.deepseek.com/user/balance 2>/dev/null)
        if echo "$bal" | grep -q '"is_available":true'; then
          pass "DeepSeek balance available"
        elif [ -n "$bal" ]; then
          fail "DeepSeek account has no available balance — top up before running a cascade"
        else
          warn "could not reach DeepSeek balance endpoint (offline?)"
        fi
      fi
    else
      fail "translation engine is $ENGINE but no key file or provider environment key is available"
    fi ;;
  "")
    fail "no translation engine chosen (translation.engine) — run the setup wizard" ;;
  *)
    warn "unknown translation engine '$ENGINE'" ;;
esac

# ── optional first-party Apple Ads connector ─────────────────────────────────
ADS_CLIENT="${APPLE_ADS_CLIENT_ID:-$(json apple_ads.client_id)}"
ADS_TEAM="${APPLE_ADS_TEAM_ID:-$(json apple_ads.team_id)}"
ADS_KEY_ID="${APPLE_ADS_KEY_ID:-$(json apple_ads.key_id)}"
ADS_ACCOUNT="${APPLE_ADS_AD_ACCOUNT_ID:-$(json apple_ads.ad_account_id)}"
ADS_P8="${APPLE_ADS_PRIVATE_KEY_PATH:-$(json apple_ads.private_key_path)}"
if [ -n "$ADS_CLIENT$ADS_TEAM$ADS_KEY_ID$ADS_ACCOUNT$ADS_P8" ]; then
  if [ -n "$ADS_CLIENT" ] && [ -n "$ADS_TEAM" ] && [ -n "$ADS_KEY_ID" ] && [ -n "$ADS_P8" ]; then
    pass "Apple Ads API identifiers configured"
  else
    warn "Apple Ads setup is partial — finish with: ergo-aso ads configure ..."
  fi
  if [ -n "$ADS_ACCOUNT" ]; then
    pass "Apple Ads ad account configured"
  else
    warn "Apple Ads ad account not selected — run: ergo-aso ads accounts"
  fi
  ADS_P8="${ADS_P8/#\~/$HOME}"
  if [ -n "$ADS_P8" ] && [ -f "$ADS_P8" ]; then
    pass "Apple Ads private key present"
    perms=$(stat -f "%Lp" "$ADS_P8" 2>/dev/null || stat -c "%a" "$ADS_P8" 2>/dev/null)
    [ "$perms" = "600" ] && pass "Apple Ads private key permissions 600" || warn "Apple Ads private key permissions are $perms — run: chmod 600 $ADS_P8"
  elif [ -n "$ADS_P8" ]; then
    warn "Apple Ads private key not found at $ADS_P8"
  fi
fi

# ── toolchain ────────────────────────────────────────────────────────────────
command -v ruby >/dev/null && pass "ruby present" || fail "ruby missing (needed for the ASC API client)"
if command -v python3 >/dev/null; then
  py_version=$(python3 -c 'import sys; print(".".join(map(str, sys.version_info[:3])))' 2>/dev/null)
  if python3 -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)' 2>/dev/null; then
    pass "python3 $py_version present"
    SKILL_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
    engine_version=$(PYTHONPATH="$SKILL_ROOT" python3 -m ergo_aso --version 2>/dev/null || true)
    if [ -n "$engine_version" ]; then
      pass "$engine_version local research engine available"
    else
      fail "Ergo ASO's local engine cannot start — reinstall the skill or check Python errors"
    fi
  else
    fail "python3 $py_version is too old — Ergo ASO's local engine needs 3.10+"
  fi
else
  fail "python3 missing (needed for setup checks and Ergo's local ASO engine)"
fi
command -v openssl >/dev/null && pass "openssl present" || warn "openssl missing — needed only for the Apple Ads connector"

if command -v fastlane >/dev/null; then
  v=$(fastlane --version 2>/dev/null | grep -oE '[0-9]+\.[0-9]+\.[0-9]+' | tail -1)
  minor=$(echo "$v" | cut -d. -f2)
  major=$(echo "$v" | cut -d. -f1)
  if [ "${major:-0}" -gt 2 ] || { [ "${major:-0}" -eq 2 ] && [ "${minor:-0}" -ge 234 ]; }; then
    pass "fastlane $v (locale list is current)"
  else
    warn "fastlane $v is older than 2.234.0 — its App Store locale list is missing newer locales; brew upgrade fastlane"
  fi
else
  warn "fastlane not installed — needed for metadata/screenshot upload (brew install fastlane)"
fi

# ── screenshot renderer ──────────────────────────────────────────────────────
RENDERER="$(cd "$(dirname "$0")/../renderer" 2>/dev/null && pwd)"
if [ -n "$RENDERER" ]; then
  command -v node >/dev/null && pass "node present" || warn "node missing — needed only for screenshot rendering"
  [ -d "$RENDERER/node_modules/playwright" ] && pass "renderer deps installed" || warn "renderer deps missing — run: cd $RENDERER && npm install && npx playwright install chromium"
  n_fonts=$(ls "$RENDERER/fonts/"*.ttf 2>/dev/null | wc -l | tr -d ' ')
  [ "$n_fonts" -ge 18 ] && pass "renderer fonts fetched ($n_fonts files)" || warn "renderer fonts not fetched — run: $RENDERER/fetch_fonts.sh"
fi

echo
if [ "$FAILS" -eq 0 ]; then
  echo "setup OK"
else
  echo "$FAILS check(s) failed — fix the FAIL lines above before running the pipeline"
  exit 1
fi
