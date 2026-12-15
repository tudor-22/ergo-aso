<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)"
            srcset="assets/brand/ErgoASO-wordmark-white.svg">
    <img alt="Ergo ASO"
         src="assets/brand/ErgoASO-wordmark-black.svg"
         width="620">
  </picture>
</p>

<p align="center">
  <strong>Full-funnel App Store Optimization workbench.</strong><br>
  Local-first research, localization, rendering, pricing, preflight, and guarded remote sync.
</p>

<p align="center">
  <img src="https://img.shields.io/badge/version-2.0.1-blueviolet" alt="Version 2.0.1">
  <img src="https://img.shields.io/badge/license-Apache--2.0-blue" alt="Apache-2.0 license">
  <img src="https://img.shields.io/badge/python-3.10%2B-green" alt="Python 3.10+">
  <img src="https://img.shields.io/badge/MCP-21%20tools-176bd6" alt="21 MCP tools">
  <img src="https://img.shields.io/badge/tests-131%20passing-168463" alt="131 tests passing">
</p>

<p align="center">
  <strong>Works with OpenAI Codex · CLI · offline browser dashboard · MCP</strong><br>
  Public-signal research works without an account. Apple Ads and App Store Connect are optional.
</p>

<p align="center">
  <a href="#install">Install</a> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="#updates">Updates</a> ·
  <a href="#how-to-use-it">Usage</a> ·
  <a href="#command-reference">Commands</a> ·
  <a href="#safety-model">Safety</a> ·
  <a href="#mcp">MCP</a> ·
  <a href="#documentation">Documentation</a>
</p>

> **New in 2.0.1:** this release brings the project to the PrismMLX documentation
> standard—centered brand wordmarks, release badges, a complete update
> inventory, install/quick-start paths, task-oriented usage guides, command
> reference, safety model, compatibility notes, and linked documentation for
> every feature shipped through 1.0 and the 2.x distribution line.

Ergo ASO takes an iOS app from keyword discovery to a verified App Store
submission. It combines an open-source Python CLI, a Codex skill, a
self-contained HTML dashboard, and a local stdio MCP server around one project
workspace. Scores retain their provenance; local writes preview and back up;
remote mutations require explicit apply and fresh read-back verification.

## Highlights

### Complete workflow

| Surface | What Ergo ASO does | Primary command |
|---|---|---|
| Research | Public Apple Store evidence, Apple Ads suggestions/insights, provider imports, transparent scores | `ergo-aso research` |
| Tracking | Rechecks exact snapshot keywords and records local rank/opportunity history | `ergo-aso track` |
| Metadata | Allocates name, subtitle, and 100-character keyword field; compares current coverage | `ergo-aso plan --current` |
| Localization | Translates listing metadata, screenshot headings, and missing String Catalog values with validation | `ergo-aso translate`, `ergo-aso localize` |
| In-app QA | Audits existing String Catalogs and finds hardcoded Swift UI literals | `ergo-aso audit xcstrings`, `ergo-aso localize scan-swift` |
| Screenshots | Renders guarded Playwright headings and parses shrink warnings | `ergo-aso render screenshots` |
| Pricing | Builds reproducible territory price plans from discrete Store points and GNI/index ratios | `ergo-aso pricing plan` |
| App Store Connect | Pulls remote truth, dry-runs differences, explicitly pushes existing localizations, verifies fresh read-back | `ergo-aso asc` |
| Release readiness | Combines local audits, coverage, provenance, integrity, and manual steps | `ergo-aso preflight` |
| Agent access | Exposes 21 project tools over local stdio MCP | `ergo-aso mcp serve` |

### Evidence that stays honest

| Confidence | Meaning |
|---|---|
| `measured` | Both popularity and difficulty come from a measured provider |
| `mixed` | One measured dimension is present; the other remains public-signal evidence |
| `public-signals` | Apple autocomplete position, visible search results, ratings, and own rank only—not search volume |

Public signals are useful for discovery and triage, but are never relabeled as
Apple Ads popularity. First-party Apple Ads popularity enters through the
built-in OAuth connector; difficulty/relevance can come from another provider.

### Built for safe execution

