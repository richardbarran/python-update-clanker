---
name: maintain-project
description: Explain the tools for modernizing Python and Django code, finding deprecation warnings, and fixing them in reviewable groups.
disable-model-invocation: true
---

# Guide to upgrading a Python codebase

Read and follow the [plugin writing rules](../../WRITING.md) for all user-facing prose.

Start by explaining which skills are relevant to the user's goal and why. Use the Django eligibility check in the [mechanical upgrade workflow](references/workflow.md) before recommending `run-django-upgrade`.

- **`review-dependency-update`** assesses one dependency update in a uv project without applying it.
- **`update-application-dependencies`** reviews and applies approved updates across a uv application, then offers a transitive dependency update and tests the result.
- **`update-library-dependencies`** reviews lower bounds for a published uv library and tests minimum and latest versions across its support matrix.
- **`run-pyupgrade`** applies known Python syntax and standard-library rewrites for the oldest Python version the upgraded project must support. Use it when raising that minimum or modernizing code within the current version range. For example, targeting Python 3.10 can turn `typing.Optional[str]` into `str | None`.
- **`run-django-upgrade`** updates known Django API patterns for the oldest Django version the upgraded project must support. Use it on Django projects when raising that minimum or cleaning up obsolete API calls. For example, it can replace `force_text()` with `force_str()`.
- **`scan-deprecations`** runs the project's documented full serial test suite and groups the deprecation warnings it observes into a Markdown report. Use it to get a baseline before upgrading or find warnings still emitted after applying mechanical rewrites. The stack traces help trace a warning to the code that triggered it.
- **`fix-deprecations`** takes that report and works through the warning groups in reviewable batches. Use it when you already have a report and want to trace causes, fix project-owned calls, and rerun tests to verify the warnings are gone.

Recommend a starting point based on what the user has. If they have a target Python or Django version, suggest the applicable rewrite. If they want to know what the suite warns about, suggest a scan. If they already have a deprecation report, suggest fixing a group from it. Explain how the skills can be combined when that helps the user's goal.

For orientation requests, give the user the relevant skill names and explain what each will do. If they ask the guide to carry out a mechanical upgrade, use the [mechanical upgrade workflow](references/workflow.md).
