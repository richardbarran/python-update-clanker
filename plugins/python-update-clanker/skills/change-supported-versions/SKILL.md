---
name: change-supported-versions
description: Inspect, plan or apply manually approved Python and optional Django support changes for one uv application. Update project settings, tox and GitHub Actions, then verify the lockfile and environment.
disable-model-invocation: true
---

# Change supported versions

Follow the [writing rules](../../WRITING.md). Work from the intended single
uv application root. Read its instructions, upgrade rules and test commands.
Clarify ambiguous project boundaries. Stop for workspaces, library support
matrices or other dependency managers. Exclude Docker, provisioning, deployment
settings, production environments and CI systems other than GitHub Actions.

## Choose the operation

- **Inventory** is read-only. Report the current policy and evidence, then stop.
- **Plan or preview** is read-only. Evaluate requested targets or recommend
  a migration path. Show proposed edits in the conversation, then stop.
- **Apply** requires an explicit request to change versions and manual approval
  of the preview. Prepare the same plan first. Follow the
  [application procedure](references/apply.md) for one agreed stage at a time.

Default to planning when intent is unclear. During inventory and planning,
read files as data. Do not edit files, run project code, install software,
resolve dependencies, sync environments, run tests or commit. Keep secrets
and private project details out of external queries.

## Inspect the application

Record the revision, local edits and evidence by path and key or line number.
Distinguish adding support, raising the minimum, changing the development
interpreter and replacing a supported version. Ask which policy is intended
when the distinction affects the result.

| Evidence | What to check and propose |
| --- | --- |
| `pyproject.toml`, `uv.lock` | Compare `requires-python`, exact Django pins, markers, extras, groups, constraints, update limits and locked versions. Preserve the project's intended range and exclusions. |
| `.python-version` | Identify the development interpreter. Change it only when requested or required by the agreed policy. A newer interpreter can coexist with an older minimum. |
| Ruff and mypy | Find the effective configuration, including standalone files. Align explicit target versions with the intended minimum unless the project documents a different purpose. Preserve inferred defaults and overrides. |
| tox | Inspect `tox.ini`, `tox.toml` and embedded configuration. Trace environment lists, factors, base interpreters, conditional requirements and Django combinations. Preserve unrelated environments. |
| GitHub Actions | Inspect `.github/workflows/` for interpreter setup, matrix rows, includes, exclusions, conditions and tox invocations. Preserve pairings, quoting, unrelated jobs and action versions. |
| `README.md` | Align documented requirements and relevant setup examples. Leave historical references intact. |

Only include Django for applications that use it. A transitive lock entry
alone is insufficient. Separate declarations, locked versions, configured
test coverage and observed results. Flag computed or conflicting settings
instead of guessing. Avoid blanket replacements and unnecessary new settings.
For an added test version, retain existing rows and minimums unless the
developer explicitly changes them. Never infer every possible pairing.

## Plan the transition

1. Check support dates and compatibility against the Python Developer's Guide,
   Django release notes and compatibility tables where applicable, and relevant
   package metadata. Cite sources and date the findings. Identify unverified
   claims when evidence is unavailable.
2. Check dependency Python ranges, Django patch requirements, markers, wheel
   availability and build constraints. Distinguish likely risks from known
   conflicts. A current lock cannot establish compatibility with a new target.
3. Prefer independent stages when feasible. Evaluate both orders for a combined
   upgrade. Identify a supported intermediate combination if needed. If no path
   is substantiated, explain the blocker and the next check.
4. Lead with the recommendation or main blocker. Show current and proposed
   versions, unchanged minimums, prerequisites and tradeoffs. For the next
   stage, show a concrete before-and-after diff of configuration and README
   changes, expected lock effects, validation commands and recovery steps.
   Mark the lockfile outcome as pending resolution. Do not invent a lock diff.

Leave the support decision to the developer. Stop here for read-only requests.
For an execution request, proceed to manual review of the proposed stage.
