# Ergo ASO 1.0 release audit

This audit maps the product objective—build an ASO tool that is broader and
safer than keyword-only dashboards and is ready to become the default local
workbench—to current repository evidence.

## Product requirements and evidence

| Requirement | Delivered capability | Evidence |
|---|---|---|
| First-party keyword evidence | Public Store signals, Apple Ads keyword suggestions, country/genre popularity insights, portable provider imports | `research.py`, `apple_ads.py`, `metrics.py`, tests for scoring/import/API contracts |
| Repeat rank tracking | Exact snapshot rechecks, SQLite history, carried provider metrics, rank/opportunity diff, dashboard trends | `tracking.py`, `store.py`, `dashboard.py`, tracking tests |
| Metadata strategy | Deterministic name/subtitle/keyword allocation, fit/repetition rules, current-listing coverage comparison | `planner.py`, planner tests |
| Listing localization | Preview-first batch translation, limits/protected atoms/numbers/line breaks, glossary, atomic writes/backups | `translation.py`, translation tests |
| In-app localization | String Catalog top-up with shipped-vocabulary anchors, backup/merge, existing-value integrity audit, hardcoded Swift UI scanner | `xcstrings.py`, `swift_scan.py`, tests |
| Screenshot pipeline | Heading localization, PNG/dimension/color validation, Playwright rendering, fit/shrink parsing | `headings.py`, `rendering.py`, tests |
| Worldwide pricing | Discrete-point plans for uniform, GNI, Big Mac, and Netflix ratios with deviation/skip reporting | `pricing.py`, pricing tests |
| Guarded remote work | Generated/imported probes: first-party pull, dry-run diff, explicit apply, fresh read-back, mismatch reporting | `asc_api.py`, `asc_metadata.py`, `asc_push.py`, tests |
| Release readiness | One read-only preflight spanning research, metadata, locales, screenshots/rendering, String Catalog integrity, Swift scan, manual App Review steps | `preflight.py`, preflight tests |
| Usability/distribution | Installer, console command, offline demo, self-contained site/dashboard, comprehensive docs, MCP server | `install.sh`, `bin/ergo-aso`, `site/`, `docs/`, MCP tests, smoke test |

## Safety invariants

- Public signals are labeled `public-signals`, never measured popularity.
- Measured/provider data retains source names and timestamps.
- Local writes preview by default, preserve existing values unless explicit,
  back up changed files, and use atomic replacement.
- Remote mutations are dry-run without explicit apply.
- Read-back paths are validated before writes; fresh remote state verifies
  intended fields; mismatches are reported.
- Credentials/private keys/tokens are excluded from output and error text.
- Local reports/dashboards use no external runtime assets; the dashboard CSP
  forbids connections.

## Verification commands

```bash
PYTHONPATH=plugins/ergo-aso/skills/ergo-aso \
  python3 -m unittest discover -s tests -v

bash scripts/smoke_release.sh

python3 -m pip wheel --no-deps --wheel-dir /tmp/ergo-wheel .
```

Current result: **131 automated tests passing**, installed-wheel smoke passing
with the offline demo and 21-tool MCP handshake, and a clean SPDX
`Apache-2.0` wheel build.

## Explicit boundaries

- Live authenticated App Store Connect, Apple Ads, and paid translation calls
  require user credentials and were contract-tested with injected transports,
  not exercised against a production account in this workspace.
- String Catalog plural/device variations are intentionally skipped rather
  than risk corrupting category structures.
- Pricing output is a reviewed plan; applying prices remains a controlled
  App Store Connect action with product-specific read-back.
- Manual App Review/account steps remain explicit in preflight.
- Market adoption is not measurable from repository state; 1.0 establishes
  product capability, onboarding, safety, and distribution readiness.

