# Scan hardcoded Swift UI literals

For projects with little or no localization, Ergo includes a conservative
read-only scanner for user-visible Swift literals:

```bash
ergo-aso localize scan-swift MyApp --json
ergo-aso localize scan-swift MyApp --output swift-scan.json
```

The scanner recognizes string-literal arguments at common SwiftUI/UIKit entry
points:

- `Text`, `Button`, `Label`, `TextField`, `SecureField`, `Toggle`
- `LocalizedStringKey`
- `navigationTitle`, `navigationBarTitle`
- `alert`, `confirmationDialog`, `accessibilityLabel`

It reports relative file path, line, column, API, raw literal, decoded text,
and whether interpolation requires manual format-string conversion.

## What it skips

- line and block comments;
- `Image("clock.fill")` resource/SF Symbol identifiers;
- `Text(verbatim:)`;
- first-argument literals that do not begin directly with a double-quoted
  string;
- excluded dependency/build directories such as `.build`, `Pods`, `Carthage`,
  `DerivedData`, `node_modules`, `.git`, and `.ergo-aso`.

## Interpolated strings

Swift interpolation such as:

```swift
Text("Hello \(name)")
```

is marked `interpolated: true` and
`requires_manual_format_conversion: true`. Ergo does not mechanically rewrite
it: choose `String(localized:)`, a format string, or the project's existing
localization helper according to surrounding types and arguments.

Plain-string candidates are grouped into `unique_literals` for review and
glossary/context building. The scan does not prove that a literal should be
translated—brand names, product codes, and deliberate technical literals need
human/product decisions.

## Preflight integration

Preflight runs the scan and reports:

- `PASS` when Swift files exist and no direct candidates were found;
- `WARN` with up to 30 examples when hardcoded candidates remain;
- `INFO` when the workspace contains no Swift source.

The scanner never edits source, creates keys, or claims full Swift AST
accuracy. It is a conservative discovery aid before the wrapping/bootstrap
workflow in the in-app localization playbook.

