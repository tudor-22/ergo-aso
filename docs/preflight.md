# Release-readiness preflight

`ergo-aso preflight` is a read-only audit that connects every stage of the
workspace. It does not call Apple, a translation provider, or Fastlane, and it
does not modify metadata, catalogs, pricing, or submission state.

```bash
ergo-aso preflight --country us --locale en-US,de-DE,fr-FR
```

The result is `PASS`, `WARN`, or `FAIL`:

- **FAIL** — at least one hard structural check failed;
- **WARN** — no hard failure, but a material gap or opportunity remains;
- **PASS** — every automated check for the selected workspace passed.

The command exits nonzero for `FAIL`. Use `--strict` to exit nonzero for
`WARN` as well.

## Checks

### Project

- `.ergo-aso/project.json` exists or safe defaults are in use.
- Project app ID is configured.

### Research provenance

- A snapshot exists for the selected Storefront.
- Candidate count and `measured` / `mixed` / `public-signals` totals.
- Whether measured popularity covers at least half the snapshot.
- Provider source names are retained.

A public-only snapshot remains useful, but is a warning rather than being
mislabeled measured.

### Metadata

- fastlane metadata root exists.
- The deterministic metadata audit has zero errors.
- Every selected locale has non-empty required `name` and `description` files.
- When research and brand are configured, the current listing is compared with
  the planner. A positive coverage opportunity is reported as a warning.

### Screenshots

If `headings.json` exists:

- the source-locale heading array exists;
- every selected locale has the same number of headings;
- missing selected heading locales are warnings;
- local rendered PNG output is checked under `out/<locale>/`.

If no `headings.json` exists, this area is informational rather than a failure.

### In-app String Catalogs

Every `.xcstrings` outside `.git` and `.ergo-aso` is inspected using the same
non-destructive plan as `localize xcstrings`:

- selected ASC locales are mapped to Xcode locales;
- missing string counts are reported per catalog and locale;
- plural/device variations are skipped exactly as in the writer;
- malformed catalogs are hard failures.

Missing translations are warnings because in-app localization can be a
separate release track. No catalog is modified.

The same area includes a conservative read-only Swift scan for hardcoded
literal arguments at common SwiftUI/UIKit call sites. Direct candidates and
interpolated strings requiring manual format conversion are counted; findings
are warnings, not automatic proof that each literal should be localized.

## Reports

Write a Markdown report:

```bash
ergo-aso preflight --locale en-US,de-DE --output preflight.md
```

Write machine-readable JSON:

```bash
ergo-aso preflight --locale en-US,de-DE --output preflight.json --json
```

JSON includes structured check data such as missing locales, missing String
Catalog counts, audit findings, source names, and the complete manual-steps
list.

## Manual steps always remain

Preflight cannot:

- publish the App Privacy survey;
- prove every Age Rating UI question is answered;
- attach IAPs to the first version;
- upload IAP review screenshots;
- confirm every App Store icon/screenshot slot;
- answer the regulated medical-device question;
- submit for review.

Those actions stay in the report's `manual_steps` list. Automated PASS means
the inspected local artifacts are structurally ready; it is not Apple approval
and does not prove semantic translation quality.

