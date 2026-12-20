---
name: scan-deprecations
description: Run the full serial Python test suite and produce a Markdown report of deprecation warnings.
disable-model-invocation: true
---

# Scan for deprecations

Read and follow the [plugin writing rules](../../WRITING.md) for all user-facing prose.

1. Read the target project's AGENTS.md or CLAUDE.md and linked docs. Find its documented command for the full serial unit test suite, including how it disables workers. If missing, ask the maintainer to document it before running a scan. Announce the command and its source. Use the project's test environment, settings, working directory, and arguments.
2. Read [recorder instructions](references/recorder.md). Run the recorder against the full suite. Record the Git revision and disclose any local changes in the report. If any tests fail, stop, report the failure, and tell the user where the raw records remain.
3. Generate the Markdown after the full suite passes. Read it alongside any uncertain raw records. Sanity-check the warning groups and identify likely call sites. Preserve uncertainty when the stack does not locate the cause. Include the revision, command, counts, source locations, and example tests. Save the Markdown at the chosen destination.
4. Save locally by default. If the user requests an issue, follow the repository's documented forge and issue procedure, and use the Markdown as the body. If that procedure is missing, deliver the local report and flag the missing documentation. Keep raw stacks out of issues. After the report is saved, remove the temporary scan directory and any copy or recorder created for this invocation.
