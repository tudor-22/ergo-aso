# First-party Apple Ads popularity

Ergo can query Apple's first-party Apple Ads Platform API directly. This gives
the research engine a measured relative-popularity signal without an ASO
subscription or a scraped data source.

The integration is read-only. Ergo calls Apple's query/suggestion endpoints;
it cannot create, pause, or change a campaign, bid, budget, or keyword
targeting.

## What Apple provides

Apple Ads Platform API 1.0 exposes:

- **Keyword suggestions:** related keyword strings with a relative `0–100`
  popularity score. Requests can be scoped to the promoted app and to
  `countriesOrRegions`.
- **Phrase suggestions:** exact or partial phrase lookup with a relative
  `0–100` popularity score.
- **Search-term popularity insights:** country/genre popularity reports with
  1–100, 1–5, and in-genre scales. Ergo imports the country-wide 1–100 score
  and top terms by in-genre rank.

Apple describes these values as relative popularity, not absolute search
volume. Their meaning is first-party and measured, but the scale is not
interchangeable with another vendor's difficulty metric.

`ads suggest` is Storefront-scoped and is the preferred signal. Apple's exact
phrase endpoint does not expose a Storefront filter in its request contract,
so `ads lookup` prints an explicit scope warning and should be used when a
country-scoped suggestion lookup is unavailable.

## One-time setup

An Apple Ads API user and ad account are required. In Apple Ads:

1. Sign in to the advanced account interface as an account administrator.
2. Invite an API user with the appropriate account access.
3. Generate the local key pair with Ergo:

   ```bash
   ergo-aso ads keygen
   ```

   This creates `~/.ergo-aso/apple-ads-private-key.pem` with mode `600` and
   prints the matching public key. The private key never leaves the machine.

4. In Apple Ads, open **Account Settings → API**, upload the public key, and
   save. Apple displays `clientId`, `teamId`, and `keyId`.
5. Save those identifiers and the private-key path:

   ```bash
   ergo-aso ads configure \
     --client-id "SEARCHADS...." \
     --team-id "SEARCHADS...." \
     --key-id "...." \
     --private-key ~/.ergo-aso/apple-ads-private-key.pem
   ```

6. Verify OAuth and discover accessible ad accounts:

   ```bash
   ergo-aso ads accounts
   ergo-aso ads configure --ad-account-id 123456789
   ergo-aso ads status
   ```

The identifiers and key path are stored in `~/.ergo-aso/config.json` with mode
`600`. Ergo generates the OAuth client-secret JWT in memory with OpenSSL,
exchanges it for a short-lived access token, and never writes or prints the
client secret or access token.

## Import measured popularity

Fetch keyword suggestions for an app and Storefront:

```bash
ergo-aso ads suggest \
  --app-id 123456789 \
  --country us \
  --term "habit tracker" \
  --term "routine planner"
```

If the project was initialized with an app ID, Storefront, and seeds, those
defaults are reused:

```bash
ergo-aso ads suggest
```

Ergo imports Apple's relative popularity into the latest snapshot for that
Storefront. If no snapshot exists, it creates one. Existing public evidence is
preserved, including rating barriers, saturation, visible own-app rank, and
autocomplete position.

The result is labeled **mixed**, not fully measured, because Apple supplies
popularity while Ergo still estimates difficulty from the public Store
results. Import measured difficulty/relevance from another provider if you
want a fully `measured` score:

```bash
ergo-aso metrics import difficulty.csv --source your-provider
ergo-aso report --format json
```

Exact phrase lookup is also available:

```bash
ergo-aso ads lookup --phrase "habit tracker" --phrase "daily routine planner"
```

## Seedless country and genre discovery

Apple's Insights endpoint can return the top search terms for a Storefront and
App Store genre even when there is no seed keyword or owned-app suggestion
match. Import the latest complete month:

```bash
ergo-aso ads insights \
  --country us \
  --genre HEALTH_FITNESS \
  --period month \
  --limit 500
```

The default date range is the latest complete UTC month. Weekly reports use
the latest complete Sunday-through-Saturday period:

```bash
ergo-aso ads insights --country gb --genre PRODUCTIVITY_UTILITIES --period week
```

Use an explicit historical window when comparing seasons:

```bash
ergo-aso ads insights \
  --country us \
  --genre HEALTH_FITNESS \
  --start 2026-01-01 \
  --end 2026-03-31 \
  --period month
```

Supported App Store genre enums are `BUSINESS`, `EDUCATION`, `ENTERTAINMENT`,
`FINANCE`, `FOOD_DRINK`, `GAMES`, `HEALTH_FITNESS`, `LIFESTYLE`,
`NEW_PUBLICATION`, `PHOTO_VIDEO`, `PRODUCTIVITY_UTILITIES`, `SHOPPING`,
`SOCIAL_NETWORKING`, `SPORTS`, and `TRAVEL`.

The imported demand value is Apple's `searchPopularity1to100`, which is
country-wide rather than confined to the genre. Ergo also requests
`rankInGenre`, in-genre popularity, and 1–5 popularity while ingesting the
report. The snapshot still applies the project's lexical fit and public
Store-competition evidence, so a country's highest-volume unrelated terms are
not automatically pushed into metadata.

## CI and environment overrides

The following environment variables override the local JSON configuration:

| Variable | Meaning |
|---|---|
| `APPLE_ADS_CLIENT_ID` | Apple Ads `clientId` |
| `APPLE_ADS_TEAM_ID` | Apple Ads `teamId` |
| `APPLE_ADS_KEY_ID` | Apple Ads `keyId` |
| `APPLE_ADS_PRIVATE_KEY_PATH` | Path to the P-256 private key |
| `APPLE_ADS_AD_ACCOUNT_ID` | Numeric ad account ID |

Use a separate custom config file when needed:

```bash
ergo-aso --config /secure/path/config.json ads status
```

## Safety and failure behavior

- Access tokens live only in process memory and are refreshed before expiry.
- HTTP 401 triggers one token refresh; transient 429/5xx responses receive
  bounded exponential retries.
- API errors are surfaced without including client secrets, private-key data,
  access tokens, or the full authorization header.
- `X-AP-Context` is always derived from the configured numeric ad account ID.
- Key generation and configuration refuse accidental replacement of an
  existing private key unless `--force` is explicit.
- The integration requires OpenSSL's command-line tool for P-256 signing.

Apple documentation:

- [Implementing OAuth for the Apple Ads Platform API](https://developer.apple.com/documentation/apple-ads-platform-api/implementing-oauth-for-the-apple-ads-platform-api)
- [Calling the Apple Ads Platform API](https://developer.apple.com/documentation/apple-ads-platform-api/calling-apple-ads-platform-api)
- [Suggestions endpoints](https://developer.apple.com/documentation/apple-ads-platform-api/suggestions-endpoints)
- [Search Term Popularity Query](https://developer.apple.com/documentation/apple-ads-platform-api/query-app-search-term-popularity-data)
- [Search-term popularity insights](https://developer.apple.com/documentation/apple-ads-platform-api/insights-endpoints)

