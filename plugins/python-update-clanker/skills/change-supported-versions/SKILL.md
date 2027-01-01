---
name: change-supported-versions
description: Inspect Python and optional Django support in a single uv application. Evaluate requested versions or recommend a staged migration. Return a read-only plan with evidence, affected files and validation steps.
disable-model-invocation: true
---

# Plan changes to supported versions

Follow the [writing rules](../../WRITING.md). This skill is read-only.
Return the result in the conversation. Do not edit files, create environments,
install software, run project code, resolve dependencies, regenerate locks,
run tests or commit changes. Even when asked to apply a plan, stop after
explaining what the developer needs to change manually.

## Identify the request

- **Inventory.** If the user only wants to know what the application supports,
  report the current policy, evidence and discrepancies. Stop there.
- **Evaluate a target.** Respect explicit versions and constraints. Distinguish
  adding support, raising the minimum, changing deployment and supporting
  only one version. If the distinction changes the plan, show the alternatives
  and ask which policy the developer intends.
- **Recommend a path.** If asked to plan without a target, compare viable
  choices against project requirements, support windows and deployment limits.
  Explain the tradeoffs and recommend a path. Leave the decision to the developer.

Identify the intended application root from the request and repository
instructions. Limit the plan to a single uv application. For an ambiguous
monorepo, ask which application to inspect. For a uv workspace, library or
another dependency manager, explain the scope limitation. Keep published
library ranges separate from an application's deployment pins.

## Establish the current policy

Read relevant project instructions, documentation and configuration.
Record the checkout revision and relevant local changes when available.
Use file paths and keys or line numbers as evidence. Read configuration
as data. Do not execute scripts to expand computed settings. Keep secrets
and private project details out of external queries.

| Question | Evidence to inspect when present |
| --- | --- |
| Which versions does the project promise to support? | `pyproject.toml` including `requires-python`, classifiers, declared Django requirements, support docs and runbooks |
| What do developers and deployments use? | `.python-version`, development setup, Docker build and runtime stages, provisioning and deployment configuration |
| Which combinations are tested? | tox, CI matrices, factors, includes, exclusions, conditions and interpreter setup |
| Which versions do tools target? | Ruff, mypy, pre-commit and other project-specific settings |
| Which dependency constraints apply? | Direct pins, extras, groups, markers, uv constraints, sources, update limits, cooldowns and relevant `uv.lock` entries |

Separate declared, locked, installed, tested and deployed versions. A configured
interpreter is evidence of intent. Only report an observed runtime or passing
test when there is evidence for it. Preserve marker-specific versions and
matrix exclusions. Flag unknown external settings and computed rows explicitly.

A newer development interpreter can coexist with an older minimum. Adding
a CI row need not change rewrite targets. Explain genuine conflicts with the
declared policy and identify intentional differences. Check for Django in
the application itself. Omit Django planning for Python-only applications.
A transitive lock entry alone does not establish a Django support policy.

## Evaluate the transition

1. Check current release status and support dates against the Python Developer's
   Guide and, where applicable, Django's supported versions, release notes and
   Python compatibility tables. Check relevant package metadata and platform
   documentation. Link to the supporting sources and date the findings.
   If a source is unavailable, state what remains unverified. Do not guess
   support dates or recommend an unverified combination as supported.
2. Compare each proposed combination with the evidence. Check interpreter
   availability, Django patch requirements, dependency Python ranges,
   platform markers, native wheels and build restrictions where relevant.
   Distinguish a confirmed conflict from a missing check. A current lock
   cannot prove that a new combination resolves or passes tests.
3. Prefer independent Python and Django steps when feasible. Check both
   possible orders. If neither works directly, look for an intermediate
   release supporting both sides. If the evidence rules out staging, explain
   the coordinated change needed. If no path is substantiated, report the
   blocker and the next check instead of inventing a sequence.
4. Identify settings to change, preserve or verify at each stage. Include
   constraints that may prevent the intended move. Do not assume every
   occurrence of a version should change. List external deployment work
   separately from repository changes.

## Return the plan

Lead with the recommendation or main blocker. Keep the report specific
to the application. Include these items for a migration request.

- **Current and proposed support.** Compare roles, versions and evidence.
  Mark requested targets separately from recommendations and open decisions.
- **Migration stages.** For each step, name the Python and optional Django
  combination, prerequisites, affected files and keys, expected dependency
  changes, external work and risks. Identify unchanged minimums explicitly.
- **Validation.** List the project's documented commands to run later.
  Include lock regeneration and diff review, `uv lock --check`, environment
  sync, interpreter verification, applicable test combinations, deprecation
  checks and deployment checks. Flag missing commands. State what must pass
  before advancing and which combination to return to if validation fails.
- **Decision.** State the next developer action, unresolved questions and
  any missing evidence. Distinguish proposed checks from completed checks.
  End the planning run here. Approval of a target does not apply the plan.
