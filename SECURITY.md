# Security policy

## Supported versions

Security fixes are applied to the current release series. The repository is
currently in the `2.0.x` line.

## Reporting a vulnerability

Do not open a public issue containing credentials, private keys, account data,
or an exploit. Use GitHub's private vulnerability reporting for this repository
when available, or contact the maintainer through the address on
[tudoriustin.com](https://tudoriustin.com).

Include the affected version, command/tool, impact, and a minimal reproduction
using synthetic credentials.

## Credential locations

Ergo expects long-lived credentials outside project repositories:

```text
~/.ergo-aso/AuthKey.p8              App Store Connect private key
~/.ergo-aso/apple-ads-private-key.pem
~/.ergo-aso/config.json             identifiers and local key paths
~/.ergo-aso/<translation-key-file>
```

Private key files must not have group/other permissions (`chmod 600`).
Generated client-secret JWTs and access tokens are held only in process
memory. The translation API key is sent only to the provider endpoint selected
by the user.

## Network behavior

The local research, planning, dashboard, demo, preflight, pricing-plan, and
catalog-audit workflows make no Ergo-operated network requests.

Network requests occur only when the user invokes an appropriate feature:

- public App Store search/autocomplete/lookup;
- Apple Ads Platform API;
- the selected OpenAI-compatible translation endpoint;
- App Store Connect API.

MCP is stdio-only and opens no listening port. The offline dashboard enforces a
Content Security Policy with `connect-src 'none'`.

## Local state and backups

`.ergo-aso/` is automatically ignored by Git inside an initialized workspace.
It contains local research, plans, manifests, and backups. Treat it as project
data: it may contain private listing copy, internal product names, or imported
provider metrics, but Ergo does not write API keys into it.

Reports and manifests intentionally exclude API keys and access tokens.

## Remote write safety

- App Store Connect mutations are dry-run without explicit apply.
- Read-back paths are validated before a write.
- Remote metadata push uses fresh read-back state and reports mismatches.
- Apple Ads integration only reads suggestion/insight endpoints.
- Translation and String Catalog writers preview by default, preserve existing
  values unless replacement is explicit, and back up changed files.

## Dependency surface

The Python core uses the standard library. OpenSSL is invoked for local ES256
signing. Optional renderer features require Node, Playwright, and downloaded
OFL fonts; App Store Connect automation may also use the documented Ruby/
Fastlane helpers.

