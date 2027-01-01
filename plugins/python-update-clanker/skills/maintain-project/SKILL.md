---
name: maintain-project
description: Explain available skills, coordinate routine Python application maintenance, or guide an application upgrade through approved Python or Django version changes. Resume interrupted work from verified results.
disable-model-invocation: true
---

# Maintain a project

Follow the [writing rules](../../WRITING.md). Read the relevant linked skill
before performing each step. Follow its instructions in the target checkout,
resolving links and helper paths relative to that skill. Keep its prerequisites,
approval decisions, validation, failure handling and commit rules in effect.

## Choose the scope

Read the request, project instructions, linked runbooks and relevant project
files. Identify the intended application or library, especially in a monorepo.
Check the working tree, supported versions and documented test commands.
Use the [Django eligibility check](references/workflow.md) before recommending
or running Django rewrites. A sibling project using Django is insufficient.

- **Version inventory or migration plan only.** Follow
  [change-supported-versions](../change-supported-versions/SKILL.md) and
  return its read-only report. Skip maintenance and stop before execution.
- **Orientation or planning.** Explain applicable skills, the proposed order,
  missing prerequisites and decisions. For an unspecified goal, start here.
  Stop before running tools that rewrite code, resolve dependencies or run tests.
- **Version change only.** Follow
  [change-supported-versions](../change-supported-versions/SKILL.md) in apply
  mode for the requested stage. Stop after its handoff. Do not start routine
  updates or rewrites.
- **One task.** Follow only the requested skill. For a single dependency review,
  use [review-dependency-update](../review-dependency-update/SKILL.md).
  For a rewrite preview, follow the [mechanical workflow](references/workflow.md)
  and stop at its preview boundary.
- **Library dependencies.** Follow [update-library-dependencies](../update-library-dependencies/SKILL.md)
  with the confirmed support matrix. Keep published ranges separate from
  deployment pins. For hybrid projects, clarify which requirements to change
  when the request leaves that unclear.
- **Routine application maintenance.** Run the maintenance steps below within
  the existing support policy. Stop after verification.
- **Application upgrade.** Start with maintenance under the existing policy,
  then follow the upgrade steps. If the developer already changed the policy,
  verify the transition and resume there.

Before execution, summarize the ordered steps, applicable minimum versions,
expected edits and local commits. Explain any omissions. Respect a narrower
request, including exclusions, review-only work and instructions to omit commits.
Reuse explicit choices for this run. Ask about consequential gaps before the
affected step. Never infer automatic approval, permission to push or permission
to open a review request from a workflow request.

## Routine application maintenance

1. **Modernize the source.** Use the minimum supported versions, even when
   the development interpreter is newer. Resolve conflicting requirements
   before rewriting. Select [run-pyupgrade](../run-pyupgrade/SKILL.md) and,
   only for Django projects, [run-django-upgrade](../run-django-upgrade/SKILL.md).
   Follow the [shared mechanical workflow](references/workflow.md) once with
   the applicable tools selected. Honor the project's order or run pyupgrade
   first. Review and validate each diff. If a required intermediate commit
   conflicts with a no-commit request, preserve the diff and pause before
   the next tool.
2. **Resolve remaining warnings.** Run [scan-deprecations](../scan-deprecations/SKILL.md)
   after the rewrites. For a successful scan with actionable groups, pass
   the saved report to [fix-deprecations](../fix-deprecations/SKILL.md).
   Confirm the scope of broad fixes. Record unresolved groups and carry
   dependency-owned warnings into dependency review. Skip fixes for an empty report.
3. **Update dependencies.** Follow [update-application-dependencies](../update-application-dependencies/SKILL.md)
   for a supported uv application. Check the update boundary below first.
   Preserve declined and deferred decisions. Keep transitive batch approval
   separate. Report changes to the lockfile and direct declarations.
4. **Check for new warnings.** If dependencies changed, repeat step 2 against
   the updated test environment. Compare warning groups with the earlier
   report. Avoid repeating a scan when the tested state is unchanged.
5. **Verify and summarize.** Check the final diff and required project checks.
   Reuse passing checks that cover the final state. Report missing coverage
   and remaining warnings. Use the handoff below.

### Update boundary

The application skill requires one uv application with static, exact direct
pins and a current lockfile. Report unsupported dependency workflows separately
from source maintenance. Never convert ranges or repair a stale lock implicitly.

Keep Django within the agreed release series during maintenance. Inspect
`tool.python-update-clanker.allowed-updates` and any other restrictions.
An exact Django pin alone does not prevent a proposal for a newer series.
If the policy permits crossing the boundary, require manual review of those
proposals and defer out-of-series changes. Do not enable automatic approval
where the boundary cannot be enforced. Check companion changes too.
Keep decisions about repeated passes, automatic approval and lockstep
changes local to the dependency run.

## Application upgrade

1. **Plan the transition.** Follow
   [change-supported-versions](../change-supported-versions/SKILL.md) against
   the post-maintenance checkout. Recheck earlier findings if inputs changed.
   Present the evidence, migration stages and unresolved decisions. Let the
   developer choose the support policy. Stop if no viable path is established.
2. **Apply one stage.** Use
   [change-supported-versions](../change-supported-versions/SKILL.md) in apply
   mode. Require manual approval of its preview, even if dependency updates
   had automatic approval. Respect a request to apply changes manually.
   For an already applied stage, skip edits and verify the resulting state.
3. **Verify the transition.** Check the skill's results or verify the
   developer's changes against the plan. Require a consistent configuration,
   valid lock and synchronized environment. If application tests fail, pause
   with the changes uncommitted. Discuss any required compatibility fixes
   before editing. Resume after fixes and revalidate the stage before
   continuing. Respect the mechanical workflow's clean checkout requirement.
4. **Complete this stage.** Run the dependency step under the new constraints.
   Complete any remaining rewrites for the new minimum versions. Scan and
   address deprecations, then verify the agreed environments. Resolve failed
   checks before advancing to another combination. Repeat from step 2 for
   each remaining stage. Revisit the plan if its assumptions change.

## Pause, resume and finish

Follow the active skill's stop conditions. Preserve unrelated edits and
reviewed changes. If a required check fails, report the failure and stop
dependent work. Never treat a failed scan as an empty warning report.

Give a concise handoff at a pause or completion. Include the project path,
revision, relevant local changes, supported versions, completed steps,
checks and results, commits and report locations. Distinguish skipped,
declined, deferred, blocked and failed work. Name the next action and any
decision needed to proceed. Keep this in the conversation unless asked to save it.

On resume, compare the handoff with the checkout, environment and current
instructions. Skip verified work that still applies. Repeat affected checks
when inputs changed. Obtain a fresh dependency baseline and review before
applying a pending change. Never reuse stale previews or carry automatic
approval into a new run.
