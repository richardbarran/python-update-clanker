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
uv run --no-project --with jsonschema --with markdown-it-py --with "packaging>=24.2" --with tomlkit \
  python -m unittest discover -s tests -v
```

Without uv, `python3 -m unittest discover -s tests -v` skips the package review
tests and runs the rest.