- Preview is the default; `--write` or `--apply` is explicit.
- Changed local files are backed up before atomic replacement.
- Remote mutations include fresh read-back data and per-field mismatch checks.
- Private keys must be owner-only; tokens stay in process memory.
- The dashboard runs offline under a no-network Content Security Policy.

<a id="install"></a>
## Install

### Clone and install for Codex

```sh
git clone https://github.com/tudor-22/ergo-aso.git
cd ergo-aso
./install.sh
```

This installs:

- the Codex skill at `~/.agents/skills/ergo-aso`;
- the `ergo-aso` command at `~/.local/bin/ergo-aso`;
- a self-contained fallback launcher at the installed skill's
  `scripts/ergo-aso`.

Restart Codex or open a new session. If `~/.local/bin` is not on `PATH`, the
installer prints the path to add.

Other install targets:

```sh
./install.sh --project          # ./.agents/skills/ergo-aso + local command wrapper
./install.sh --dest ~/my-skills # custom skill directory
./install.sh --bin-dir ~/bin    # custom command directory
./install.sh --no-cli           # skill only
```

### Manual Python installation

Python 3.10 or newer is enough for the dependency-free core:

```sh
python3 -m venv .venv
.venv/bin/pip install .
.venv/bin/ergo-aso --version
```

The optional Playwright screenshot renderer needs Node, `npm`, Chromium, and
the one-time font download:

```sh
cd plugins/ergo-aso/skills/ergo-aso/renderer
npm install
npx playwright install chromium
./fetch_fonts.sh
```

### Codex plugin

The repository is also a Codex plugin marketplace. Add
`https://github.com/tudor-22/ergo-aso` as a marketplace in Codex plugin
settings, then enable **Ergo ASO**. The skill and portable CLI launcher live
inside the plugin bundle.

### Requirements by phase

| You want to use | Requirement |
|---|---|
| Research, scoring, planning, history, preflight, pricing plans | Python 3.10+ |
| Public App Store requests | Network access |
| Apple Ads Platform API | Apple Ads API user/account + OpenSSL |
| App Store Connect API | API key + OpenSSL |
| DeepSeek/OpenAI-compatible translation | Provider endpoint + key file/environment key |
| Screenshot rendering | Node + Playwright/Chromium + fonts |
| Full Codex workflow | Codex + installed skill |

<a id="quick-start"></a>
## Quick start

### 1. Explore everything offline—no credentials

```sh
ergo-aso demo ./ergo-aso-demo
```

The demo creates a synthetic workspace with:

- measured-style keyword fixtures and explicit `demo-fixture` provenance;
- English, German, and Spanish fastlane metadata;
- ordered screenshot headings and two valid 1284×2778 PNG backgrounds;
- a complete three-language `Localizable.xcstrings` catalog;
- discrete App Store price points and a GNI table;
- an offline `ergo-aso-report.html` dashboard;
- `preflight.md` and `preflight.json`.

Open the report:

```sh
open ergo-aso-demo/ergo-aso-report.html
```

The demo preflight intentionally reports `WARN` because rendered locale PNGs
have not been created yet. Every demo value is synthetic.

### 2. Initialize a real app workspace

```sh
ergo-aso init \
  --app-id 1234567890 \
  --brand "Glow Up" \
  --concept "calorie tracker, macro counter, food diary" \
  --country us \
  --seed "calorie tracker" \
  --seed "macro counter"
```

This creates `.ergo-aso/project.json` and local SQLite state. The directory
contains its own `.gitignore`, so workspace data stays out of Git.

### 3. Collect the free public baseline

```sh
ergo-aso research
ergo-aso report
ergo-aso dashboard
```

For multiple markets:

```sh
ergo-aso research --countries us,gb,de
```

Each Storefront gets a separate snapshot, score set, and history.

### 4. Add measured demand

With an Apple Ads API user:

```sh
ergo-aso ads keygen
ergo-aso ads configure \
  --client-id "SEARCHADS...." \
  --team-id "SEARCHADS...." \
  --key-id "...." \
  --private-key ~/.ergo-aso/apple-ads-private-key.pem
ergo-aso ads accounts
ergo-aso ads configure --ad-account-id 123456789
ergo-aso ads status
```

Import country-scoped Apple keyword suggestions:

