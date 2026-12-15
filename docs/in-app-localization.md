# Localize Xcode String Catalogs

`ergo-aso localize xcstrings` is the executable top-up workflow for Xcode
String Catalogs (`.xcstrings`). It translates only missing values through the
configured DeepSeek/OpenAI-compatible provider, preserves existing work and
catalog structure, validates placeholders, and writes atomically with a backup.

## Preview

Target one or more Xcode locale codes:

```bash
ergo-aso localize xcstrings MyApp/Localizable.xcstrings \
  --locale de,fr,ja
```

ASC-style locale codes are accepted and mapped for Xcode (`de-DE` → `de`,
`zh-Hans` stays `zh-Hans`, `pt-BR` stays `pt-BR`). Use `--all` to target all
supported Xcode locales represented by Apple's current metadata locale set.

If `path` is a directory, Ergo recursively processes every `.xcstrings` file
found there:

```bash
ergo-aso localize xcstrings MyApp --locale de,fr,ja --write
```

Preview is the default and changes no file.

## Merge safety

The command reads `sourceLanguage` from each catalog. For a source value it
uses:

1. the source-language `stringUnit.value` when present;
2. otherwise the catalog key, which is how many Xcode catalogs represent
   source literals.

For every target locale, Ergo computes the missing values independently.
Existing non-empty translations are **never replaced**.

`--repair-identical` is the explicit exception: it treats an existing target
value identical to the source as untranslated and repairs it. This supports the
top-up rule that `"Statistics" = "Statistics"` is not proof of translation.

Entries containing plural or device `variations` are listed under `skipped` and
left byte-for-byte untouched. Automatic variation translation is intentionally
not attempted because changing category sets incorrectly can corrupt plural
rules.

## Validation

Before merge, every returned UI string is checked independently:

- the provider returned a string for every requested id;
- the translation is non-empty;
- line-break count is unchanged;
- printf placeholders (`%@`, `%d`, `%1$d`, `%lld`, and related forms) have
  identical counts/types; positional reordering with positional forms is
  accepted;
- URLs, emails, and protected atoms are byte-identical;
- numeric literals are preserved;
- Unicode replacement characters are not introduced.

An identical source/target value is recorded as a warning rather than an error
so valid cognates such as “OK” or “Pro” can survive.

By default `--write` is atomic per catalog: if any locale or string fails, that
catalog is not changed. Use `--partial` only when you explicitly want validated
locales merged despite failures elsewhere.

## Backup and write

With `--write`, Ergo:

1. deep-copies the parsed catalog;
2. adds or repairs only validated `stringUnit` values;
3. writes the original catalog as a backup under
   `.ergo-aso/backups/xcstrings/<UTC timestamp>/`;
4. writes the updated JSON to a temporary sibling file;
5. atomically renames it over the catalog;
6. stores a summary manifest under `.ergo-aso/localizations/`.

Comments, extraction states, source language, version, existing locales,
variations, and unrelated catalog metadata are preserved.

## Glossary and batching

Pass the same sense/terminology glossary format used by metadata translation:

```bash
ergo-aso localize xcstrings MyApp \
  --locale de,fr \
  --glossary ./translation-glossary.json \
  --brand "Glow Up" \
  --batch-size 60 \
  --concurrency 4
```

Strings are grouped into stable ids and translated in batches of at most 100.
Locale jobs run concurrently; batches within one locale are ordered for
consistent register. Comments from the String Catalog are supplied as context.

Existing shipped translations are also used automatically as local anchors.
For each batch, Ergo selects up to 24 source/target examples—prioritizing
entries that share searchable terms with the new copy, then a few short
register anchors when there is no overlap. The prompt instructs the model to
match their terminology and register without copying irrelevant examples or
blindly inheriting a bad translation. This reduces vocabulary drift and costs
no extra API request.

Provider configuration, key files, environment variables, privacy behavior,
and JSON-mode fallback are shared with [metadata translation](translation.md).

## After writing

Ergo does not wrap hardcoded Swift literals or build the Xcode project from
this command. After a merge, build every app/extension target with Xcode or
`xcodebuild` and test runtime localization as described in the Codex
localization playbook.

## Audit existing catalogs

Existing shipped translations can be checked without translating or writing:

```bash
ergo-aso audit xcstrings MyApp --json
ergo-aso audit xcstrings Localizable.xcstrings --strict
```

The audit checks every existing non-source `stringUnit` value against its
source for:

- format placeholder parity and malformed protected atoms;
- URL/email/number/line-break preservation;
- empty strings and Unicode corruption through the shared validator;
- values identical to the source (`same_as_source` warnings, with a small
  cognate whitelist).

Plural/device variations and non-stringUnit representations are reported as
skipped. Errors fail the command; `--strict` also fails on warnings. Preflight
runs this read-only integrity check alongside coverage counts.

