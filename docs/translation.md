# Batch metadata translation through an API

The Codex skill can translate metadata with Codex itself, but Ergo also ships
an executable batch translator for DeepSeek or any OpenAI-compatible Chat
Completions API. It is preview-first, validates every locale independently, and
writes no files unless `--write` is explicit.

## Configure a provider

Example `~/.ergo-aso/config.json`:

```json
{
  "translation": {
    "engine": "deepseek",
    "api_key_path": "~/.ergo-aso/deepseek-key",
    "base_url": "https://api.deepseek.com",
    "model": "deepseek-chat"
  }
}
```

For an OpenAI-compatible endpoint:

```json
{
  "translation": {
    "engine": "openai",
    "api_key_path": "~/.ergo-aso/provider-key",
    "base_url": "https://api.openai.com/v1",
    "model": "gpt-4.1-mini"
  }
}
```

Keep the key file private (`chmod 600`). The key or provider credentials are
never included in translation results, manifests, or CLI errors. `--key-file`,
`--base-url`, `--model`, and `--provider` override the config for one run.
`DEEPSEEK_API_KEY`, `OPENAI_API_KEY`, `ERGO_TRANSLATION_API_KEY`, and the other
`ERGO_TRANSLATION_*` environment variables are also supported.

## Preview first

Translate one or several locales from the existing fastlane source directory:

```bash
ergo-aso translate \
  --source-locale en-US \
  --locale de-DE,fr-FR,ja
```

This previews the result and writes nothing. `ergo-aso translate --all`
targets the other 49 supported App Store locales.

The source fields are read from:

```text
fastlane/metadata/en-US/name.txt
fastlane/metadata/en-US/subtitle.txt
fastlane/metadata/en-US/keywords.txt
fastlane/metadata/en-US/promotional_text.txt
fastlane/metadata/en-US/description.txt
```

`name` and `description` are required; optional files that are absent from the
source are not invented.

## Validate and write

```bash
ergo-aso translate --locale de-DE,fr-FR,ja --write
```

Every locale is processed independently and can run concurrently
(`--concurrency 4` by default). Before any file is written, Ergo validates:

- the requested locale is one of Apple's supported metadata locales;
- every returned field is present and a string;
- hard character limits for all five metadata fields;
- URLs, emails, and printf placeholders survive byte-identically;
- numbers and Apple product names survive;
- no Unicode replacement character is present;
- keyword entries are non-empty and comma-separated without wasted spaces.

All locale results are held until translation finishes. With `--write`, the
default is atomic at the batch level: if any locale fails, no files are written.
Use `--partial` only when you explicitly want validated locales written despite
failures elsewhere.

Existing target files with different content are never replaced unless
`--force` is passed. File replacements use a temporary file and atomic rename.
A local manifest is stored at
`.ergo-aso/translations/<source-locale>-latest.json`.

## Glossary and sense context

Pass a JSON glossary so domain words are translated in the app's intended
sense:

```json
{
  "macro": {
    "default": "Nutrition target, not a programming macro",
    "de-DE": "Nährstoffziel, keine Programmiersprache",
    "fr-FR": "objectif nutritionnel, pas une macro de programmation"
  },
  "log a meal": "Record a meal in a food diary, never a tree trunk or sign-in"
}
```

```bash
ergo-aso translate \
  --locale de-DE,fr-FR \
  --glossary ./translation-glossary.json \
  --brand "Glow Up"
```

Locale-specific values are supplied to that locale's prompt. A plain string is
shared across locales as a sense instruction.

## Prompt contract

Each locale receives the source fields, target language, hard limits, brand
context, applicable glossary, and an exact output schema. The system prompt
requires strict JSON, search-led name/subtitle adaptation, truthful keyword
adaptation, meaning-based description translation, protected symbols, and no
invented pricing or claims.

The response parser accepts plain JSON or one fenced JSON block. Invalid,
truncated, or non-text responses fail that locale and never reach disk.

## Privacy

This command sends the source listing text and glossary to the selected API
provider. API keys stay in the local request authorization header. Do not use
this command for source text that cannot be sent to that provider; use the
Codex workflow or translate manually instead.

## Codex engine

`engine: "codex"` remains the zero-API-key default for the Codex skill. The
standalone `translate` command intentionally requires a configured HTTP
provider; pass `--provider deepseek` or `--provider openai` to override a
Codex-engine config.

