# Exact pins for uv applications

Use a single `==` version for each direct dependency in the application's
`pyproject.toml`. Candidate listing, package review and companion checks stop
if any declaration fails this check, even when reviewing a different package.
The error lists the affected sections and packages.

```toml
[project]
requires-python = ">=3.10,<3.11"
dependencies = [
    "Django==5.2.10",
    "psycopg[binary]==3.3.9",
]

[dependency-groups]
test = ["pytest==8.4.2"]
```

## Why require exact pins?

A committed `uv.lock` already records the resolved versions. Exact pins make
each direct upgrade a separate decision. If upgrading one package requires
a newer version of another direct dependency, the resolver reports the
conflict so you can review both changes.

For example, `Django>=5.2.10,<5.3` allows a lockfile refresh to select a newer
patch. After reviewing 5.2.11, should the tool change only the lockfile,
raise the minimum, or replace the range? Each choice has different effects
on future upgrades. With `Django==5.2.10`, the proposed change is simply
`Django==5.2.11`. The plugin can discover and review patch releases without
having to infer which bounds you intended to keep.

## How to migrate

1. Check that the existing lock is current with `uv lock --check`. Look up
   each reported package in `uv.lock` and use its currently locked version.
   Keep the package's extras, markers and group membership. If different
   environments lock different versions, preserve those distinctions with
   separate marked pins.
2. Review any upper bounds or exclusions before replacing them. Keep necessary
   resolver restrictions in `[tool.uv].constraint-dependencies` where appropriate.
3. Run `uv lock`, inspect the diff for unexpected package changes, then run
   `uv lock --check` and retry the command.

## Scope

The check covers `project.dependencies`, optional dependencies, dependency
groups and legacy `tool.uv.dev-dependencies` in the root file. Bare names,
ranges, exclusions, wildcard pins, arbitrary equality (`===`) and direct URL
references do not qualify. Do not replace a local or Git dependency with a
registry package just to pass the check.

Python version ranges, build requirements, separate uv resolver constraints
and transitive lockfile entries are outside this rule. The pip-tools workflow
is unchanged. Published libraries generally need compatibility ranges and
should keep them. This application workflow does not support those libraries.
