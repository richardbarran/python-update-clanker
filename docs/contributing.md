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

Use Python 3.10-compatible type hints on all plugin functions and methods.
Give each public function and method a short docstring describing its purpose.
Ruff checks docstring coverage (D102 and D103) and pytest conventions (PT).
Tests are exempt from mandatory type hints and docstrings.

Aim for at most 1,000 lines per Python file, including tests. When a file
grows beyond that, look for a cohesive responsibility to extract. Keep related
code together when splitting would make maintenance harder.

## Type checking

Run the same mypy check as CI from the repository root.

```sh
uv run --no-project --python 3.10 --with-requirements requirements-typecheck.txt \
  python -m mypy plugins/python-update-clanker/bin
```

The pinned environment includes dependencies used by the standalone scripts.
Update the corresponding pins when changing their dependencies. Keep exceptions
local to the affected line and specify the mypy error code.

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

CI tests Python 3.10 with uv 0.13.8 and Python 3.14 with the latest uv. To reproduce either run locally,
add `--python 3.10` or `--python 3.14` after `--no-project`.

Use pytest assertions and fixtures for new tests. Use parameterisation for
independent cases and subtests for checks that share an expensive setup.

## Script locks

Commit each inline script's adjacent `.py.lock` file. After reviewing an
upgrade, regenerate its lock from the repository root, for example

```sh
uv lock --no-config --no-build --script plugins/python-update-clanker/bin/list_candidates.py --upgrade-package packaging
```

Check the lock diff and run the CI entry point checks. Keep the lock beside the
script when copying a plugin. A missing or stale lock or unavailable compatible
wheel should stop the command. Do not retry without the checks. The flags on
`uv run` apply to the plugin's tooling. The helpers run separate uv commands
in the consuming project to honour its configuration.
