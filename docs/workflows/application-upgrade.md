# Upgrade an application

Select [`maintain-project`](../skills.md#maintain-project) and describe your goal.
For example, ask for a staged upgrade.

> Run routine maintenance, then guide me through raising the minimum Python
> version to 3.13. Keep the existing Django series.

The coordinator starts with [routine maintenance](application-maintenance.md)
under the existing policy. It pauses before you change supported versions.

## 1. Choose a migration path

The coordinator uses [`change-supported-versions`](../skills.md#change-supported-versions)
after maintenance. To plan without running maintenance, select that skill
directly. You can provide a target or request a recommendation.

> Compare our declared Python range with CI and deployment. Which version
> should we adopt next? Identify any dependency blockers and list the files
> that would change.

Review the sources, unknowns and proposed validation steps. The planner
does not run a resolver or tests. You choose the policy and make the changes.

Record which versions you support today and which you want to support.
Adding a newer Python version to CI while retaining the old minimum
leaves the rewrite target unchanged. Dropping the old minimum may enable
new rewrites.

Check the project's dependencies, framework requirements and deployment
environment for a working intermediate combination. Change one component
at a time where possible. If the current Django series cannot run on the
new Python version, look for a Django series that supports both interpreters.

## 2. Adopt one agreed combination manually

| Check | What to change if needed |
| --- | --- |
| Supported versions | Update `requires-python`, Django's exact pin and any constraints or update limits. |
| Development environment | Select the interpreter and update `.python-version` if the project uses it. |
| Tooling and tests | Align Ruff, mypy, tox and CI with the intended minimum and test combinations. |
| Deployment | Check container images, provisioning and production interpreter availability. Coordinate external changes with their owners. |
| Documentation | Record the new requirements and environment setup instructions. |

Regenerate the lockfile with the project's uv settings. Inspect the diff
for changes to direct pins, transitive versions, sources and markers.
Resolve conflicts and run `uv lock --check`. The application update skill
requires a valid lockfile before it starts.

## 3. Restore compatibility and validate

Sync the test environment. Give `maintain-project` the previous summary
and ask it to resume. It checks the new environment and coordinates these steps.

1. If removed APIs block tests, apply the
   necessary rewrites or manual fixes now. Review related changes together.
2. Run `update-application-dependencies` under the new constraints.
3. Complete `run-pyupgrade` and, for Django projects, `run-django-upgrade`
   against the new minimum supported versions.
4. Run `scan-deprecations`, use `fix-deprecations` for applicable warnings
   and verify all required test environments.

Review the diff and remaining blockers before moving to the next combination.
Repeat steps 2 and 3 of this guide for each migration stage.
