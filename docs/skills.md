# Skill guide

[Select a skill in Codex or Claude Code](getting-started.md#install-the-plugin) from the project root.
Use the names below with your client's plugin prefix.

| Task | Skill |
| --- | --- |
| Plan or coordinate application maintenance and upgrades | [`maintain-project`](#maintain-project) |
| Inspect supported versions or plan a migration | [`change-supported-versions`](#change-supported-versions) |
| Update application pins | [`update-application-dependencies`](#update-application-dependencies) |
| Review library lower bounds | [`update-library-dependencies`](#update-library-dependencies) |
| Review one dependency | [`review-dependency-update`](#review-dependency-update) |
| Modernize Python syntax | [`run-pyupgrade`](#run-pyupgrade) |
| Modernize Django API calls | [`run-django-upgrade`](#run-django-upgrade) |
| Find warnings during tests | [`scan-deprecations`](#scan-deprecations) |
| Resolve reported warnings | [`fix-deprecations`](#fix-deprecations) |

## `maintain-project`

Ask for a plan to see which steps apply without running them. Ask to run
[application maintenance](workflows/application-maintenance.md) to coordinate
rewrites, warning fixes, dependency updates and validation. Each skill keeps
its own approval and commit rules.

For an [application upgrade](workflows/application-upgrade.md), the coordinator
pauses while you change supported versions. To resume, provide the previous
summary and identify any changes since then. The coordinator verifies the
checkout before continuing. For library requirements it uses the
[library workflow](workflows/library-maintenance.md).

## `change-supported-versions`

Use this read-only skill at the root of a single uv application, with or
without Django. Choose a request based on the decision you need to make.

| Goal | Example request |
| --- | --- |
| Inventory | Which Python versions do we promise, test and deploy? Show where each value comes from. |
| Evaluate a target | Can we add Python 3.13 to CI while keeping our current minimum and Django series? |
| Compare options | Recommend a migration path for Python and Django that fits our deployment environment. |

The skill compares project settings with available release and compatibility
evidence. A migration plan identifies affected files, intermediate versions,
external work, blockers and checks to run. The report stays in the conversation.
The skill leaves files untouched and does not resolve dependencies or run tests.

You decide which versions to support. Follow the [manual transition
steps](workflows/application-upgrade.md#2-adopt-one-agreed-combination-manually)
when you are ready. Workspaces and library support policy changes are outside
the planner's scope.

## `update-application-dependencies`

Review direct dependency updates one at a time, then approve a separate batch of transitive changes.
Choose manual approval or opt in to automatic approval for this run.
The skill runs the project's tests before committing approved changes.
See the [application dependency reference](update-application-dependencies.md).

## `update-library-dependencies`

Confirm the Python and optional Django test matrix, review proposed lower bounds,
and test minimum and latest versions on each supported combination.
See the [library dependency reference](library.md). A lockfile is optional.

## `review-dependency-update`

Dependency discovery and review require uv 0.13.8 or later and a current `uv.lock`.
For pip-tools projects, [keep a separate installation of 0.4.7](legacy-pip-tools.md).

Give the skill a PyPI distribution name and an optional release selector or exact version.
The default selector is `latest-compatible`.

- `review-dependency-update django` looks for the latest stable update uv can resolve under the project's declared constraints.
- `review-dependency-update django next` reviews the next stable release in version order, even if it conflicts with the lock.
- `review-dependency-update django next-compatible --max-update patch` reviews the first stable patch release that resolves.
- `review-dependency-update django 5.2.1` reviews that exact version if it is newer than the locked version and has a non-yanked PyPI file.

The dry run temporarily relaxes only the requested direct pin. The report lists any resulting companion changes with their versions. The skill reviews release notes for the requested dependency and offers to show them with the report.

Add `--json` to request a structured review from the skill. For example,
use `review-dependency-update django 5.2.1 --json`. The response includes a verdict, proposed dependency changes, and a Markdown report.
See the [response specification and examples](review-dependency-update.md)
and [JSON Schema](../plugins/python-update-clanker/schemas/review-dependency-update.json).

If the skill cannot find release notes, the report explains why.

Reviewing a package can run its build backend. See
[security guidance for dependency reviews](review-dependency-update.md#security).

**uv projects only:** [Check pre-approved companion updates](check-companion-changes.md)
against a reviewed proposal and a scratch lockfile. The caller manages approval
and applies the changes.

See [dependency limits and release cooldowns](configuration.md).

## `run-pyupgrade`

[pyupgrade](https://github.com/asottile/pyupgrade) rewrites Python syntax and standard-library calls.
Choose the minimum supported Python version. For example, choose 3.10 if
the project supports 3.10 even when your interpreter runs 3.12.
Review the diff and run the project's checks.

| Older code | Possible rewrite |
| --- | --- |
| `"Hello, {}".format(name)` | `f"Hello, {name}"` |
| `typing.Optional[str]` | `str \| None` |

## `run-django-upgrade`

[django-upgrade](https://github.com/adamchainz/django-upgrade) rewrites Django API calls.
Choose the minimum supported Django version. For example, a library supporting
4.2 and 5.0 should target 4.2. The tool enables version-specific rewrites
through that version. You can ask to review one fixer at a time.

| Older code | Possible rewrite |
| --- | --- |
| `url(r"^reports/$", views.reports)` | `path("reports/", views.reports)` |
| `force_text(value)` | `force_str(value)` |

See the [django-upgrade fixer reference](https://django-upgrade.readthedocs.io/en/stable/fixers.html) for the supported rewrites.

## `scan-deprecations`

Run the project's documented full serial test suite and get a Markdown report of the deprecation warnings it emits. The report groups repeated warnings and identifies likely source locations. Run it after mechanical rewrites and again after dependency updates to catch new warnings.

## `fix-deprecations`

Start from an existing report. The skill traces the causes, proposes a reviewable scope, fixes project-owned calls, and reruns tests to check that the warnings have gone away. This lets you scan once and work through large reports in batches. For warnings caused by dependencies, it identifies the package and asks before changing versions.
