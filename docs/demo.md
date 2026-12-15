# Offline demo workspace

The fastest way to explore Ergo ASO without Apple credentials, API keys, or
network requests is the built-in synthetic demo:

```bash
ergo-aso demo ./ergo-aso-demo
cd ergo-aso-demo
```

The destination is created if absent. A non-empty directory is refused unless
`--force` is explicit.

## What the demo generates

- An initialized `.ergo-aso/project.json` and SQLite research snapshot.
- Five synthetic calorie-tracker keyword records with measured-style
  popularity/difficulty/relevance and visible competitor results.
- A clearly labeled `demo-fixture` source; the values are not real market
  evidence.
- English, German, and Spanish fastlane metadata.
- Ordered screenshot headings for all three locales.
- Two valid 1284×2778 synthetic iPhone PNG backgrounds.
- `app.json` with alternating light/dark heading colors.
- A complete English/German/Spanish `Localizable.xcstrings` catalog.
- Example discrete price-point and GNI tables for the pricing planner.
- A self-contained `ergo-aso-report.html` dashboard with current-listing
  comparison.
- `preflight.json` and `preflight.md` reports.
- `DEMO_README.md` with commands to try.

The expected preflight status is `WARN`, not `PASS`, because rendered locale
PNG outputs have not been produced yet. This is intentional: the demo does not
pretend that unrendered outputs exist. After installing renderer dependencies,
run:

```bash
ergo-aso --dir . render screenshots . --json
```

## Explore

```bash
ergo-aso --dir . report --country us
ergo-aso --dir . plan --current
ergo-aso --dir . dashboard
ergo-aso --dir . pricing plan \
  --price-points examples/price-points.csv \
  --model gni \
  --gni examples/gni.csv \
  --write
ergo-aso --dir . preflight --locale en-US,de-DE,es-ES --output preflight.md
```

Open `ergo-aso-report.html` in a browser to inspect token-independent,
no-network evidence and the generated metadata plan.

## Synthetic-data warning

Every score, rating count, translation, price, and URL in the demo is fixture
data. It is suitable only for evaluating the workflow. Do not copy its numbers
or decisions into a real app project.

