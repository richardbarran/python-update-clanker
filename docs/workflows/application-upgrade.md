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
If uv reports an [outdated lockfile](../update-application-dependencies.md#if-uv-reports-an-outdated-lockfile),
update and review it before retrying. Ask to apply the change. Inspect the configuration preview and expected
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

## 4. Complete each stage

For a coordinated upgrade, `maintain-project` repeats the following steps
for each agreed combination. It runs routine maintenance under the original
policy only once.

1. Preview and approve the next version change. Verify the resulting environment
   and application tests.
2. Review dependency updates with a fresh baseline. Keep Django within the
   current stage's series. Approve transitive changes separately.
3. Complete Python and Django rewrites for the new minimums. Adding a test
   interpreter alone does not change those minimums.
4. Scan for deprecations even if no dependency updates were available.
   Review fixes and validate the resulting project across the agreed environments.

For example, if the new Django series supports both Python versions, you can
change Django first. Review and test that combination before changing Python.
If the proposed stages cannot work independently, review the combined change
as a single stage.

## Resume an interrupted upgrade

Give `maintain-project` the previous summary and describe any subsequent edits.
For example:

> We applied the Django change, but tests failed on a removed API. I fixed
> the call. Recheck that stage before starting the Python change.

The coordinator verifies the checkout and environment before resuming.
It keeps the last validated combination distinct from the version you are
currently testing. Each remaining stage gets a fresh preview and approval.

| Where work stopped | What happens next |
| --- | --- |
| Resolution or synchronization | Investigate the environment or conflicting requirements before changing source. |
| A removed API breaks tests | Review the smallest compatible fix alongside the pending changes. Rerun the failed check and full validation before committing. |
| A rewrite needs a clean checkout | Review the outstanding diff. The coordinator preserves uncommitted work and pauses if it cannot proceed. |
| Configuration passed but later checks failed | Resume at the affected step. The next stage waits for required checks to pass. |