```sh
ergo-aso ads suggest --app-id 1234567890 --country us \
  --term "calorie tracker" --term "macro counter"
```

Or discover top terms by Storefront and genre:

```sh
ergo-aso ads insights --country us --genre HEALTH_FITNESS --period month --limit 500
```

Any other provider can be imported as CSV, TSV, or JSON:

```sh
ergo-aso metrics import keyword-export.csv --source astro
```

### 5. Track exact keywords over time

```sh
ergo-aso track --country us
ergo-aso diff --through us
ergo-aso history "calorie tracker" --country us
```

`track` rechecks the exact snapshot terms, carries measured provider rows
forward, creates a new local history run, and records rank/opportunity moves.
The dashboard evidence drawer displays up to 20 observations per keyword.

<a id="updates"></a>
## Updates through 2.0.1

The table is the complete capability inventory. Exact release-by-release notes
are in [CHANGELOG.md](CHANGELOG.md).

| Version | Area | Update | How to use it |
|---|---|---|---|
| 0.1 | Codex skill | Initial six-phase ASO playbook, references, setup checker, screenshot renderer, ASC helper | Install and ask Codex: “do the ASO for my app” |
| 0.2 | Local engine | Added public research, three confidence labels, CSV/TSV/JSON imports, SQLite history, diffs, metadata planner, metadata audit, CLI installer | `research`, `metrics import`, `plan`, `audit metadata`, `history`, `diff` |
| 0.3 | Distribution | Added self-contained HTML dashboard, local stdio MCP server, multi-Storefront batches | `dashboard`, `mcp serve`, `research --countries us,gb` |
| 0.4 | Apple Ads | Added first-party OAuth connector, local P-256 key generation, account discovery, country-scoped keyword suggestions, phrase lookup | `ads keygen`, `ads configure`, `ads accounts`, `ads suggest`, `ads lookup` |
| 0.5 | Apple Ads discovery | Added country/genre search-term insights, monthly/weekly periods, custom UTC ranges, pagination | `ads insights --country us --genre HEALTH_FITNESS --period month` |
| 0.6 | Listing optimization | Added current-listing coverage comparison before writing | `plan --current`; add `--write` only after review |
| 0.7 | Metadata translation | Added executable DeepSeek/OpenAI-compatible translation, strict validation, glossary, concurrency, atomic writes | `translate --locale de-DE,fr-FR,ja`; add `--write` after preview |
| 0.8 | In-app localization | Added safe String Catalog top-ups, locale mapping, backup/atomic merge, non-stringUnit/variation skipping | `localize xcstrings MyApp --locale de,fr,ja` |
| 0.9 | Screenshot copy | Added ordered screenshot-heading translation with product/placeholder validation and replace controls | `localize headings headings.json --locale de-DE,fr-FR` |
| 0.10 | Release readiness | Added read-only workspace preflight and manual App Review checklist | `preflight --locale en-US,de-DE --output preflight.md` |
| 0.11 | Translation quality | Added shipped-vocabulary anchors for String Catalogs; line-break/duplicate metadata warnings; CI matrix | Automatic in `localize xcstrings`; use `audit metadata` |
| 0.12 | Pricing | Added uniform, GNI-band, Big Mac, and Netflix discrete price plans with deviation/skip reporting | `pricing plan --price-points points.csv --model gni --gni gni.csv --write` |
| 0.13 | Screenshot rendering | Added guarded Node/Playwright wrapper, PNG/dimension/color validation, fit-log parsing, shrink policy | `render screenshots MyApp --device iphone --locale de-DE` |
| 0.14 | Onboarding | Added credential-free synthetic demo workspace, dashboard, preflight, and MCP generator | `demo ./ergo-aso-demo` |
| 0.15 | ASC safety | Added guarded Python ASC client: local JWT signing, pagination, dry-run mutations, apply gate, read-back capture | `asc status`, `asc get`, `asc request … --apply --verify-path …` |
| 0.16 | Remote truth | Added remote appInfo/version localization pull with locale merge and safe local writes | `asc pull-metadata --app-id ID`; add `--write` for fastlane |
| 0.17 | Remote publishing | Added exact local/remote diff, existing-resource-only PATCH, fresh read-back verification, mismatch reporting | Dry-run `asc push-metadata`; execute with `--apply` |
| 0.18 | Catalog integrity | Added read-only existing String Catalog integrity audit and preflight integration | `audit xcstrings MyApp --json`; add `--strict` in CI |
| 0.19 | Rank tracking | Added exact-keyword tracking runs, metric carry-forward, rank_new/rank_lost states | `track --country us`; inspect with `diff`/`history` |
| 0.20 | Dashboard trends | Added local per-keyword opportunity/rank history strips in dashboard drawers | `dashboard`, then select a keyword |
| 0.21 | Project site | Added self-contained GitHub Pages landing page and deployment workflow | Open `site/index.html` or the published project site |
| 0.22 | Release trust | Added installed-wheel smoke test, contributor invariants, security policy | Run `bash scripts/smoke_release.sh`; read `CONTRIBUTING.md`, `SECURITY.md` |
| 0.23 | Documentation QA | Added version, command, MCP-count, site, and local-link consistency tests | `python3 -m unittest discover -s tests` |
| 0.24 | Swift bootstrap | Added conservative read-only Swift UI literal scan and preflight warning | `localize scan-swift MyApp --json` |
| 1.0 | Stable release | Completed product audit, release evidence map, stable CLI/skill/dashboard/MCP surface | See [release-audit.md](docs/release-audit.md) |
| 2.0.1 | Documentation/distribution | Rebuilt README in PrismMLX format, added brand wordmarks, complete feature/update/usage inventory, aligned version to 2.0.1 | Read this README; use the same CLI/MCP commands above |

