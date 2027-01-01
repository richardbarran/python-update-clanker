# Maintain an application

Use this workflow to update code and dependencies while keeping the application's
existing Python and Django support policy. If you also plan to change that policy,
complete this workflow before the [application upgrade](application-upgrade.md).

[Select `maintain-project`](../getting-started.md) from the application root.
For example, ask it to run the following workflow.

> Maintain this application within its existing Python and Django versions.
> Review successive compatible updates and ask before applying each proposal.

The coordinator explains the plan, including expected commits, before starting.
You can also select the individual skills below. If interrupted, give
`maintain-project` the last summary and ask it to resume.

## 1. Modernize the source

Identify the minimum supported Python and Django versions from project
instructions and configuration. A newer development interpreter does not
raise the minimum. For a project with the following minimums, ask `maintain-project` for a preview.

> Preview Python rewrites for Python 3.10 and Django rewrites for Django 4.2.
> Follow the project's exclusions and show me the first diff.

Run `run-pyupgrade` first unless the project specifies another order.
Review and validate the changes before running `run-django-upgrade`.
Skip the Django step for projects without Django. In a combined preview,
the guide stops at the first nonempty diff so you can review it separately.

## 2. Resolve remaining deprecations

Run `scan-deprecations` after the rewrites. It runs the documented full
serial suite. If tests fail, investigate the failure and rerun the scan.
Otherwise, give the saved report to `fix-deprecations` and review each
group of fixes. Record any warnings that require a dependency change.

## 3. Update dependencies

Check the [application prerequisites](../getting-started.md#prepare-for-your-workflow).
Review [update limits](../configuration.md) before starting. For example,
set Django's limit to `patch` to stay on its current major and minor versions.
An exact pin alone does not impose that limit on proposed updates.

Select `update-application-dependencies`. For a thorough manual review, ask:

> Review successive compatible updates for each dependency. Ask before
> applying each proposal. Show me the transitive changes separately.

You can also choose one update per dependency or opt in to automatic
approval for qualifying proposals. The transitive batch always requires
manual approval. The skill tests the result before committing approved
changes. Ask it to omit the commit if you want to commit yourself.

For a single review without applying changes, use
[`review-dependency-update`](../skills.md#review-dependency-update).

## 4. Check for new warnings

If dependencies changed, run `scan-deprecations` again. New releases can
warn about APIs that were previously accepted. Fix applicable warning groups,
run the project's required checks and record deferred updates or unresolved
warnings. You can stop here without changing supported versions.
