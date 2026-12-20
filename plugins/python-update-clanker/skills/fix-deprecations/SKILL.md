---
name: fix-deprecations
description: Fix reviewable groups of Python deprecation warnings from a scan report and validate each fix.
disable-model-invocation: true
---

# Fix deprecations

Read and follow the [plugin writing rules](../../WRITING.md) for all user-facing prose.

1. Read the supplied Markdown report or issue and the project's upgrade, testing, and review instructions. Verify that the reported locations still match the checkout. Check for local edits before changing code. Use the requested group if named. For a broad request, estimate groups and affected files, note likely shared causes, and confirm the scope before editing. Follow the documented preference for one review request, separate commits, or separate review requests. Ask when the preference is missing.
2. Determine how to run serial tests for warning verification. If the project documents separate serial and parallel commands, use the serial command. If it documents one test command, inspect the command, any wrappers it invokes, and the runner configuration and environment for effective worker settings. Use it without asking for confirmation if it runs serially, even when the docs simply call it the test command. Ask for a documented serial command only when the documented invocation runs in parallel and the project provides no serial alternative. Preserve the resolved serial settings for both focused verification and full scans.
3. Trace the deprecated call. Fix calls owned by the project. If the underlying call is inside a dependency, identify the package and report any verified upstream fix. Ask before changing dependency versions. Leave unresolved warnings identified as such.
4. Announce the checks and where they are documented. Use the [recorder instructions](../scan-deprecations/references/recorder.md) to rerun reproducing tests and confirm that the warning group has disappeared. Establish a fresh reproduction first if the original evidence is stale or inconclusive. Use a full serial run for startup warnings or unreliable test IDs. Run the project's documented pre-commit checks. Report failures and preserve the diff for review.
5. Report fixed and remaining groups and the validation results. Prepare the agreed review grouping. Create commits, branches, or PRs/MRs when authorized, using the project's documented procedure.