<a id="how-to-use-it"></a>
## How to use it

### Research and reporting

```sh
ergo-aso research --seed "habit tracker" --candidate "routine planner" \
  --competitor-id 1438388363 --country us
ergo-aso report --format table
ergo-aso report --format json
ergo-aso report --format csv > keywords.csv
```

Useful data behavior:

- `--max-candidates` bounds request volume.
- `--result-limit` controls visible search depth.
- `--delay` keeps public request rate conservative.
- `report --run` selects an older snapshot.
- `report --country` selects a Storefront.
- `diff --from 3 --to 4` compares explicit runs.

### Metadata planning and auditing

```sh
ergo-aso plan --current --json
ergo-aso plan --write
ergo-aso audit metadata --source-locale en-US --json
```

`plan` applies 30/30/100 character limits, avoids repeated surface words, keeps
fit thresholds, and explains exclusions. `plan --current` reports the coverage
gain and terms that would be lost. `plan --write` refuses different existing
files unless `--force` is explicit.

### Listing translation

```sh
ergo-aso translate --locale de-DE,fr-FR,ja
ergo-aso translate --locale de-DE,fr-FR,ja --write
```

Configure provider settings in `~/.ergo-aso/config.json` or use
`--provider`, `--base-url`, `--model`, and `--key-file`. Translation validates
limits, URLs/emails/placeholders, numbers, product names, line breaks, Unicode,
and keyword syntax.

### Xcode String Catalogs

```sh
ergo-aso localize xcstrings MyApp --locale de,fr,ja
ergo-aso localize xcstrings MyApp --locale de,fr,ja --write
ergo-aso audit xcstrings MyApp --json
ergo-aso localize scan-swift MyApp --json
```

String Catalog top-ups preserve existing translations and complex
plural/device variations, use shipped translations as anchors, and back up
before atomic merge. The Swift scan is read-only and marks interpolation for
manual format conversion.

### Screenshot headings and rendering

```sh
ergo-aso localize headings headings.json --locale de-DE,fr-FR,ja
ergo-aso localize headings headings.json --locale de-DE,fr-FR,ja --write
ergo-aso render screenshots MyApp --device iphone --locale de-DE
ergo-aso render screenshots MyApp --fail-on-shrink --json
```

The renderer wrapper checks `headings.json`, `app.json`, contiguous PNG
numbering, PNG dimensions, and heading counts before starting Node.

### Worldwide pricing plans

```sh
ergo-aso pricing plan \
  --price-points price-points.csv \
  --model gni \
  --gni gni.csv \
  --write
```

