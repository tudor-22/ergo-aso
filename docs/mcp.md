# Connect Ergo ASO to AI clients over MCP

Ergo ships a local Model Context Protocol server over stdio. It exposes the
current project's research snapshots, measured-data importer, metadata planner,
first-party Apple Ads connector, history, and audit tools without opening a
port or sending project data to an Ergo service.

## Codex CLI/app configuration

Use absolute paths in your Codex configuration (`~/.codex/config.toml`):

```toml
[mcp_servers.ergo-aso]
command = "/Users/you/.local/bin/ergo-aso"
args = ["--dir", "/absolute/path/to/your/ios-project", "mcp", "serve"]
```

Restart or reload Codex after saving the configuration.

## Other MCP clients

For clients that accept JSON server configuration, use the same command and
arguments:

```json
{
  "mcpServers": {
    "ergo-aso": {
      "command": "/Users/you/.local/bin/ergo-aso",
      "args": [
        "--dir",
        "/absolute/path/to/your/ios-project",
        "mcp",
        "serve"
      ]
    }
  }
}
```

If you run from a clone, replace the command with the absolute path to
`bin/ergo-aso`. A marketplace/plugin installation can instead use the portable
`scripts/ergo-aso` launcher inside the skill directory.

## Tools

| Tool | Network | Writes | Purpose |
|---|---|---|---|
| `get_project_summary` | No | No | Discover project settings and snapshot IDs |
| `research_keywords` | Apple public endpoints | Local snapshot(s) | Collect autocomplete, Store results, competitors, and own rank for one or several Storefronts |
| `get_keyword_opportunities` | No | No | Return ranked scores and provenance |
| `import_keyword_metrics` | No | Local snapshot | Import measured CSV/TSV/JSON popularity, difficulty, and relevance |
| `import_apple_ads_suggestions` | Apple Ads Platform API | Local snapshot | Import country-scoped, first-party relative popularity |
| `import_apple_ads_insights` | Apple Ads Platform API | Local snapshot | Discover and import top terms by Storefront and App Store genre |
| `plan_metadata` | No | Only with `write: true` | Produce a safe name/subtitle/keyword allocation |
| `audit_metadata` | No | No | Check fastlane metadata for deterministic defects |
| `translate_metadata` | Configured translation API | Only with `write: true` | Validate and generate localized fastlane metadata |
| `localize_xcstrings` | Configured translation API | Only with `write: true` | Safely top up Xcode String Catalogs |
| `localize_screenshot_headings` | Configured translation API | Only with `write: true` | Validate and localize screenshot heading arrays |
| `run_preflight` | No | No | Audit release readiness and list remaining manual steps |
| `plan_worldwide_pricing` | No | Only with `write: true` | Build local territory price-point plan from imported baselines/ratios |
| `render_screenshots` | No | Rendered PNGs under `out/` | Validate inputs and invoke the bundled screenshot renderer |
| `create_demo_workspace` | No | New demo files | Generate a complete synthetic offline workspace |
| `asc_pull_metadata` | App Store Connect API | Local files only with `write: true` | Pull remote appInfo/version localizations into fastlane metadata |
| `asc_push_metadata` | App Store Connect API | Remote PATCH only with `apply: true` | Dry-run metadata diff, explicit apply, fresh read-back verification |
| `audit_xcstrings` | No | No | Audit existing Xcode String Catalog translations for deterministic defects |
| `track_keyword_rankings` | Public App Store search | Local snapshot | Recheck exact keywords, carry metrics, and report rank moves |
| `scan_swift_literals` | No | No | Read-only scan for hardcoded SwiftUI/UIKit literal candidates |
| `get_keyword_history` | No | No | Return own-rank evidence across snapshots |

The server keeps the project's confidence labels intact. In particular,
`public-signals` demand is not search volume. A client should never relabel it
as measured popularity.

`plan_metadata` returns a plan without writing files by default. It writes only
when called with `write: true`, and never overwrites a different existing file
unless the caller also passes `force: true`.

`import_apple_ads_suggestions` reads credentials configured locally by
`ergo-aso ads configure`. It uses only Apple's read-only suggestion endpoint
and never creates or modifies a campaign. Apple Ads setup is documented in
[the Apple Ads guide](apple-ads.md).

`translate_metadata` previews by default. It writes only with `write: true`,
requires explicit `partial: true` for partial batches, and never replaces
different existing translations unless `force: true` is also supplied. See
[the translation guide](translation.md).

`localize_xcstrings` preserves existing translations and plural/device
variations, validates placeholders, previews by default, and writes with a
backup only when `write: true`. See
[the in-app localization guide](in-app-localization.md).

`localize_screenshot_headings` preserves screenshot order and existing locale
arrays, validates protected content, previews by default, and writes atomically
with a backup only when requested. See
[the screenshot headings guide](screenshot-headings.md).

`run_preflight` performs a read-only workspace audit and returns structured
checks plus the manual App Review checklist. See
[the preflight guide](preflight.md).

`plan_worldwide_pricing` never changes App Store prices. With `write: true` it
saves JSON/CSV review plans under `.ergo-aso/pricing/`; applying them remains
a separate controlled App Store Connect action. See
[the pricing plans guide](pricing-plans.md).

`render_screenshots` validates background PNG dimensions and heading counts
before starting Playwright, then returns parsed font-fit rows and shrink
warnings. See [the screenshot rendering guide](screenshot-rendering.md).

`create_demo_workspace` builds the same offline synthetic workspace as
`ergo-aso demo`, resolving relative destinations inside the connected project.
See [the demo guide](demo.md).

`asc_pull_metadata` is read-only at Apple. Preview is the default; `write:
true` creates local fastlane files with backups, and replacing different files
requires `force: true`. See [the ASC API guide](asc-api.md).

`asc_push_metadata` sends no PATCH without `apply: true`. With apply it updates
only existing localization resources, then fetches fresh remote state and
reports per-field verification mismatches. It never creates locales or changes
screenshots, pricing, or review state.

`track_keyword_rankings` creates a new local history snapshot by rechecking the
exact terms of an existing run. Measured provider metrics are copied forward,
and public search-rank changes are returned without remote writes. See
[the rank-tracking guide](rank-tracking.md).

## Design advantages

- The transport is stdio: no listening port, tunnel, CORS policy, or cloud
  connectivity is involved.
- The server works without a paid account for public research and all local
  operations.
- The same SQLite snapshots are shared with the CLI and HTML dashboard.
- Provider measurements remain portable instead of being trapped behind one
  MCP implementation.
- Every tool returns `structuredContent` as well as human-readable JSON text,
  making it usable by clients that support newer MCP result shapes and those
  that only consume text content.

The server supports protocol revisions `2024-11-05`, `2025-03-26`, and
`2025-06-18`. It is line-delimited JSON-RPC 2.0 on stdin/stdout and writes no
log noise to stdout.

The process runs with your local user permissions. Connect only MCP clients
you trust, and treat `import_keyword_metrics` file paths with the same care as
paths you pass to the CLI.

