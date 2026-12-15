# Contributing to Ergo ASO

Ergo ASO is a local-first ASO workbench and Codex skill. Contributions are
welcome when they keep the tool explainable, portable, and safe by default.

## Core invariants

1. Never relabel public Apple signals as measured demand.
2. Preserve provider/source names and confidence through every transformation.
3. Preview before writing; replace existing local files only explicitly.
4. Never send a remote mutation without an explicit apply flag.
5. Verify writes with a fresh read-back and report mismatches.
6. Keep credentials out of stdout, manifests, errors, tests, and Git.
7. Keep reports/dashboards self-contained unless the user explicitly chose a
   network-backed feature.

## Development

Python 3.10+ and the standard library are enough for the core tests:

```bash
PYTHONPATH=plugins/ergo-aso/skills/ergo-aso python3 -m unittest discover -s tests -v
```

Run static shell/build checks:

```bash
bash -n install.sh bin/ergo-aso \
  plugins/ergo-aso/skills/ergo-aso/scripts/ergo-aso \
  plugins/ergo-aso/skills/ergo-aso/scripts/check_setup.sh
python3 -m pip wheel --no-deps --wheel-dir /tmp/ergo-wheel .
bash scripts/smoke_release.sh
```

The release smoke test builds a wheel, installs it into a clean virtual
environment, runs the offline demo through the installed `ergo-aso` console
script, and exercises the MCP initialize/list handshake.

## Adding a feature

- Put reusable logic in `plugins/ergo-aso/skills/ergo-aso/ergo_aso/`.
- Keep CLI parsing/output thin in `cli.py`.
- Add focused `unittest` coverage using temporary directories and injected
  transports—never real credentials or paid APIs.
- Add an MCP tool only when it is useful to external agents; keep preview as
  the default for writes.
- Document user behavior under `docs/` and update the skill/reference files
  when Codex workflows change.
- Add a `CHANGELOG.md` entry and align versions in `pyproject.toml`,
  `plugin.json`, and `ergo_aso/__init__.py`.

## Test requirements

New write workflows should test, where relevant:

- dry-run sends nothing;
- explicit apply is required;
- invalid input fails before any write/request;
- existing files/resources are preserved unless replacement is explicit;
- backups are byte-identical originals;
- file replacement is atomic;
- error messages contain no secret/token/key material;
- structured output reports partial failure honestly.

## Pull requests

Describe the user problem, safety model, and exact verification commands.
Keep unrelated refactors out of behavior changes. Do not commit generated
wheels, downloaded fonts, node_modules, local `.ergo-aso` state, or real
credentials.

