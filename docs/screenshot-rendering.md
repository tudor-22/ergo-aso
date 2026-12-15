# Validate and render localized screenshots

`ergo-aso render screenshots` wraps the bundled Playwright heading renderer
with input validation and structured fit reporting.

```bash
ergo-aso render screenshots MyApp
ergo-aso render screenshots MyApp --device iphone --locale de-DE
```

## One-time renderer setup

The local CLI requires Node and the renderer dependencies:

```bash
cd plugins/ergo-aso/skills/ergo-aso/renderer
npm install
npx playwright install chromium
./fetch_fonts.sh
```

Installed skills keep these files under their installed `renderer/` directory.
`ergo-aso doctor` reports missing pieces.

## Validated inputs

Before invoking Node, Ergo checks the project directory:

- `headings.json` is a non-empty locale-to-string-array object.
- `app.json` defines alternating `colors.odd` and `colors.even`.
- Selected devices exist in `renderer/config.json`.
- Background PNGs are contiguous from `<device>_1.png`.
- Every background is a valid PNG whose IHDR dimensions exactly match the
  configured device size.
- Stray files such as a non-contiguous `<device>_banner.png` are rejected
  instead of being silently skipped by renderer auto-detection.
- Every selected locale has at least as many headings as the largest selected
  device screenshot set. Extra headings are reported as warnings.

Invalid inputs fail before Node/Playwright starts.

## Device and locale slices

```bash
ergo-aso render screenshots MyApp --device ipad
ergo-aso render screenshots MyApp --locale ja
```

`--device` and `--locale` map directly to the renderer's fast iteration
interface. Output remains:

```text
<project>/out/<locale>/<device>_<number>.png
```

## Fit-log reporting

The bundled renderer auto-fits heading type and prints lines like:

```text
  ja/iphone_1: 102px · 3 lines  (shrunk from 140)
```

Ergo parses every fit row into JSON:

- locale, device, screenshot number;
- final font size and line count;
- base size and `shrunk` boolean;
- aggregated shrink warnings.

```bash
ergo-aso render screenshots MyApp --json
```

Use `--fail-on-shrink` in CI or batch jobs when no heading should render below
its configured base size:

```bash
ergo-aso render screenshots MyApp --fail-on-shrink
```

A shrink is not always a hard visual defect—review the locale's copy and
actual image. The option makes that decision explicit.

## Failure behavior

- Input validation errors return before invoking Node.
- A missing Node executable or renderer script is a clear failure.
- Renderer timeout is reported without pretending output succeeded.
- Nonzero renderer exit, stderr, fit rows, and structured validation results
  are returned together.
- No external network service is used by the CLI wrapper; Playwright/font setup
  is a one-time installation step.

The underlying direct renderer command remains available for development:

```bash
cd renderer
node render.js <project-dir> [device] [locale]
```

