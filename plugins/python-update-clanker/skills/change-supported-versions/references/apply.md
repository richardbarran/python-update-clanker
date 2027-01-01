# Apply one supported version change

## Confirm the preview

1. Use the project's required uv version (at least 0.13.8) and a trusted
   checkout without production access or credentials. Resolution and tests
   can execute third-party code. Check the selected interpreter, uv overrides,
   groups and extras. Confirm the environment belongs to this project before
   syncing. uv can replace an incompatible environment or remove packages.
   Stop if the configured environment is shared or its ownership is unclear.
2. Inspect staged, unstaged and untracked changes. Preserve unrelated work.
   Record the original contents and existence of affected files, including
   `uv.lock`, privately outside the checkout. Verify the starting lock with
   `uv lock --check`. Stop on failure before editing. If uv reports an
   [outdated lockfile](../../update-application-dependencies/references/outdated-lock.md),
   follow the linked guidance. Report other failures separately.
3. Show the proposed stage, environment effects, planned checks and intended
   local commit. Require manual approval before editing. A target selection
   or automatic dependency approval does not authorize these edits. Respect
   a no-commit request. Skip an unchanged stage without an empty commit.
4. Recheck the inputs after approval. If they changed, refresh the preview
   and obtain fresh approval. Apply only the agreed configuration and
   documentation edits. Keep source rewrites and routine updates separate.

## Resolve and review

Run `uv lock` from the application root with the project's normal settings.
Keep the existing lock as the starting point. Avoid broad upgrade flags.
Review the diff for changes to direct pins, transitive versions, additions,
removals, sources, artifacts and resolution markers across supported platforms.

- If resolution fails, distinguish a missing interpreter, index or cache failure
  from a dependency conflict. Identify the conflicting requirements and propose
  the smallest necessary change separately. Do not relax constraints, bypass
  cutoffs or change another pin without a new preview and manual approval.
- Explain any unexpected change. Show the actual lock diff. Obtain separate
  manual approval for dependency changes beyond the agreed scope before sync.
  If declined, restore this attempt's changes where safe and stop.
- On a write failure, failed resolution or invalid lock, restore only this
  attempt's edits when the files still match what you wrote. Preserve prior
  stages and concurrent edits. If restoration is unsafe, report the exact
  remaining changes. Never reset the checkout.

## Synchronize and verify

Check the new lock, then let uv manage the project environment. Use the
project's required groups and extras for synchronization. When a project
requires an explicit interpreter, use the same selection throughout.

```sh
uv lock --check
uv sync --locked
uv run --no-sync python --version
```

For Django applications, also run `uv run --no-sync python -m django --version`
in the environment that includes Django. Compare observed versions with
the intended development interpreter, applicable lock entries and requirements.
Do not manipulate virtual environment directories yourself.

Recheck the configuration diff against the approved support policy. Verify
the resulting tox environments and GitHub Actions combinations, including
exclusions. Run actionlint on changed workflow files before committing.
Fix introduced findings within the approved scope. Report unavailable checks.
Run the project's documented validation commands, including relevant tox
environments and application tests. Distinguish configured CI coverage from
tests actually run.

## Finish or pause

- If synchronization or verification fails, stop before committing. Explain
  which files and environment state remain and how to resume. Never assume
  that restoring configuration also restores the environment.
- If the environment is valid but application tests fail, preserve the
  reviewed changes uncommitted. Report failing checks and likely compatibility
  fixes to the developer or coordinator. Revalidate after fixes before committing.
- If required checks are incomplete, report missing coverage and leave the
  changes uncommitted. On success, inspect the final diff and commit only
  approved changes for this stage unless the developer opted out. If unrelated
  edits cannot be isolated, stop before committing. Never push.

Summarize versions, files, dependency changes, approval decisions, checks,
remaining risks and commit status. Obtain a fresh preview and approval for
each subsequent stage. Never carry approvals across changed inputs.
