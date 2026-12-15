# Repeat keyword rank tracking

`ergo-aso track` refreshes an existing snapshot without rerunning keyword
discovery. It searches the same exact keyword strings, records a new local
history run, carries measured provider metrics forward, and reports rank moves.

```bash
ergo-aso track --country us
ergo-aso track --run 3 --max-keywords 200 --json
```

## What changes

For up to `--max-keywords` terms from the source snapshot:

1. The public App Store Search API is queried for the same Storefront;
2. Ergo records the app's visible position, result count, result metadata,
   rating barrier, and title saturation;
3. previous autocomplete rank/public demand evidence is retained for
   comparability;
4. a new snapshot with `origin=rank-tracking` and `source_run_id` is created;
5. measured popularity/difficulty/relevance rows are copied forward with their
   original source names and observation timestamps;
6. the two runs are compared and `rank_up`, `rank_down`, `rank_new`,
   `rank_lost`, and opportunity changes are returned.

The source snapshot is never modified.

## History commands

```bash
ergo-aso diff --through us
ergo-aso history "habit tracker" --country us
ergo-aso report --country us
ergo-aso dashboard --country us
```

Repeated tracking builds local rank/opportunity history in SQLite. Apple Ads
provider values carried into each tracking run keep the score dimensions
stable until a fresh measurement is imported.

`ergo-aso dashboard` embeds up to 20 most recent history observations per
keyword in the offline evidence drawer, showing opportunity bars and visible
rank for each run.

## Scope and limitations

- This is public App Store search-result position, not Apple Ads impression
  share or a third-party proprietary rank metric.
- `--result-limit` bounds how deep Ergo can find the app; absence beyond that
  depth is recorded as `None`, not guessed.
- Public Store ordering can vary by personalization, device, time, and Apple
  ranking changes. Treat daily movement as evidence to inspect, not a
  guaranteed causal series.
- Tracking is sequential and polite (`--delay 0.15` seconds by default).
- It makes no remote changes and needs no paid account.

