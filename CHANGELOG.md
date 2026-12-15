# Changelog

## 2.0.1 — 2026-12-15

- Rebuilt `README.md` in the centered brand, badge, navigation, Highlights,
  Install, Quick start, usage, options, design, and documentation format used
  by PrismMLX.
- Added complete black/white Ergo ASO wordmarks under `assets/brand/`.
- Documented a complete update inventory from the initial skill through 2.0.1,
  with task-oriented usage instructions and a comprehensive command reference.
- Synchronized package, Codex plugin, CLI, and User-Agent version metadata to
  2.0.1 / 2.0.

## 1.0.0 — 2026-12-15

- First stable product release of the local-first Ergo ASO workbench and Codex
  skill.
- Completes executable support across keyword research/data provenance, repeat
  rank tracking, metadata planning, listing/app/screenshot localization,
  guarded rendering, worldwide pricing plans, String Catalog integrity,
  preflight, and guarded App Store Connect pull/diff/push/read-back.
- Includes CLI, offline dashboard, 21-tool local MCP server, credential-free
  demo, public project site, installable wheel, cross-version CI, installed-
  package smoke tests, contributor invariants, and a security policy.
- Verified by 131 automated tests, clean wheel build/install, demo generation,
  MCP handshake, and documentation/version/link consistency checks.

## 0.24.0 — 2026-12-15

- Added conservative read-only Swift UI literal scanning for common
  SwiftUI/UIKit call sites, with comment/resource exclusions and source
  locations.
- Marks interpolated strings as requiring manual format conversion and groups
  unique translatable literals for bootstrap/glossary work.
- Integrated hardcoded Swift scan findings into release preflight.
- Exposed the scanner through a twenty-first MCP tool.
- Made the installed-wheel smoke build copy the source into a temporary
  directory to avoid shared `build/` races and updated license metadata to the
  current SPDX expression format.

## 0.23.0 — 2026-12-15

- Added documentation-release tests that keep package/plugin versions aligned,
  every top-level CLI command represented in the README, local Markdown links
  valid, MCP tool counts synchronized with the project site, and the landing
  page free of external script/font dependencies.
- Changed the public site’s test statistic to a stable `120+` claim instead of
  an exact count that would drift as coverage grows.

## 0.22.0 — 2026-12-15

- Added an installed-wheel release smoke test covering console entry point,
  offline demo generation, generated artifact checks, and MCP initialization/
  tool discovery.
- Runs the installed wheel smoke test in the Python 3.12 CI job.
- Added contributor invariants, test requirements, credential rules, and
  security policy documentation.

## 0.21.0 — 2026-12-15

- Added a self-contained GitHub Pages project landing site covering the full
  workflow, offline demo, honest metric provenance, guarded operations, agent
  interfaces, and capability comparison.
- Added a GitHub Pages deployment workflow for the `site/` directory.
- Added direct README links to the project site and offline demo quickstart.

## 0.20.0 — 2026-12-15

- Added SQLite history matrices per Storefront to feed the dashboard with
  opportunity, score-component, confidence, and visible-rank history.
- Added per-keyword tracked-history strips inside the offline evidence drawer,
  showing up to 20 recent observations with opportunity bars and rank labels.
- Kept dashboards self-contained and no-network; history is embedded directly
  from local snapshot state.

## 0.19.0 — 2026-12-15

- Added `ergo-aso track` to refresh exact keywords already in a snapshot without
  repeating autocomplete/competitor discovery.
- Tracking creates a new local history run, retains prior autocomplete evidence,
  copies measured provider metrics with original provenance/timestamps, and
  reports visible rank and opportunity moves.
- Added explicit `rank_new`/`rank_lost` comparison states and carried them into
  tracking summaries.
- Exposed repeat tracking through a twentieth MCP tool.

## 0.18.0 — 2026-12-15

- Added `ergo-aso audit xcstrings` to inspect existing shipped String Catalog
  translations without changing them.
- Audits protected placeholder/atom/line-break/number integrity and
  same-as-source values, with explicit skipped reporting for plural/device
  variations and non-stringUnit representations.
- Integrates existing-catalog integrity into workspace preflight alongside
  missing-translation coverage.
- Exposed the read-only audit through a nineteenth MCP tool.

## 0.17.0 — 2026-12-15

- Added high-level `ergo-aso asc push-metadata` with an exact local-versus-
  remote PATCH plan for existing appInfo/version localization resources.
- Dry-run is the default; requests are sent only with `--apply`.
- Blocks over-limit local fields and skips locales/fields without existing
  remote localization resources instead of creating resources implicitly.
- After apply, fetches fresh remote metadata and verifies every intended field,
  reporting explicit mismatches.
- Stores apply/read-back results under `.ergo-aso/remote/`.
- Exposed the guarded diff/apply/read-back workflow through an eighteenth MCP
  tool.

