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

## Third-party dependency review

Review new dependencies and upgrades before adopting them in the plugin.
Include runtime packages, the `dev` and `changelog` groups, build tools and
changes to transitive dependencies. Review external pipx tools separately
using the [reviewed wheels procedure](pipx-reproducibility.md).
This policy covers the plugin itself. Keep consuming projects' own uv settings
and approval rules in effect when reviewing their dependencies.

### Before running third-party code

1. Explain what the dependency provides and whether Python, uv or an existing
   dependency can already do the job. For upgrades, identify the reason for
   changing versions and compare the release with the last reviewed version.
2. Verify the distribution name, upstream repository and release tag. Check
   maintainer and publisher changes, release history and outstanding security
   reports. Give new or little-used projects extra scrutiny. Star counts alone
   cannot establish trust.
3. Inspect the published artifact without installing or importing it. Check its
   SHA-256 against the index and lock. Compare shipped code with the upstream
   tag and check the build and publishing workflow. Where available, verify
   [publisher attestations](https://docs.pypi.org/attestations/security-model/)
   against the expected repository and workflow. Record which artifacts and
   platforms you checked, including any native code you could not inspect.
4. Review installation hooks, import-time behaviour, subprocesses, file writes,
   network destinations and access to credentials. For a new or little-used
   project, inspect the full relevant source and its dependencies before a
   first trial. Defer adoption if you cannot explain sensitive behaviour,
   ownership changes or differences between source and release artifacts.

### Dependency lock and advisories

Keep direct pins in the distributed plugin's `pyproject.toml`. After editing
a pin, generate a candidate lock without building third-party source packages.
Run these commands from the repository root.

```sh
plugin=plugins/python-update-clanker
uv lock --project "$plugin" --no-build
git diff HEAD -- "$plugin/pyproject.toml" "$plugin/uv.lock"
uv lock --project "$plugin" --no-build --check
uv tree --project "$plugin" --locked --no-build --all-groups --universal
```

Trace every added, removed or changed package to its parent requirement.
Check sources, hashes, Python and platform markers, and all versions selected
on other interpreters. Investigate unexpected changes even when the version
number stayed the same. Stop on missing wheels or lock errors.

Check [known advisories and adverse project statuses](https://docs.astral.sh/uv/reference/cli/#uv-audit)
with network access. The command includes optional dependency groups by default.

```sh
uv audit --project "$plugin" --locked --no-build
```

Record each finding and how it affects the plugin. If the service is
unavailable, record the check as incomplete and retry or consult the relevant
advisory sources before adoption. A clean advisory result cannot rule out
malicious code.

### Validation and review record

After static review, run the first trial in a disposable environment without
tokens, personal files or production access. A virtual environment alone
does not restrict access to the host. Run the [validation checks](#validation)
on both supported CI interpreters and exercise affected commands, including
the separate changelog interpreter when applicable.

Summarise the decision in the change description. Include the versions and
reason for the change, source and artifact evidence, transitive changes,
advisory results, tests and remaining uncertainties. Hold the change if
material concerns remain unresolved. Commit the reviewed lock with the
project metadata.
