# Python Update Clanker roadmap

Version 0.5.0 supports dependency updates for uv applications and lower-bound
reviews for libraries. The next milestones cover naming, documentation and
workflow coordination. A new skill for changing supported versions follows.

For commands available today, see the [README](README.md). Names in the
plan below describe the intended interfaces.

## 1. Agree on terminology and workflows

- [x] Define the [project vocabulary](GLOSSARY.md) and adopt American English
  in the [writing rules](plugins/python-update-clanker/WRITING.md).
- [x] Choose one coordinator for routine maintenance and application upgrades.
- [x] Keep library dependency maintenance separate. Review declared ranges
  and test minimum and latest versions against a confirmed support matrix.

## 2. Refactor names without changing behavior

| Current skill | Planned skill |
| --- | --- |
| `upgrade-guide` | `maintain-project` |
| `review-package-update` | `review-dependency-update` |
| `update-dependencies` | `update-application-dependencies` |

Keep `run-pyupgrade`, `run-django-upgrade`, `scan-deprecations`,
`fix-deprecations` and `update-library-dependencies`.

- [ ] Align internal names, tests, help, messages and generated reports with
  the glossary. Keep external names such as uv's `--upgrade-package` exact.
- [ ] Inventory callers, schema references and links. Decide how to support
  existing callers before renaming public interfaces. Preserve JSON contracts
  unless a change has an explicit migration plan.
- [ ] Replace `bump` with `next`. Use `next`, `latest`, `next-compatible`,
  `latest-compatible` and exact versions where applicable. Test selection,
  defaults, policy limits and cooldowns separately from spelling changes.
- [ ] Verify skill discovery, CLI examples and cross-references. Run the
  [contributor checks](docs/contributing.md) and full test suite.

## 3. Organize documentation around user goals

- [ ] Shorten the README and add a getting started guide.
- [ ] Document application maintenance, application upgrades and library
  maintenance. Explain how to choose a workflow for a hybrid project.
- [ ] Separate individual skill instructions from configuration, CLI and
  review format references. Check existing links after moving documents.
- [ ] Document the manual compatibility transition until the new skill ships.

## 4. Coordinate maintenance with `maintain-project`

- [ ] Inspect project instructions, identify applicable skills and explain
  the proposed workflow. Support orientation, maintenance and upgrades.
- [ ] Coordinate the following steps while preserving each skill's approval
  and validation requirements. Skip inapplicable or completed work.

1. Establish the minimum supported versions. Run `run-pyupgrade`, then
   `run-django-upgrade` for Django projects unless the project specifies another order.
2. Run `scan-deprecations` after the rewrites. Use `fix-deprecations` for
   applicable warning groups.
3. Run `update-application-dependencies` within the existing compatibility
   requirements. Keep Django within the agreed release series.
4. Scan again and address warnings introduced by dependency updates.
5. Verify the result and summarize completed, skipped, deferred and blocked
   work. Identify where to resume after an interruption.

Routine maintenance ends here. For an application upgrade, guide the developer
through the manual transition until milestones 5 and 6 are complete.

## 5. Introduce `change-supported-versions` in planning mode

Start with read-only planning for single uv applications, with or without Django.

- [ ] Identify supported versions, development and production interpreters,
  CI matrices, tool settings, dependency constraints and deployment requirements.
  Explain differences before treating them as inconsistencies.
- [ ] Accept explicit targets or research release support, compatibility and
  project constraints. Recommend a migration path, including intermediate
  versions where needed. Let the developer choose the support policy.
- [ ] Report affected files, dependency conflicts, external work, uncertainties
  and validation steps. Trial the plan on real applications before enabling edits.

## 6. Apply agreed changes to supported versions

- [ ] Preview changes to Python requirements, `.python-version`, Django pins,
  tooling, local environment configuration, CI and documentation as applicable.
- [ ] Resolve the transition in isolation. Review additions, removals,
  downgrades and updates together. Preserve unrelated edits and existing
  approval requirements. Test failure recovery before enabling writes.
- [ ] Apply approved changes and verify the interpreter, lockfile and test
  environment. Report compatibility fixes still needed. Establish a valid
  lockfile before resuming routine dependency updates.
- [ ] Report external deployment work separately. Leave infrastructure
  repositories, production deployment and library support matrix edits out of scope.

## 7. Coordinate the complete application upgrade

- [ ] Start with routine maintenance. Use `change-supported-versions` to
  plan the upgrade and confirm the intended support policy.
- [ ] For each agreed migration step, adopt the new requirements and resolve
  immediate compatibility issues. Coordinate rewrites with the transition
  when removed APIs would prevent validation.
- [ ] Update dependencies under the new constraints. Complete rewrites for
  the new minimum versions, scan and fix deprecations, then validate before
  proceeding. Change Python and Django separately when compatibility permits.

## 8. Validate against real projects

Run trials throughout development and repeat full workflows before release.

- [ ] Verify direct reviews, separate batch approval, tests and commit behavior
  in a real application. These trials remain outstanding from the earlier roadmap.
- [ ] Exercise routine maintenance, Python-only, Django-only, combined and
  staged upgrades, including projects with external deployment configuration.
- [ ] Check dependency conflicts, existing test failures, interrupted runs and
  projects requiring no changes. Document limitations and recovery steps.