## 0.16.0 — 2026-12-15

- Added `ergo-aso asc pull-metadata` to read the preferred pre-release appInfo
  and newest/matching App Store version localizations into one locale snapshot.
- Merges name, subtitle, privacy policy, description, keywords, marketing/
  support URLs, promotional text, and release notes with explicit remote IDs.
- Preview is local-read-only by default; `--write` creates fastlane files,
  backs up changed existing files, and requires `--force` to replace them.
- Saves a local remote snapshot/manifest under `.ergo-aso/remote/`.
- Exposed remote metadata pull through a seventeenth MCP tool.

## 0.15.0 — 2026-12-15

- Added guarded `ergo-aso asc` App Store Connect API commands backed by a
  Python client.
- Added local ES256 JWT signing with private-key permission enforcement,
  in-memory token caching, credential-safe errors, and host/path validation.
- Added read-only GET/status commands, trusted-host pagination, and file
  output for large sweeps.
- Mutations are dry-run by default, require explicit `--apply`, validate the
  read-back path before writing, and include a separate GET response when
  `--verify-path` is supplied. Omitted read-back is explicitly flagged.
- Added bounded 429/GET retries without blindly retrying uncertain mutation
  5xx responses.

## 0.14.0 — 2026-12-15

- Added `ergo-aso demo` to generate a complete offline synthetic workspace for
  zero-credential evaluation and onboarding.
- The demo includes measured-style keyword fixtures, three localized metadata
  sets, screenshot headings and valid PNG backgrounds, a complete String
  Catalog, pricing inputs, an offline dashboard, and preflight reports.
- Added clear synthetic-data labeling and a non-empty destination overwrite
  guard.
- Exposed demo generation through a sixteenth MCP tool.

## 0.13.0 — 2026-12-15

- Added `ergo-aso render screenshots`, a guarded CLI wrapper around the bundled
  Playwright heading renderer.
- Validates headings/app colors, selected device and locale names, contiguous
  background numbering, PNG signatures and exact configured dimensions, and
  heading counts before Node starts.
- Parses renderer fit-log rows into structured final font sizes, line counts,
  base sizes, and shrink flags.
- Adds `--fail-on-shrink` for CI/batch policies and returns structured timeout,
  stderr, stdout, validation, and fit results.
- Exposed the guarded render workflow through a fifteenth MCP tool.

## 0.12.0 — 2026-12-15

- Added `ergo-aso pricing plan` for deterministic local worldwide price plans
  from exported discrete App Store price points.
- Supports uniform/equalized, GNI-band, Big Mac-ratio, and Netflix-ratio
  models with explicit thresholds, factors, ratio tables, and deviation
  limits.
- Selects nearest points by log-relative distance, validates currency/baseline
  consistency, and reports missing-factor or excessive-deviation skips rather
  than forcing misleading prices.
- Writes reproducible local JSON and CSV review plans without calling App Store
  Connect or changing any remote price.
- Exposed price-plan generation through a fourteenth MCP tool.

## 0.11.0 — 2026-12-15

- Added automatic shipped-vocabulary anchoring to String Catalog translation:
  existing source/target pairs are selected by token overlap and supplied with
  new strings to reduce terminology and register drift.
- Added deterministic metadata-translation warnings for source-identical
  fields, plus validation for changed line-break counts and duplicate translated
  keyword entries.
- Added a GitHub Actions CI matrix for Python 3.10, 3.12, and 3.14 covering unit
  tests, compilation, shell syntax, and wheel construction.

## 0.10.0 — 2026-12-15

- Added `ergo-aso preflight`, a read-only release-readiness audit spanning the
  complete workspace.
- Aggregates research confidence/provenance, metadata audit results, selected
  locale file coverage, planner opportunity deltas, screenshot heading and
  rendered-output coverage, and non-destructive String Catalog gap counts.
- Produces PASS/WARN/FAIL summaries, structured JSON, Markdown reports, and an
  explicit list of manual App Review steps that remain outside automation.
- Added strict-warning CI mode while keeping normal exit behavior nonzero only
  for hard failures.
- Exposed the workspace audit through a thirteenth MCP tool.

## 0.9.0 — 2026-12-15

- Added `ergo-aso localize headings` for executable localization of ordered
  App Store screenshot headings before rendering.
- Preserves screenshot count/order and existing locale arrays, with explicit
  whole-array replacement only when lengths match.
- Added screenshot-specific marketing prompts with search vocabulary, script-
  aware casing, brand/glossary context, and concise display-copy guidance.
- Validates placeholders, line breaks, protected atoms, Apple product names,
  numeric literals, non-empty copy, and a renderer-safe 220-character ceiling.
