# Evidence and scoring methodology

Ergo ASO is designed to be useful without a paid keyword service, while making
the limits of free public signals impossible to miss. The scores are decision
support, not measurements of future installs.

## Evidence sources

`ergo-aso research` uses two public Apple endpoints:

1. **App Store search hints** provide ordered autocomplete phrases for a seed.
   The endpoint is undocumented and can change. Position is treated only as a
   weak phrasing/priority signal.
2. **iTunes Search and Lookup** provide the visible Store search results,
   titles, subtitles, and rating counts for a phrase. Search results are not a
   complete market census.

Each run is stored in local SQLite with the observed evidence and timestamp.
The CLI does not send project files or provider data to an Ergo service.

## Opportunity score

Every keyword has three dimensions on a 0–100 scale:

- **Demand**
- **Winnability**
- **Fit**

The headline opportunity score is their geometric mean:

```text
opportunity = (demand × winnability × fit) ^ (1/3)
```

A zero or near-zero value in any dimension therefore cannot be hidden by a
large value in another.

### Demand

When a provider supplies popularity, Ergo uses it directly. This includes the
built-in Apple Ads connector: `ads suggest` imports Apple's Storefront-scoped
keyword-suggestion popularity on its documented 0–100 relative scale, while
`ads insights` imports Apple's `searchPopularity1to100` for top terms in a
country/genre report. Apple describes the scores as relative popularity, so
Ergo treats them as measured demand evidence but never converts them into an
absolute volume. The exact phrase lookup route has no documented Storefront
filter and retains its scope warning.

Without a measured source:

```text
autocomplete_signal = clamp(100 − 9 × zero_based_rank, 20, 100)
```

A phrase present in autocomplete starts from that signal. A seed/candidate
that was not returned by autocomplete starts at 20. The report labels these
scores `public-signals`; they are **not** search volume or Apple Ads
popularity.

### Winnability

When a provider supplies difficulty, Ergo uses `100 − difficulty`.

Without measured difficulty, Ergo estimates a visible barrier from the top ten
Store results:

```text
incumbent_strength =
  clamp(100 × mean(log10(1 + rating_count)) / 5, 0, 100)

saturation =
  percentage of phrase tokens explicitly present in result titles/subtitles

public_winnability =
  clamp(100 − (0.58 × incumbent_strength + 0.42 × saturation), 0, 100)
```

An own-app rank of 1–3 sets winnability to 100; ranks 4–10 and 11–25 set
floors of 82 and 68. This reflects visible rank evidence, not a guarantee of
future rank.

### Fit

If a provider supplies relevance/fit, Ergo uses it. Otherwise fit is lexical
overlap between the keyword and the project concept:

- a phrase containing the complete concept: 95;
- a phrase contained by the concept: 85;
- partial overlap: `10 + 75 × Jaccard`;
- no overlap: 10.

Lexical overlap deliberately refuses to guess semantic similarity. Put close
synonyms in `--concept` or import a measured relevance score. The planner's
default `--min-fit 55` keeps low-fit phrases out of generated metadata.

## Confidence labels

| Label | Meaning |
|---|---|
| `measured` | Provider popularity and difficulty are both present |
| `mixed` | One of those two measurements is present |
| `public-signals` | Neither is present; only public Apple signals were used |

The planner reports the weakest confidence among the phrases it selected.

## Metadata allocation

The planner:

1. chooses the strongest eligible name phrase that fits with the brand in 30
   characters;
2. chooses the strongest non-overlapping subtitle phrase within 30 characters;
3. considers several packing orders for the 100-character keyword field and
   keeps the valid set with the largest total opportunity;
4. rejects repeated surface words and leaves unused space open instead of
   selecting below-threshold terms.

`ergo-aso plan --json` exposes `assignments` and a reason for every candidate
that was not selected.

With `--current`, Ergo also compares the proposal against existing fastlane
name/subtitle/keyword files. Listing coverage is the sum of prioritized
snapshot opportunities whose searchable tokens are all represented across the
three indexed surfaces. Because Apple can combine indexed words, the coverage
calculation is token-set based rather than limited to exact chosen phrases.
The comparison exposes newly covered and no-longer-covered terms, changed
fields, and the highest-value terms still uncovered. It is a review aid, not an
estimate of incremental installs or rank.

## What these scores cannot tell you

- Apple Ads popularity and third-party difficulty scales are not directly
  comparable across providers; use one provider consistently when possible.
- Public autocomplete and search results can change, be localized differently,
  or omit traffic.
- Rating counts are an imperfect proxy for ranking difficulty.
- A title change does not guarantee a rank increase. Relevance, conversion,
  ratings, retention, installs, and time all matter.
- Automated metadata audits cannot prove translation quality or cultural fit.

