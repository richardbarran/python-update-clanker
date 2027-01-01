# Python Update Clanker

Modernize Python and Django code, find deprecation warnings, and fix them in reviewable groups with Codex or Claude Code.

For uv applications, dependency checks require [exact pins for all direct dependencies](docs/exact-pins.md).

To find available updates without an agent, [list direct dependency candidates](docs/list-candidates.md) in Markdown or JSON.

The dependency skills share the [`dependency-update` CLI](docs/update-application-dependencies.md#dependency-update-cli).
Run `python3 "$plugin/bin/dependency_update.py" --help` with `plugin` set to the absolute plugin root.

## Choose a skill

### `maintain-project` — Find a starting point

Use this when planning an upgrade or returning to a project after a while. The guide explains which skills apply to your project and can coordinate mechanical rewrites when you ask it to run them.

### `update-application-dependencies` — Update a uv application

Review direct dependency updates one at a time, then approve a separate batch of transitive changes.
Choose manual approval or opt in to automatic approval for this run.
The skill runs the project's tests before committing approved changes.
See the [application update workflow](docs/update-application-dependencies.md).

### `update-library-dependencies` — Update a published uv library

Confirm the Python and optional Django test matrix, review proposed lower bounds,
and test minimum and latest versions on each supported combination.
See the [library workflow](docs/library.md). A lockfile is optional.

### `review-dependency-update` — Review a dependency update

Dependency discovery and review require uv 0.13.8 or later and a current `uv.lock`.
For pip-tools projects, [keep a separate installation of 0.4.7](docs/legacy-pip-tools.md).

Give the skill a PyPI distribution name and an optional target.

- `review-dependency-update django` looks for the latest stable update uv can resolve under the project's declared constraints.
- `review-dependency-update django next` reviews the next stable release in version order, even if it conflicts with the lock.
- `review-dependency-update django next-compatible --max-update patch` reviews the first stable patch release that resolves.
- `review-dependency-update django 5.2.1` reviews that exact version if it is newer than the locked version and has a non-yanked PyPI file.

For `next`, `next-compatible` and exact targets, the dry run can relax the requested dependency's version bounds. The report lists any resulting companion changes with their versions. The skill reviews release notes for the requested dependency and offers to show them with the report.

Add `--json` to request a structured review from the skill. For example,
use `review-dependency-update django 5.2.1 --json`. The response includes a verdict, proposed dependency changes, and a Markdown report.
See the [response specification and examples](docs/review-dependency-update.md)
and [JSON Schema](plugins/python-update-clanker/schemas/review-dependency-update.json).

If the skill cannot find release notes, the report explains why.

Reviewing a package can run its build backend. See
[security guidance for dependency reviews](docs/review-dependency-update.md#security).

**uv projects only:** [Check pre-approved companion updates](docs/check-companion-changes.md)
against a reviewed proposal and a scratch lockfile. The caller manages approval
and applies the changes.

#### Limit updates by dependency

In the application’s `pyproject.toml`, set the largest update to
consider for each dependency. Unlisted dependencies have no update ceiling.

```toml
[tool.python-update-clanker.allowed-updates]
django = "patch"
pillow = "minor"
```

This keeps Django on its current major and minor, and Pillow on its current
major. See [update policies](docs/review-dependency-update.md#update-policies).

#### Optional release cooldown

To defer reviews of recent PyPI releases, add this setting to the target
project's `pyproject.toml`. It applies to the requested dependency and companion changes.

```toml
[tool.uv]
exclude-newer = "3 days"
```

Run `uv lock` after changing the setting. If migrating, remove the old
`cooldown-hours` key and stop passing plugin cooldown flags.
See [cooldown behavior and uv settings](docs/review-dependency-update.md#release-cooldown).

### `run-pyupgrade` — Modernize Python source

The `run-pyupgrade` skill runs [pyupgrade](https://github.com/asottile/pyupgrade) on your project and guides you through reviewing and validating the changes. Pyupgrade automatically rewrites Python source to use newer syntax and standard-library APIs based on the oldest Python version your project supports. Use it when you raise your minimum Python version or want to modernize code for the version you already support. For example, if your project supports Python 3.10 and you run the tool on 3.12, choose 3.10.

| Older code | Possible rewrite |
| --- | --- |
| `"Hello, {}".format(name)` | `f"Hello, {name}"` |
| `typing.Optional[str]` | `str \| None` |

### `run-django-upgrade` — Update Django API usage

For projects that use Django, the skill runs [django-upgrade](https://github.com/adamchainz/django-upgrade) on your project and guides you through reviewing and validating the changes. Django-upgrade rewrites Django-specific code to use newer APIs based on the oldest Django version the upgraded code must support. Use it when raising your minimum Django version or cleaning up deprecated API usage for the versions you already support. For example, if your library supports Django 4.2 and 5.0, target 4.2. The tool enables its version-specific rewrite rules up to and including the target.

| Older code | Possible rewrite |
| --- | --- |
| `url(r"^reports/$", views.reports)` | `path("reports/", views.reports)` |
| `force_text(value)` | `force_str(value)` |

See the [django-upgrade fixer reference](https://django-upgrade.readthedocs.io/en/stable/fixers.html) for the supported rewrites.

### `scan-deprecations` — Find warnings during tests

Run the project's documented full serial test suite and get a Markdown report of the deprecation warnings it emits. The report groups repeated warnings and identifies likely source locations. Use it to get a baseline before upgrading or to see what the suite still warns about after mechanical rewrites.

### `fix-deprecations` — Work through a warning report

Start from an existing report. The skill traces the causes, proposes a reviewable scope, fixes project-owned calls, and reruns tests to check that the warnings have gone away. This lets you scan once and work through large reports in batches. For warnings caused by dependencies, it identifies the package and asks before changing versions.

## Install the plugin

Applying rewrites requires Git, Python 3.9 or later, and `pipx` on PATH in the environment where the agent runs.
For repeatable rewrites, see [using reviewed wheels with pipx](docs/pipx-reproducibility.md).

### Codex

Register the GitHub marketplace and install the plugin.

```sh
codex plugin marketplace add richardbarran/python-update-clanker
codex plugin add python-update-clanker@python-maintenance
```

Open Codex in the target checkout and type `$` to choose a skill, for example `python-update-clanker:maintain-project`.

### Claude Code

```sh
claude plugin marketplace add richardbarran/python-update-clanker
claude plugin install python-update-clanker@python-maintenance
```

Open Claude Code in the target checkout. Type `/` and select a skill, for example `/python-update-clanker:maintain-project`.

## Update the plugin

If you installed the plugin from GitHub, run the commands for your client and then start a fresh session in your target checkout.

### Codex

```sh
codex plugin marketplace upgrade python-maintenance
```

### Claude Code

```sh
claude plugin marketplace update python-maintenance
claude plugin update python-update-clanker@python-maintenance
```

## Project rules

An optional **Upgrade rules** section in the target project's AGENTS.md can record custom path exclusions, documented check commands, tool order, and review preferences. The skill can also follow existing runbooks and contributor docs.

For fixer-by-fixer review, select `python-update-clanker:run-django-upgrade` and ask to review each fixer separately. The skill pauses when a fixer changes files so you can review and validate the diff before continuing.

## Contributing

See the [contributing guide](docs/contributing.md) for local setup and test instructions.

## License

[MIT](LICENSE)