- Added concurrent locale translation, batch-atomic file writes, partial-write
  opt-in, timestamped backups, atomic rename, and local summary manifests.
- Exposed screenshot-heading preview/write workflows through a twelfth MCP
  tool.

## 0.8.0 — 2026-12-15

- Added `ergo-aso localize xcstrings` for safe executable top-ups of Xcode
  String Catalogs.
- Computes missing values independently per locale, accepts ASC/Xcode locale
  codes, and never overwrites existing non-empty translations.
- Preserves catalog comments, extraction state, metadata, and plural/device
  variations; complex variations are reported as explicitly skipped.
- Validates format placeholders, positional forms, line breaks, numeric
  literals, URLs/emails, non-empty strings, and Unicode corruption before merge.
- Supports explicit repair of seeded values equal to source, deterministic
  batching, concurrent locale jobs, domain/sense glossaries, and app brand
  context.
- Added batch-atomic catalog writes, explicit partial opt-in, timestamped
  backups, atomic rename, and local summary manifests.
- Exposed String Catalog preview/write workflows through an eleventh MCP tool.

## 0.7.0 — 2026-12-15

- Added executable batch metadata localization through DeepSeek or any
  OpenAI-compatible Chat Completions API.
- Added concurrent per-locale jobs, strict JSON prompting, fenced-JSON parsing,
  and one compatibility retry for providers that reject JSON mode.
- Added validation for locale support, required fields, App Store character
  limits, protected URLs/emails/placeholders/numbers/product names, Unicode
  corruption, and keyword delimiter syntax.
- Added preview-first batch-atomic writes, explicit partial-write opt-in,
  overwrite protection, atomic file replacement, and local translation
  manifests.
- Added glossary/sense context, provider overrides, environment-based keys,
  secret-safe configuration, and a tenth MCP tool for preview/write workflows.

## 0.6.0 — 2026-12-15

- Added current-listing comparison to the metadata planner via
  `ergo-aso plan --current`.
- Reports token-set coverage before and after a proposal, coverage delta,
  newly covered and no-longer-covered snapshot terms, changed fields, and the
  highest-value terms still uncovered.
- Exposed the comparison in the CLI, MCP metadata-planning tool, JSON plan, and
  offline dashboard.
- Keeps current files read-only unless the user explicitly writes and confirms
  overwriting changed metadata.

## 0.5.0 — 2026-12-15

- Added Apple Ads search-term popularity Insights import for country/genre
  discovery without a seed keyword or owned-app suggestion match.
- Added monthly and weekly reports, pagination up to the API limits, custom UTC
  windows, all current App Store genre enum values, and automatic latest-
  complete-period date selection.
- Imports Apple's country-wide 1–100 popularity as measured demand while
  preserving lexical fit screening, public competition evidence, and `mixed`
  confidence until measured difficulty is supplied.
- Added CLI and MCP workflows for creating a seedless snapshot from Apple's
  country/genre rankings.

## 0.4.0 — 2026-12-15

- Added a built-in Apple Ads Platform API connector using local P-256 key
  generation, short-lived ES256 OAuth client secrets, in-memory access tokens,
  bounded retries, and token refresh.
- Added local Apple Ads account discovery and configuration commands without
  storing client secrets or access tokens.
- Added country-scoped keyword-suggestion imports that supply first-party
  measured relative popularity; existing public difficulty evidence is
  preserved and results remain `mixed` until measured difficulty is present.
- Added exact-phrase popularity lookup with an explicit Storefront-scope
  warning.
- Exposed Apple Ads suggestion imports through a new MCP tool.
- Added OAuth signature verification, request-contract, security, and CLI
  workflow tests.

## 0.3.0 — 2026-12-15

- Added a self-contained, offline HTML dashboard with sortable opportunities,
  score components, confidence provenance, metadata allocation, snapshot
  changes, and visible App Store competition.
- Added a local stdio MCP server with seven tools for research, reporting,
  measured-data import, planning, audits, project discovery, and history.
- Added batch Storefront research (`--countries`), including `uk` → `gb`
  normalization and per-market history.
- Added MCP batch research and structured content compatible with modern and
  text-only MCP clients.
- Strengthened dashboard embedding against script injection and added a
  no-network Content Security Policy.

## 0.2.0 — 2026-12-15

- Introduced the dependency-free `ergo-aso` local research engine.
- Added public App Store autocomplete and search evidence with explicit
  `public-signals`, `mixed`, and `measured` confidence labels.
- Added CSV/TSV/JSON measured-data imports, SQLite history, snapshot diffs, and
  own-rank tracking.
- Added deterministic metadata allocation and listing audits.
- Made the Codex skill executable-first and added the installed CLI launcher.

## 0.1.0

- Initial Codex ASO skill, reference playbooks, setup checker, App Store
  Connect helper, and screenshot heading renderer.

