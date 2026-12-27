# Contributor instructions

## Python style

Annotate plugin functions and methods and give public ones short docstrings.
Aim for at most 1,000 lines per Python file. Investigate splitting larger files.
Run the [Ruff checks](docs/contributing.md#python-style) and
[mypy](docs/contributing.md#type-checking) before submitting Python changes.

## Testing

Add or update pytest tests for new features, behavior changes, and bug fixes.
Run the complete test suite before submitting changes. Use the uv command in
[the contributing guide](docs/contributing.md#validation) to include the
package review tests.

## Plugin version on push

When the user asks to push code, check the commits that will be
pushed. If they change shipped plugin code or skills, include one version bump
in the push. Use the version the user requests, or increment the patch version
by default. If the outgoing commits already contain the intended bump, use it.

Set the same version in the project and both manifests.

- `plugins/python-update-clanker/pyproject.toml` (refresh `uv.lock` too)
- `plugins/python-update-clanker/.codex-plugin/plugin.json`
- `plugins/python-update-clanker/.claude-plugin/plugin.json`

Verify that both manifests parse as JSON and declare the same version. Commit
the bump before pushing. Documentation-only pushes do not require a bump.