## Implementation history through 0.5.0

The following notes retain the original implementation details and skill names.

### Preliminary code quality work

- [x] Migrate the suite to pytest with shared fixtures and parameterisation.
- [x] Extract release-note handling and shared uv commands. Review files over
  1,000 lines for further splits.
- [x] Require concise docstrings on public plugin functions and methods.
- [x] Annotate plugin scripts and run mypy in GitHub Actions.
- [x] Document the [local checks](docs/contributing.md) and retain both test interpreters.

### 1. Simplify the plugin

- [x] Require [exact direct pins](docs/exact-pins.md) for uv applications.
  Stop on unsupported declarations and explain how to migrate. Preserve
  Python version ranges and separate resolver constraints.
- [x] Verify that the remaining pip-tools project can install a frozen plugin
  release or dedicated branch independently. Document and test that installation
  before removing pip-tools support, CLI options, resolver code, tests and docs
  from the main branch.
- [x] Replace the plugin's cooldown-hours setting and CLI overrides with native
  uv policy, for example `exclude-newer = "3 days"` under `[tool.uv]`. Verify
  how uv.lock records effective settings, including absolute dates, relative
  durations, package exceptions and per-index cutoffs. Let uv resolve settings
  and keep actionable explanations for excluded releases.
- [x] Confirm uv 0.13.8 as the proposed minimum. Test the minimum combination
  and recent Python and uv together in CI. Keep Python 3.10 temporarily until
  the remaining applications migrate.

### 2. Configure application update policies

- [x] Apply per-dependency limits during discovery, review and companion verification.
  Use the stricter ceiling when the caller also specifies a maximum update type.

```toml
[tool.python-update-clanker.allowed-updates]
django = "patch"
pillow = "minor"

[tool.python-update-clanker.preapproved-companions]
psycopg = ["psycopg-binary"]
```

Validate canonical distribution names and settings before starting. Patch
keeps the major and minor, minor keeps the major, and unlisted packages can
take any compatible stable release. Retain the existing directional companion
rules and [lockstep verification](docs/check-companion-changes.md).

### 3. Coordinate direct reviews with an update-dependencies skill

- [x] Added the update-dependencies skill.

1. Read the project's instructions, use its required uv version, validate
   settings and pins, run `uv lock --check` and snapshot the starting files.
2. Ask whether to take one update per dependency or repeat until none remain.
   Ask separately whether to request every approval or allow automatic
   approval for this pass. Require explicit opt-in.
3. Use [candidate discovery](docs/list-candidates.md) across dependencies,
   groups and extras. Queue each candidate or cooldown package once, even
   when its exact pin excludes the candidate. Report unsupported or conflicting
   inputs and skip current packages.
4. Use [dependency review](docs/review-package-update.md) with next-compatible,
   the current lock and the configured ceiling. Assess release notes, project
   usage, resolver evidence, cooldowns and all companion changes.
5. Show the report before applying anything. In manual mode ask for each
   proposal. A decline ends that dependency's review. In automatic mode approve
   only valid no_blockers verdicts or separately authorized, verified companion
   changes. A companion rule alone cannot authorize a declaration edit.
6. Defer proposals with unresolved findings, other companion changes, invalid
   assessments or unexpected lock differences. Record the dependency, target version and
   reason. Report cooldowns, technical failures and exhausted searches.
7. Repeat only after applying an update and lock check. Revisit deferred
   targets in order against the current lock, show refreshed findings and ask
   for approval. Report targets that no longer resolve.

### 4. Apply approved changes safely

- [x] Verified direct previews, approval checks and rollback with offline uv projects.

Build and test Python helpers before enabling writes in the skill.

- Work in a disposable copy with matching uv configuration and local dependencies.
  Update only the approved pin, preserving extras, groups and markers.
- Regenerate the scratch lock with `uv lock --upgrade-package "NAME==VERSION"`.
  Compare versions, additions, removals, sources and markers with the review.
  Require separate approval for discrepancies.
- Verify that the working files still match this step's baseline. Apply the
  approved files together and run `uv lock --check`. Restore this step's
  baseline on failure, preserving earlier approvals and unrelated edits.

### 5. Update transitive dependencies as a batch

- [x] Implemented separate manual batch approval for single applications. Workspaces remain unsupported.

After all direct reviews, snapshot the updated lock. Exclude all direct names
and workspace members, including skipped declarations. Verify workspace
discovery before enabling this for workspaces. In a scratch copy, run one
uv lock command with an upgrade flag for each remaining registry dependency.
Skip an empty batch. Preserve cooldowns and reject changes to direct versions,
sources or marker coverage. Investigate major upgrades, source changes and
sensitive runtime paths. Show all changes and unresolved findings. Always ask
for separate batch approval. Apply only the verified lock and roll back on
validation failure.

### 6. Test and commit

- [x] Added test and commit instructions to the skill.

Sync the test environment from the approved lock and run the project's full
suite using its own instructions. Diagnose failures before committing. Create
one commit containing only approved dependency changes. Skip the commit when
nothing changed.

### Support libraries

- [x] Review dependency ranges using the confirmed Python and optional Django
  support matrix. Identify common minimum versions and conflicting bounds.
  Preview changes and test minimum and latest combinations in isolated environments.
  See the [library workflow](docs/library.md).
