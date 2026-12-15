# Safe App Store Connect API access

`ergo-aso asc` is the guarded App Store Connect interface. It signs short-lived
ES256 JWTs locally with OpenSSL, never prints credentials or access tokens,
supports read-only pagination, and makes mutations dry-run by default.

## Credentials

Use the existing App Store Connect API-key configuration in
`~/.ergo-aso/config.json`:

```json
{
  "asc": {
    "key_id": "ABC123DEFG",
    "issuer_id": "00000000-0000-0000-0000-000000000000",
    "p8_path": "~/.ergo-aso/AuthKey.p8"
  }
}
```

Environment variables override it:

- `ASC_KEY_ID`
- `ASC_ISSUER_ID`
- `ASC_P8`

The `.p8` private key must be readable only by its owner (`chmod 600`). The
client refuses keys with group/other permissions.

Verify authentication with a read-only request:

```bash
ergo-aso asc status --json
```

## Pull the live/current listing

Pull the preferred pre-release `appInfo` and newest matching App Store version
for an app:

```bash
ergo-aso asc pull-metadata --app-id 1234567890
```

Preview the merged locale snapshot:

```bash
ergo-aso asc pull-metadata --app-id 1234567890 --json
```

Write it to local fastlane metadata:

```bash
ergo-aso asc pull-metadata --app-id 1234567890 --write
```

The pull merges:

- appInfo localizations: name, subtitle, privacy policy URL;
- version localizations: description, keywords, marketing URL, promotional
  text, support URL, and release notes.

Without `--write`, nothing is written locally. Different existing local files
are never replaced without `--force`. Changed existing files are backed up
under `.ergo-aso/backups/remote-metadata/<timestamp>/`, replacements are
atomic, and the remote response snapshot is stored under
`.ergo-aso/remote/<app-id>-latest.json`.

Select an explicit version/state when needed:

```bash
ergo-aso asc pull-metadata \
  --app-id 1234567890 \
  --version 2.1.0 \
  --app-info-id 987654321 \
  --write
```

This command only reads App Store Connect. It never changes remote listing
state.

## Push local metadata changes

Preview the exact remote differences:

```bash
ergo-aso asc push-metadata --app-id 1234567890 --json
```

Nothing is sent in dry-run mode. Ergo compares non-empty local fastlane fields
with the selected remote appInfo/version localization snapshot and plans PATCH
requests only for existing localization resources.

Explicitly apply and read back:

```bash
ergo-aso asc push-metadata \
  --app-id 1234567890 \
  --version 2.1.0 \
  --apply \
  --json
```

Before sending, local character limits are checked. The tool never creates
missing localization resources; such locales/fields appear under `skipped`.
After PATCH requests, Ergo fetches fresh remote state and compares every
intended attribute with the value read back. Results are saved under
`.ergo-aso/remote/<app-id>-push-latest.json`.

Remote updates remain resource-specific:

- appInfoLocalizations: name, subtitle, privacy policy URL;
- appStoreVersionLocalizations: description, keywords, marketing URL,
  promotional text, support URL, release notes.

It does not touch screenshots, pricing, review state, or availability. Name,
subtitle, keywords, and description generally belong to a new app version;
promotional text can update in place. Follow the release-state rules in the
metadata/submission playbooks.

## Read-only requests

Get one API resource and print formatted JSON:

```bash
ergo-aso asc get '/v1/apps?limit=200'
```

Follow all pagination links and merge `data`:

```bash
ergo-aso asc get '/v1/apps?limit=200' --all
```

Save a large response to a file:

```bash
ergo-aso asc get '/v1/apps?limit=200' --all --output asc-apps.json
```

Pagination links are followed only when they are HTTPS links to
`api.appstoreconnect.apple.com`. Local paths must begin with `/v1/`, `/v2/`,
or `/v3/` and may not contain parent traversal.

## Mutation dry-run

Write the exact API JSON body to a local file, then preview:

```bash
ergo-aso asc request PATCH /v1/appInfoLocalizations/123 \
  --body-file patch.json
```

The dry run validates:

- HTTP method and API path;
- JSON body syntax and the 5 MB safety limit;
- mutation summary keys/type/id.

No credentials are loaded and no request is sent without `--apply`.

## Explicit apply and read-back

```bash
ergo-aso asc request PATCH /v1/appInfoLocalizations/123 \
  --body-file patch.json \
  --verify-path /v1/appInfoLocalizations/123 \
  --apply \
  --output mutation-result.json \
  --json
```

`--verify-path` is validated **before** the mutation is sent, preventing a
successful write followed by a rejected read-back URL. After apply, Ergo sends
a separate GET and includes its response under `readback`.

If `--apply` is passed without `--verify-path`, Ergo marks the result:

```text
readback_performed: false
warning: ... NOT been read back
```

A successful GET proves the read-back request ran; the calling workflow must
still compare the returned values with the intended state.

## HTTP and credential behavior

- JWTs use `ES256`, the configured key ID, issuer ID, and
  `appstoreconnect-v1` audience, expiring within 20 minutes.
- The JWT is cached only in process memory.
- HTTP 429 responses and transient GET 5xx responses receive bounded
  exponential retries.
- Mutation 5xx responses are not blindly retried because a server error does
  not prove the write failed.
- API error details are surfaced without request headers or private-key data.
- Absolute request URLs are accepted only for the App Store Connect API host.

## Relationship to `scripts/asc.rb`

The original Ruby helper remains in the skill for compatibility and for
minimal dependency environments. New workflows should use `ergo-aso asc`
because it adds dry-run safety, pagination, read-back capture, permission
checks, bounded retries, and consistent JSON output.

The generic command remains low-level. Resource-specific workflows must still
follow the submission checklists and read back every intended field.

