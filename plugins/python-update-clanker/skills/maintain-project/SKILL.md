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
from source maintenance. Never convert ranges. If a baseline check reports an
[outdated lockfile](../update-application-dependencies/references/outdated-lock.md),
follow the linked guidance and pause. Preserve completed steps for resumption.

Keep Django within the agreed release series during maintenance. Inspect
`tool.python-update-clanker.allowed-updates` and any other restrictions.
An exact Django pin alone does not prevent a proposal for a newer series.
If the policy permits crossing the boundary, require manual review of those
proposals and defer out-of-series changes. Do not enable automatic approval
where the boundary cannot be enforced. Check companion changes too.
Keep decisions about repeated passes, automatic approval and lockstep
changes local to the dependency run.

## Application upgrade

1. **Plan the transition.** Complete routine maintenance once under the original
   policy unless already verified or explicitly excluded. Stop on unresolved
   required checks. Follow [change-supported-versions](../change-supported-versions/SKILL.md)
   in planning mode against the resulting checkout. Have the developer choose
   the intended policy. List the starting, intermediate and final Python and
   Django combinations. Prefer separate changes when supported. Explain when
   both must change together. If the destination already matches, report that
   no transition is needed. Stop if no viable path is established.
2. **Apply one stage.** Check the next combination against the actual starting
   state. Address known compatibility blockers as described below. Follow
   [change-supported-versions](../change-supported-versions/SKILL.md) in apply
   mode with only this stage's targets. Require manual approval of its fresh
   preview. A declined stage stops the sequence. Respect manual edits and
   no-commit requests. For an already applied stage, verify it without reapplying.
3. **Verify the transition.** Check the version skill's results or perform
   its [verification steps](../change-supported-versions/references/apply.md)
   for developer-applied changes. Confirm the effective interpreter, Django
   version where applicable, configuration, lockfile, environment and required
   tests. Resolve failures before starting routine updates.
4. **Update dependencies.** Follow
   [update-application-dependencies](../update-application-dependencies/SKILL.md)
   with a fresh baseline, reviews and run choices. Apply the update boundary
   above to this stage's Django series. Never jump ahead to a later series.
   Preserve earlier declines and deferrals unless the developer revisits them.
   Keep the transitive batch subject to separate manual approval.
5. **Complete source rewrites.** Apply the shared mechanical workflow with
   [run-pyupgrade](../run-pyupgrade/SKILL.md) and, for Django applications,
   [run-django-upgrade](../run-django-upgrade/SKILL.md). Use this stage's
   minimums. Skip work verified for the same minimum, tool, scope and source.
   Adding a CI version alone does not raise a rewrite target.
6. **Check deprecations.** Run [scan-deprecations](../scan-deprecations/SKILL.md)
   against the resulting environment even when the dependency pass made no
   changes. Compare with the last successful report. Use
   [fix-deprecations](../fix-deprecations/SKILL.md) for actionable groups
   under the same scope and validation rules as routine maintenance.
7. **Validate and advance.** Verify the final diff, lock and required checks
   across the agreed combinations. Reuse results only for an unchanged tested
   state. Report untested coverage. Pause on missing or failed required checks.
   Record the completed combination and remaining stages. If another stage
   remains, recheck its assumptions, replan if needed and return to step 2.
   Otherwise compare the final support policy to the requested destination.

### Compatibility blockers

- Before a transition, identify calls that the next version removes. If a
  replacement works under both policies, propose the smallest preparatory fix.
  Validate it under the current policy and refresh the transition preview.
  Use only rewrites valid for the current minimum.
- If resolution or synchronization fails, follow the version skill's recovery
  instructions. Do not attempt source rewrites to repair a dependency conflict.
- If a removed API prevents validation in an otherwise valid new environment,
  preserve the uncommitted transition. Identify the failing call and discuss
  a targeted compatibility edit before applying it. Review the combined diff,
  rerun the failing check and repeat the stage's required validation. Obtain
  approval for the added source changes before committing them together.
  A standalone version change still stops at the failure.
- The rewrite wrappers require a clean checkout. Never stash, discard edits
  or commit a failing stage to make a wrapper run. When blocked, preserve
  the diff and report what must be reviewed before resuming. Keep unrelated
  failures separate and do not advance on incomplete evidence.

## Pause, resume and finish

Follow the active skill's stop conditions. Preserve unrelated edits and
reviewed changes. If a required check fails, report the failure and stop
dependent work. Never treat a failed scan as an empty warning report.

Give a concise handoff at a pause or completion. Include the project path,
revision, relevant local changes, supported versions, completed steps,
checks and results, commits and report locations. Distinguish skipped,
declined, deferred, blocked and failed work. Name the next action and any
decision needed to proceed. Keep this in the conversation unless asked to save it.

For an upgrade, include the last validated combination, the current stage,
the last successful step, any applied but unvalidated edits and the destination.
Distinguish a validated transition from a completed stage.

On resume, compare the handoff with the checkout, environment and current
instructions. Resume at the first incomplete step. For applied but unvalidated
version changes, resume at transition verification. For a verified transition,
continue with pending dependency, rewrite or warning work. Advance to the
next combination only after the entire stage passes validation.
Skip verified work that still applies. Repeat affected checks
when inputs changed. Obtain a fresh dependency baseline and review before
applying a pending change. Never reuse stale previews or carry automatic
approval into a new run.
