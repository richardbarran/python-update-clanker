---
name: update-application-dependencies
description: Review and apply direct dependency updates for one uv application, then offer a separate transitive dependency update, run tests and commit the approved changes.
disable-model-invocation: true
---

# Update application dependencies

Follow the [plugin writing rules](../../WRITING.md). Run only when the user requests dependency updates.
Work from the application's uv root. Use the same plugin checkout for all helpers and reviews.
Set `plugin` to this skill's absolute plugin root, two levels above this directory.
Accept a local plugin source path for testing. In a source checkout use `plugins/python-update-clanker`.

## Start the run

Read project instructions and use the project's required uv version, at least 0.13.8.
Use an isolated environment. Resolution can execute build backends. Keep credentials and production access out.
Respect the project's Python, indexes, build restrictions, release cutoffs and update policies.
Record the starting Git status and save both original dependency files outside the project.
Keep reviews in a private temporary directory outside the project too.

Run the following command and save its JSON `baseline` value. It validates exact pins and runs `uv lock --check`.

```sh
python3 "$plugin/bin/dependency_update.py" baseline
```

Stop on any baseline failure and relay the diagnostic. When uv reports an
[outdated lockfile](references/outdated-lock.md), follow the linked instructions
to explain the problem and how to retry. Never repair the baseline or convert ranges.
This workflow supports single uv applications with static declarations. Stop for workspaces.

Obtain both choices before discovery. Use explicit choices already supplied for this run.

1. Review one update per dependency, or repeat until no eligible release remains?
2. Ask before each proposal, or automatically approve verified `no_blockers` updates for this run?

Automatic approval always requires explicit opt-in. If the project has pre-approved companion rules,
separately ask whether that approval includes verified lockstep updates and their direct declaration edits.
Without explicit approval for both, leave companion proposals for manual approval.

## Discover and review

Run `python3 "$plugin/bin/dependency_update.py" list --json`.
Read the [candidate schema](../../schemas/list-candidates.json). Stop on invalid output or project errors.
Exit 1 can include usable rows. Report conflicts, unsupported dependencies and technical errors.
Skip up-to-date dependencies. Queue each `candidate` or `cooldown` name once, even when `within_constraints` is false.
The discovery target is advisory. uv checks the actual indexes during review.

Capture a fresh baseline before each review. Compare the working files with the last known state.
Stop for unaccounted edits. Follow [review-dependency-update](../review-dependency-update/SKILL.md)
with `PACKAGE next-compatible --json`. Use the current lock. Complete the release note and usage assessment.
The review skill produces the [structured verdict](../../schemas/review-dependency-update.json).
The review Python helper only supplies evidence and takes no `--json` flag.

Save the exact review in a new review file. Display its Markdown report before applying any changes.
Report the target, all companion changes and outstanding findings.
Stop reviewing this dependency on no newer or compatible release, cooldown, invalid target or technical failure.
Never apply a blocked update. Report the highest version reached and why a repeat loop ended.

## Preview and apply

For a valid proposal use the reviewed name, version and baseline from that review.

```sh
python3 "$plugin/bin/dependency_update.py" direct "$package" "$target" \
  --review "$review" --baseline "$baseline"
```

Only add `--allow-companions` for explicitly authorized lockstep updates. Preserve that choice on apply.
Inspect the entire returned `diff` and `findings`. Treat every discrepancy as a separate approval decision.
Do not use the helper's approval identifier as evidence of user approval.

- In manual mode show the proposal and ask whether to apply the actual diff.
  After approval repeat the preview command with `--approve "$approval"` using its exact `approval` value.
  If the user declines, stop reviewing that dependency and preserve earlier updates.
- During the initial automatic pass, require `auto_eligible: true`, no findings and an authorized verdict.
  Repeat the command with `--auto-approve "$approval"`. Never substitute manual approval for failed automatic eligibility.
- Defer all other actionable proposals in automatic mode. Record the dependency, target version and reason in order.
  Include missing or malformed reviews when the evidence identifies a target. Never invent missing fields.
- Require exit 0 and `status: applied` before advancing the baseline. If the proposal changed,
  repeat the review and obtain fresh approval. On application or rollback failure stop and inspect the files.
  Never reset the checkout or discard earlier work.

In repeat mode review the same dependency again only after applying the update successfully. Otherwise move to the next name.
After the initial pass revisit deferred targets in order. Take a fresh baseline and re-review each
exact version against the current lock with the original limits. Report any that no longer resolve.
Show the revised review and preview, then ask for manual approval.
Continue repeat-mode reviews for that dependency manually after approval. Finish the queue before the batch.

## Update transitive dependencies

Take a new baseline and run the following command once for the whole application.

```sh
python3 "$plugin/bin/dependency_update.py" batch --baseline "$baseline"
```

Skip an unchanged batch. Report a blocked batch and preserve the direct updates.
Inspect additions, removals, versions, sources and markers across the full diff.
Investigate major changes, source changes and runtime paths with limited test coverage.
Use the review skill with the exact proposed version for flagged registry updates.
If the helper cannot assess a change, inspect upstream evidence and project usage directly.
Present all changes and unresolved findings. Always obtain separate manual approval.
Only then repeat the batch command with `--approve "$approval"`. Never auto-approve a batch.

## Finish

When nothing changed, make no commit. Otherwise sync the test environment from the approved lock
and run the project's complete suite using project instructions. Diagnose failures before committing.
Compare the final files with the saved starting state. Ensure only approved edits enter one commit.
Preserve existing staged and unstaged work. If edits overlap and cannot be isolated, stop before committing.
Respect any request to omit the commit. Do not push. Summarize applied, declined, deferred and blocked changes,
test results and the commit if made.
