# Upgrade an application

Choose the scope of work before starting.

| Goal | Skill and request |
| --- | --- |
| Inspect or compare versions without edits | Ask [`change-supported-versions`](../skills.md#change-supported-versions) for a plan. |
| Change project configuration and verify one stage | Ask `change-supported-versions` to apply the change. |
| Include routine maintenance, source rewrites and deprecation fixes | Ask [`maintain-project`](../skills.md#maintain-project) to run the upgrade workflow. |

For example, select `maintain-project` and ask:

> Run routine maintenance, then raise the minimum Python version to 3.13.
> Keep the existing Django series. Show me the proposed edits before applying them.

The coordinator starts with [routine maintenance](application-maintenance.md)
under the existing policy. A standalone version change skips that work.

## 1. Choose a migration path

The version skill compares declared requirements, development settings and
test coverage. You can supply a target or ask for a recommendation. Review
the evidence, intermediate stages, unknowns and proposed validation steps.
Planning leaves files untouched and runs neither dependency resolution nor tests.

Adding a Python version to CI while retaining the old minimum usually leaves
the rewrite target unchanged. Replacing the only supported version may
require changes in several places.

| File or setting | Review |
| --- | --- |
| `pyproject.toml` | Python range, Django pin, markers and constraints |
| `.python-version` | Development interpreter selection |
| Ruff and mypy | Explicit targets for the supported Python minimum |
| tox | Environments, factors, interpreters and Django combinations |
| GitHub Actions | Interpreter setup, matrix rows, exclusions and tox invocations |
| `README.md` | Requirements and setup instructions |

The skill handles single uv applications. Docker, provisioning, deployments,
other CI systems, workspaces and library support matrices are outside its scope.

## 2. Approve one stage

Use uv 0.13.8 or later in a trusted checkout with a current lockfile.
Ask to apply the change. Inspect the configuration preview and expected
environment changes. Each stage requires manual approval, including when
you enabled automatic approval for routine dependency updates.

The skill applies approved edits and runs `uv lock` using the existing lock.
Review the resulting diff. Unexpected dependency changes require separate
approval. If a pin blocks resolution, review the proposed remedy separately.
The skill restores its edits after a failed resolution where safe.

## 3. Verify the result

The skill checks the lockfile and runs `uv sync --locked` with the project's
required groups and extras. uv manages the environment and may replace it
when switching interpreters. Check that the selected environment belongs
to the application.

The skill verifies Python and, where applicable, Django. It checks the
configuration, runs actionlint on changed workflows and runs project tests.
It reports which combinations actually ran. If required checks fail or
remain incomplete, changes stay uncommitted. When application tests fail
in a valid environment, use the preserved diff to investigate compatibility
problems. Revalidate after fixing them.

After successful validation, the skill commits only the approved changes
unless you asked it to skip the commit. It never pushes.

## 4. Finish the upgrade

For a coordinated upgrade, `maintain-project` then updates dependencies
under the new constraints, completes rewrites for the new minimum versions
and checks for deprecations. Verify the results before the next stage.
To resume interrupted work, provide the previous summary and describe
any changes since then.
