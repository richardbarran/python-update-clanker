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

Run the following checks from the repository root. The plugin contains the
shared project configuration and lock so both ship with marketplace installs.

```sh
plugin=plugins/python-update-clanker
uv run --project "$plugin" --locked --no-build --group dev ruff check --config "$plugin/pyproject.toml" "$plugin/bin" "$plugin/src" tests
uv run --project "$plugin" --locked --no-build --group dev ruff format --check --config "$plugin/pyproject.toml" "$plugin/bin" "$plugin/src" tests
```

Use Python 3.10-compatible type hints on all plugin functions and methods.
Give each public function and method a short docstring describing its purpose.
Ruff checks docstring coverage (D102 and D103) and pytest conventions (PT).
Tests are exempt from mandatory type hints and docstrings.

Aim for at most 1,000 lines per Python file, including tests. When a file
grows beyond that, look for a cohesive responsibility to extract. Keep related
code together when splitting would make maintenance harder.

## Type checking

Run mypy with the optional changelog group on Python 3.10.

```sh
plugin=plugins/python-update-clanker
uv run --project "$plugin" --locked --no-build --python 3.10 --group dev --group changelog \
  python -m mypy --config-file "$plugin/pyproject.toml" "$plugin/bin" "$plugin/src"
```

## Validation

With Claude Code installed, validate both manifests from the repository root.

```sh
claude plugin validate .
claude plugin validate ./plugins/python-update-clanker
```

Add or update tests for new features, behavior changes, and bug fixes.
Run the complete test suite before submitting changes.

Run the complete suite from the repository root. The tests use local
fixtures and need no installed upgrade tools.

```sh
plugin=plugins/python-update-clanker
uv run --project "$plugin" --locked --no-build --group dev python -m pytest -c "$plugin/pyproject.toml" tests -v
```

CI uses Python 3.10 with uv 0.13.8 and Python 3.14 with the latest uv.
Pass `--python 3.10` or `--python 3.14` before `--group dev` to select an interpreter.

## Dependency lock

Keep runtime pins and the optional dev and changelog groups in the plugin
project. Update the pin, run `uv lock --project plugins/python-update-clanker --no-build`
and review all lock changes. Ship the lock with the plugin. Stop on missing
wheels or lock errors. Keep the consuming project's uv settings in effect
for all operations on its dependencies.
