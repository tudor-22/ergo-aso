# Localize screenshot headings

The screenshot renderer reads translated text from `headings.json`. The
`ergo-aso localize headings` command fills missing locale arrays through the
configured OpenAI-compatible translation provider while preserving screenshot
order and existing translations.

## Input

`headings.json` maps App Store locales to ordered heading arrays:

```json
{
  "en-US": [
    "Track every calorie",
    "Sync with Apple Watch"
  ],
  "de-DE": [
    "Jede Kalorie erfassen",
    "Mit Apple Watch synchronisieren"
  ]
}
```

The source array defines screenshot count and order. Every replacement array
must contain exactly the same number of headings.

## Preview and write

```bash
ergo-aso localize headings headings.json \
  --source-locale en-US \
  --locale de-DE,fr-FR,ja
```

Preview is the default. Write validated arrays atomically:

```bash
ergo-aso localize headings headings.json \
  --source-locale en-US \
  --locale de-DE,fr-FR,ja \
  --write
```

Existing locale arrays are retained and skipped. `--replace-existing` allows
an existing locale to be regenerated, but only when its array length matches
the source. `--all` targets all other supported App Store metadata locales.

## Translation contract

Each locale receives:

- the full ordered source heading array;
- target locale/language and optional brand;
- glossary sense rules or locale-specific renderings;
- a strict `{"headings":[...]}` output schema.

The prompt treats headings as short marketing keyword statements, not literal
UI labels. It asks for local App Store vocabulary, meaning-based adaptation,
concise display copy, and natural casing. Apple product names, URLs, emails,
format placeholders, numbers, units, and explicit line breaks must survive.

Every returned heading is validated:

- exact array count and order;
- every entry is a non-empty string;
- placeholder/protected-atom parity;
- line-break count and numeric literal parity;
- Apple product names remain byte-identical;
- maximum 220 characters to avoid an unsafe renderer input.

Identical source/target headings are warnings so valid cognates or brand lines
are not rejected.

## Failure and overwrite safety

Locales are translated concurrently and validated independently. `--write` is
atomic at the file level by default: if any locale fails, `headings.json` is
unchanged. `--partial` explicitly permits validated locales to be written
despite failures elsewhere.

Before a write, Ergo saves the original file under
`.ergo-aso/backups/headings/<UTC timestamp>/`, writes a temporary sibling, and
atomically renames it over `headings.json`. A summary manifest is stored under
`.ergo-aso/localizations/`.

## Render afterward

After writing headings:

```bash
cd renderer
node render.js <project-dir>
```

Review the fit log for headings that shrink heavily. If a heading is too long
for large screenshot typography, tighten the source copy or adjust the glossary
and rerun with `--replace-existing --write`.

Provider configuration, key handling, environment overrides, privacy, retries,
and JSON-mode fallback are shared with [metadata translation](translation.md).

