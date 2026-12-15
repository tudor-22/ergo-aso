# Importing measured keyword data

Ergo ASO can re-score a research snapshot with measured data from Astro,
AppFigures, Sensor Tower, Mobile Action, AppTweak, or an internal warehouse.
Exports can be CSV, TSV, or JSON. Apple Ads users can instead use the
[built-in first-party connector](apple-ads.md), which requires no export.

```bash
ergo-aso metrics import keyword-export.csv --source astro
ergo-aso report --format json
```

A small synthetic import you can try from a clone is
[`examples/keyword-metrics.csv`](../examples/keyword-metrics.csv).

## Columns

Column names are case-insensitive. Spaces and `_` are interchangeable.

| Field | Accepted aliases | Required |
|---|---|---|
| keyword | `keyword`, `phrase`, `term`, `query` | Yes |
| popularity | `popularity`, `search_popularity`, `popularity_score`, `volume_index` | At least one metric is required |
| difficulty | `difficulty`, `keyword_difficulty`, `difficulty_score` | At least one metric is required |
| relevance | `relevance`, `fit`, `relevance_score`, `fit_score` | No |
| country | `country`, `storefront`, `locale` | No |

Metric values must be on a 0–100 scale. A trailing `%` is accepted. If the
file includes a country column, rows for other storefronts are ignored.

CSV example:

```csv
keyword,country,popularity,difficulty,relevance
habit tracker,us,63,40,95
daily routine planner,us,48,28,92
goal tracker,us,53,35,88
```

JSON can be an array of objects, an object containing `keywords` or `results`
arrays, or a keyword-to-metrics object:

```json
{
  "habit tracker": {"popularity": 63, "difficulty": 40, "relevance": 95},
  "daily routine planner": {"popularity": 48, "difficulty": 28, "relevance": 92}
}
```

## Behavior

- A keyword already in the snapshot keeps its public evidence and receives the
  measured values.
- A new keyword is added to the snapshot. Its public components remain
  conservative; supply `relevance` if lexical fit is not meaningful.
- Re-importing the same source and keyword updates that source's observation.
- Multiple sources can coexist. The latest observation per dimension wins,
  and the report lists every source.
- Metrics are stored only in the project's local `.ergo-aso/state.sqlite3`.

Provider scales differ. Prefer one source for primary decisions, and include
the source name in any report you share.