Models: `uniform`, `gni`, `bigmac`, `netflix`. The command writes local JSON
and CSV review plans only; it never changes App Store Connect prices.

### App Store Connect sync

```sh
ergo-aso asc status
ergo-aso asc get '/v1/apps?limit=200' --all
ergo-aso asc pull-metadata --app-id 1234567890
ergo-aso asc push-metadata --app-id 1234567890
```

Write workflows are guarded:

- `asc pull-metadata --write` creates/updates local fastlane files with backup
  and overwrite protection;
- `asc push-metadata` is a dry-run diff by default and sends PATCH only with
  `--apply`;
- push updates existing localization resources only and automatically fetches
  fresh read-back state;
- missing read-back for generic `asc request` is explicitly marked unverified.

### Release preflight

```sh
ergo-aso preflight --country us --locale en-US,de-DE,fr-FR \
  --output preflight.md
ergo-aso preflight --locale en-US,de-DE --json --strict
```

Preflight checks provenance, metadata, selected locale coverage, listing
opportunities, screenshot headings/rendered output, String Catalog coverage
and integrity, hardcoded Swift UI literals, then lists manual App Review steps.

<a id="command-reference"></a>
## Command reference

| Command | Purpose |
|---|---|
| `ergo-aso demo [DIR]` | Generate complete offline synthetic workspace |
| `ergo-aso init` | Configure app ID, brand, concept, Storefront, seeds |
| `ergo-aso research` | Collect public Storefront evidence and score opportunities |
| `ergo-aso track` | Recheck exact snapshot keywords and append history |
| `ergo-aso report` | Print/export the latest or selected snapshot |
| `ergo-aso metrics import FILE` | Import measured provider CSV/TSV/JSON |
| `ergo-aso ads keygen/configure/accounts/status` | Configure and verify Apple Ads API |
| `ergo-aso ads suggest/lookup/insights` | Import Apple Ads popularity |
| `ergo-aso plan` | Allocate metadata; compare current listing; optionally write |
| `ergo-aso translate` | Preview/write validated listing translations |
| `ergo-aso localize xcstrings` | Top up Xcode String Catalogs |
| `ergo-aso localize headings` | Translate ordered screenshot headings |
| `ergo-aso localize scan-swift` | Read-only hardcoded Swift UI literal scan |
| `ergo-aso audit metadata` | Deterministic fastlane metadata audit |
| `ergo-aso audit xcstrings` | Existing String Catalog integrity audit |
| `ergo-aso render screenshots` | Validate inputs, render, parse fit/shrink data |
| `ergo-aso pricing plan` | Build local worldwide price plans |
| `ergo-aso preflight` | Full read-only release-readiness audit |
| `ergo-aso asc status/get/request` | Guarded App Store Connect API access |
| `ergo-aso asc pull-metadata` | Pull remote listing into local snapshot/fastlane |
| `ergo-aso asc push-metadata` | Diff, explicitly patch, and verify remote metadata |
| `ergo-aso history` | Show one keyword across snapshots |
| `ergo-aso diff` | Compare rank/opportunity changes between runs |
| `ergo-aso dashboard` | Generate self-contained HTML evidence report |
| `ergo-aso mcp serve` | Start local stdio MCP server |
| `ergo-aso doctor` | Check local prerequisites |

Global options: `--dir PROJECT`, `--db STATE`, `--config CONFIG`,
`--version`.

<a id="mcp"></a>
## MCP

Configure Codex or another stdio MCP client with absolute paths:

```toml
[mcp_servers.ergo-aso]
command = "/Users/you/.local/bin/ergo-aso"
args = ["--dir", "/absolute/path/to/your/ios-project", "mcp", "serve"]
```

The 21 tools share the project state and include:

- project summary, research, keyword opportunities, and history;
- CSV/TSV/JSON metrics and Apple Ads suggestion/insight imports;
- metadata planning, metadata translation, String Catalog top-up/audit, Swift
  scan, and screenshot-heading localization;
- screenshot rendering, pricing plans, repeat rank tracking, preflight, and
  demo generation;
- App Store Connect metadata pull and guarded push.

Writes default to preview. Mutations require explicit tool flags such as
`apply: true` or `write: true`. See [docs/mcp.md](docs/mcp.md).

