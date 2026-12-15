# Worldwide price planning

`ergo-aso pricing plan` turns an exported App Store discrete price-point
catalog plus a pricing model into a deterministic, reviewable local plan. It
does not call App Store Connect and cannot change app, IAP, or subscription
prices.

```bash
ergo-aso pricing plan \
  --price-points price-points.csv \
  --model gni \
  --gni gni.csv \
  --write
```

## Price-point input

CSV, TSV, or JSON rows require:

| Column | Meaning |
|---|---|
| `territory` | Two-letter App Store country/region code |
| `product` | Optional product label; defaults to `app` |
| `currency` | ISO currency code |
| `equalized_price` | Apple-equalized local baseline for that product/territory |
| `price_point_id` | Discrete App Store price-point identifier |
| `customer_price` | Customer-facing price for that point |

Multiple rows per product/territory represent the available discrete points.
All rows in one product/territory must use the same currency and
`equalized_price`.

```csv
territory,product,currency,equalized_price,price_point_id,customer_price
US,monthly,USD,4.99,us_399,3.99
US,monthly,USD,4.99,us_499,4.99
US,monthly,USD,4.99,us_699,6.99
IN,monthly,INR,399,in_129,129
IN,monthly,INR,399,in_199,199
```

Export the actual current price points programmatically or from your store
tooling. Ergo does not hardcode volatile currencies, exchange rates, or store
price points.

## Models

### Uniform / equalized

```bash
ergo-aso pricing plan --price-points points.csv --model uniform --write
```

Factor is `1.0` everywhere: select the nearest available point to Apple's
equalized local baseline.

### GNI bands

```bash
ergo-aso pricing plan \
  --price-points points.csv \
  --model gni \
  --gni gni.csv \
  --gni-high-threshold 20000 \
  --gni-low-threshold 6000 \
  --high-factor 1.0 \
  --mid-factor 0.6 \
  --low-factor 0.3 \
  --write
```

`gni.csv` needs `territory,gni_per_capita_usd`. Territories at or above the
high threshold use the high factor; those at or above the low threshold use
the middle factor; the remainder use the low factor. Supply a current,
source-backed GNI table rather than reusing stale values.

### Big Mac / Netflix ratio

```bash
ergo-aso pricing plan \
  --price-points points.csv \
  --model bigmac \
  --ratios ratios.csv \
  --write
```

`ratios.csv` needs `territory,ratio`, where ratio is the local index divided
by the reference market (normally US = 1.0). Inputs are explicit so the plan
is reproducible and the source/staleness can be reviewed. The same mechanism
supports `--model netflix`.

## Selection algorithm

For each product/territory:

```text
target = equalized_price × factor
```

Ergo chooses the discrete `customer_price` nearest in log-relative distance
to the target. If the nearest point's deviation exceeds
`--max-deviation-pct` (default 35%), the territory is skipped rather than
forced to a misleading price.

Territories missing from a GNI/ratio table are also listed under `skipped`
with an explicit reason.

## Output

The plan contains:

- product and territory;
- model classification and factor;
- equalized baseline and target price;
- selected discrete customer price and price-point ID;
- deviation percentage;
- skipped rows with reasons;
- explicit parameters used for reproducibility.

`--write` saves:

```text
.ergo-aso/pricing/<model>-latest.json
.ergo-aso/pricing/<model>-latest.csv
```

## Applying prices remains a separate controlled action

This command produces the plan described in the pricing playbook. Before any
App Store Connect write:

1. review every planned/skipped territory and stale input;
2. verify app/IAP/subscription product mapping;
3. apply the US base first when required;
4. re-apply territory overrides after a base-price reset;
5. move linked yearly/lifetime products on the same date;
6. use `preserveCurrentPrice` for subscriptions where intended;
7. read every changed territory back with a GET.

The planner never performs those remote writes.

