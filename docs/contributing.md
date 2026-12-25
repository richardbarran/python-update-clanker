# Contributing

## Local development

To install from a local checkout, register its absolute path as the marketplace source.

```sh
codex plugin marketplace add /absolute/path/to/python-update-clanker
codex plugin add python-update-clanker@python-maintenance
```

For Claude Code, load the local plugin when starting a session in the target project.

```sh
claude --plugin-dir /absolute/path/to/python-update-clanker/plugins/python-update-clanker
```

## Python style

Use Ruff for the plugin scripts and tests. The formatter targets 120 characters
and prefers single quotes. To sort imports, apply safe fixes and format the code, run

```sh
uvx ruff@0.17.8 check --fix plugins/python-update-clanker/bin tests
uvx ruff@0.17.8 format plugins/python-update-clanker/bin tests
```

Before submitting Python changes, review the diff and run both checks from the repository root.

```sh
uvx ruff@0.17.8 check plugins/python-update-clanker/bin tests
uvx ruff@0.17.8 format --check plugins/python-update-clanker/bin tests
```

## Validation

With Claude Code installed, validate both manifests from the repository root.

```sh
claude plugin validate .
claude plugin validate ./plugins/python-update-clanker
```

Add or update tests for new features, behavior changes, and bug fixes.
Run the complete test suite before submitting changes.

Run the following command from the repository root. The package review tests
need uv and the helper's dependencies, which uv downloads on the first run.
The tests themselves use no network access or installed upgrade tools.

```sh
uv run --no-project --with pytest==9.2.0 --with jsonschema --with markdown-it-py --with "packaging>=26.4" --with tomlkit \
  python -m pytest -v
```

CI runs the suite on Python 3.10 and 3.14. To reproduce either run locally,
add `--python 3.10` or `--python 3.14` after `--no-project`.

Use pytest assertions and fixtures for new tests. Use parameterisation for
independent cases and subtests for checks that share an expensive setup.
