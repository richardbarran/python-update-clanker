# Python Update Clanker

Modernize Python and Django code, find deprecation warnings, and fix them in reviewable groups with Codex or Claude Code.

## Choose a skill

### `upgrade-guide` — Find a starting point

Use this when planning an upgrade or returning to a project after a while. The guide explains which skills apply to your project and can coordinate mechanical rewrites when you ask it to run them.

### `review-package-update` — Review a dependency upgrade

Give the skill a PyPI distribution name and an optional target.

- `review-package-update django` looks for the latest stable upgrade uv can resolve under the project's declared constraints.
- `review-package-update django bump` reviews the next stable release in version order, even if it conflicts with the lock.
- `review-package-update django 5.2.1` reviews that exact version if it is newer than the locked version and has a non-yanked PyPI file.

For `bump` and exact targets, the dry run can relax the requested package's version bounds. The report lists any resulting companion package changes with their versions. The skill reviews release notes for the requested package and offers to show them with the report. The review leaves the target environment and lockfile untouched.

Add `--json` to request a structured assessment from the skill. For example,
use `review-package-update django 5.2.1 --json`. The skill discovers dependency
files and returns a verdict, proposed package changes, and a Markdown report.
See the [response specification and examples](docs/review-package-update.md)
and [JSON Schema](plugins/python-update-clanker/schemas/review-package-update.json).

The skill also reviews projects that compile requirements with pip-tools. It passes each `.in` file to the helper, which checks it against the `.txt` file beside it.

```sh
uv run --script /path/to/bin/review_package_update.py django bump \
  --requirements requirements/prod.in --requirements requirements/dev.in
```

List a file before any that use its compiled output. Both kinds of project need uv installed.

When changelog discovery misses a release, the helper can fetch notes from a public GitHub release without a token. If that also fails, it reads the changelog shipped in the target version's source archive on PyPI, without extracting the archive or running its code. Any release still missing notes has a reason in the report.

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

### Codex

Register the GitHub marketplace and install the plugin.

```sh
codex plugin marketplace add richardbarran/python-update-clanker
codex plugin add python-update-clanker@python-maintenance
```

Open Codex in the target checkout and type `$` to choose a skill, for example `python-update-clanker:upgrade-guide`.

### Claude Code

```sh
claude plugin marketplace add richardbarran/python-update-clanker
claude plugin install python-update-clanker@python-maintenance
```

Open Claude Code in the target checkout. Type `/` and select a skill, for example `/python-update-clanker:upgrade-guide`.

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