<a id="safety-model"></a>
## Safety model

1. **Label evidence.** Public-signal scores never become measured popularity.
2. **Preview first.** File writers and remote mutators dry-run by default.
3. **Protect existing work.** Different files/resources are preserved unless
   replacement/apply is explicit.
4. **Back up local changes.** Changed metadata, headings, and catalogs are
   backed up under `.ergo-aso/backups/`.
5. **Write atomically.** Local replacement uses temporary siblings and rename.
6. **Verify remote changes.** Read-back paths are validated before writes;
   fresh GET state is compared with intended attributes.
7. **Protect credentials.** Private keys must be mode `600`; client secrets and
   tokens remain in process memory and are excluded from output.
8. **Keep reports offline.** HTML reports are self-contained; dashboard CSP
   uses `connect-src 'none'`.

Full policy: [SECURITY.md](SECURITY.md).

## Design

Ergo processes a release in six phases:

1. Collect candidates and evidence from public Apple endpoints, Apple Ads, or
   portable provider imports.
2. Score demand, winnability, and fit while retaining confidence/provenance.
3. Allocate metadata within Apple limits and compare current coverage.
4. Localize listing, screenshot, and app copy with deterministic validation.
5. Plan prices and render screenshots locally from explicit inputs.
6. Preflight the workspace, pull/diff/apply remote changes, and verify read-back.

One local SQLite workspace and filesystem state power the CLI, dashboard, MCP
server, and Codex skill.

## Compatibility

- **Python:** 3.10+; dependency-free core using the standard library.
- **Full workflow:** designed for macOS/iOS projects and Apple tooling.
- **Local core:** Python CLI, SQLite research, planning, pricing plans,
  localization, preflight, and MCP can run on Linux as well.
- **Signing:** OpenSSL command line is required for Apple Ads/App Store Connect
  ES256 JWTs.
- **Rendering:** Node 18+ with Playwright Chromium and downloaded OFL fonts.
- **No telemetry:** Ergo operates no hosted service or analytics endpoint.

## Verification

```sh
PYTHONPATH=plugins/ergo-aso/skills/ergo-aso \
  python3 -m unittest discover -s tests -v

bash scripts/smoke_release.sh

python3 -m pip wheel --no-deps --wheel-dir /tmp/ergo-wheel .
```

Current checks: **131 automated tests passing**, installed-wheel smoke test,
offline demo, 21-tool MCP handshake, documentation/link/version consistency,
and clean `Apache-2.0` wheel construction.

Live Apple Ads, App Store Connect, and paid translation requests require user
credentials and are contract-tested with injected transports in this
repository.

<a id="documentation"></a>
## Documentation

- [Offline demo](docs/demo.md)
- [Scoring methodology](docs/methodology.md)
- [Measured-data imports](docs/metrics-import.md)
- [Repeat rank tracking](docs/rank-tracking.md)
- [Apple Ads connector](docs/apple-ads.md)
- [Metadata translation](docs/translation.md)
- [Screenshot heading localization](docs/screenshot-headings.md)
- [Guarded screenshot rendering](docs/screenshot-rendering.md)
- [Xcode String Catalogs](docs/in-app-localization.md)
- [Swift hardcoded-copy scan](docs/swift-scan.md)
- [Worldwide pricing plans](docs/pricing-plans.md)
- [Preflight](docs/preflight.md)
- [App Store Connect API](docs/asc-api.md)
- [MCP guide](docs/mcp.md)
- [1.0 release audit](docs/release-audit.md)
- [Changelog](CHANGELOG.md)
- [Contributing](CONTRIBUTING.md)
- [Security policy](SECURITY.md)
- [Apache-2.0 license](LICENSE)

## Brand assets

- [Black Ergo ASO wordmark](assets/brand/ErgoASO-wordmark-black.svg)
- [White Ergo ASO wordmark](assets/brand/ErgoASO-wordmark-white.svg)

## Author

Built and maintained by [Tudor Iustin](https://tudoriustin.com).

## License

Copyright © 2026 Tudor Iustin. Licensed under Apache-2.0.

The optional renderer downloads Google Fonts at setup time; those fonts remain
under their OFL licenses and are not redistributed in this repository.
