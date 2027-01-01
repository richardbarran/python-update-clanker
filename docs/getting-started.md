# Getting started

## Install the plugin

Choose your client and run its commands in a terminal. To try this checkout
before the changes reach GitHub, follow the [local installation instructions](contributing.md#local-development).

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

## Try a first request

Open the project root and select `maintain-project` as shown above. Ask for
an explanation first.

> Which maintenance skills apply to this project? Identify the minimum
> supported Python version and any Django requirements. Leave files unchanged.

To proceed, ask `maintain-project` to run the proposed workflow. It coordinates
rewrites, deprecation checks and dependency updates. For just one task, select
the individual skill.
The examples in the [skill guide](skills.md) omit the plugin prefix.

## Prepare for your workflow

| Task | What you need |
| --- | --- |
| Change supported versions | A single uv application. [Preview the change](skills.md#change-supported-versions) first. Applying it requires uv 0.13.8 or later and a current lockfile. |
| Rewrite Python or Django code | Git, Python 3.9 or later and `pipx` on the agent's PATH. See [repeatable rewrites](pipx-reproducibility.md). |
| Scan for deprecations | A working test environment and a documented command for the full serial test suite. |
| Update application dependencies | uv 0.13.8 or later, [exact direct pins](exact-pins.md) and a current `uv.lock`. |
| Review library requirements | uv 0.13.8 or later, static requirements and installed interpreters for the support matrix. Ranges are supported and a lockfile is optional. |

Use an isolated checkout without credentials or production access for
dependency reviews. Even a dry run can execute a package's build backend.
Read the [review precautions](review-dependency-update.md#security).
For pip-tools projects, use the [separate legacy installation](legacy-pip-tools.md).

## Project rules

An optional **Upgrade rules** section in the target project's `AGENTS.md` can record custom path exclusions, documented check commands, tool order, and review preferences. The skill can also follow existing runbooks and contributor docs.

For fixer-by-fixer review, select `python-update-clanker:run-django-upgrade` and ask to review each fixer separately. The skill pauses when a fixer changes files so you can review and validate the diff before continuing.

## Choose a workflow

- [Maintain an application](workflows/application-maintenance.md) within its existing support policy.
- [Upgrade an application](workflows/application-upgrade.md) to new Python or Django versions.
- [Maintain a library](workflows/library-maintenance.md) across supported environments.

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
