# Package update review JSON format 1.1

For uv applications, dependency checks require [exact pins for all direct dependencies](exact-pins.md).

Use the [review-package-update skill](../plugins/python-update-clanker/skills/review-package-update/SKILL.md)
in the target checkout. Use your agent's skill invocation syntax with these arguments.

```text
review-package-update PACKAGE [TARGET] [--max-update {patch,minor}] [--ignore-cooldown] [--json]
```

- Omit `TARGET` for the latest stable upgrade allowed by the project's constraints.
- Use `bump` for the next stable release, even if it conflicts.
- Use `next-compatible` for the earliest stable release that resolves. Add
  `--max-update patch` to stay within the current major and minor or
  `--max-update minor` to stay within the current major. Both ceilings keep
  the current version epoch.
- Supply an exact newer PEP 440 version for a specific release. PyPI must have
  at least one non-yanked file for it.

For example, `review-package-update django 5.2.3 --json` requests one JSON
object without code fences or commentary. Omit `--json` for interactive Markdown.
The Python helper supplies resolver and release evidence to the skill.
Calling it directly skips the project impact assessment.

## Scope

The skill reads the project's documentation, configuration and lockfiles.
It discovers dependency files without requiring paths from the caller.
The helper resolves the proposal without updating the project's lockfiles or
installing the candidate into the project environment.

- For uv, the resolver checks the lock across the declared Python range.
  Every mode checks the locked versions across all dependency groups and extras.
  If uv cannot export them together, the review reports a technical error
  with the uv diagnostic.
- For pip-tools, the skill checks each applicable `.in` file against its
  adjacent compiled `.txt`. It processes inputs before files that use their
  compiled output. Results cover the compilation platform and the Python
  version in the compiled header.
- In uv projects every review temporarily relaxes the requested direct pin.
  In pip-tools projects explicit targets can also relax ranges.
  The report identifies those bounds. Other direct pins stay fixed.

The skill reviews the requested package's release notes from the first newer
release through the target. It checks relevant project usage, configuration,
templates and tests. It does not independently review companion release notes
or run the upgraded application. Keep normal MR review and CI checks.

On request, the skill displays upstream changelog entries with their original
wording and order, subject to applicable quotation limits. It can reformat
markup for readability and preserves that markup for requests for raw text.
It links to the source used for the entry when available. For entries shipped
in a source archive, it identifies the archive member and links to the release
files on PyPI.

The helper reads linked documents separately so that text from one document
cannot spill into another release. Identical entries share a single citation
when available. If linked documents disagree about a release or omit it,
the helper checks public GitHub releases
without a token. If notes are still missing, it looks for a changelog in the
target version's source archive on PyPI. It reads the archive without
extracting files or running code. The report explains any remaining gaps.

For uv projects only, a caller can [check pre-approved companion upgrades](check-companion-changes.md)
after the review. The review verdict and JSON schema stay the same. Pip-tools
projects require manual companion approval.

## Security

`no_blockers` means the release passed the compatibility review. The review
uses release notes and project usage. When the helper opens a source archive,
it reads the changelog files only. Malware in a build script or wheel can
therefore go unnoticed.

uv can run a package's build backend to obtain dependency metadata before you
approve the update, including during a dry run. This applies to the target
release and other dependencies. See
[uv's dependency metadata documentation](https://docs.astral.sh/uv/concepts/resolution/#dependency-metadata).

- Set a [release cooldown](#release-cooldown) to give PyPI time to quarantine
  reported malware. Three days is a reasonable starting point. Use uv's
  `exclude-newer` to enforce the cutoff during resolution. The plugin checks
  companion release ages after resolution. See
  [PyPI's cooldown guidance](https://blog.pypi.org/posts/2026-04-02-incident-report-litellm-telnyx-supply-chain-attack/#dependency-cooldowns).
- Run the review, first install and tests in an isolated, disposable environment
  with test data. Keep production access, credentials, the SSH agent, host
  home directories and the container runtime socket outside that environment.

Where possible, disable source builds for third-party dependencies. Add
this setting to the target project's `pyproject.toml` in the review environment.

```toml
[tool.uv]
no-build = true
```

If the project uses `uv.toml`, set `no-build = true` at its top level instead.
This setting also affects other uv operations in that project. In uv 0.13.6,
the project setting blocked a source-only dependency in both `uv lock --dry-run`
and `uv pip compile`. Setting `UV_NO_BUILD=1` alone still allowed the build
backend to run during `uv pip compile`.

With [source builds disabled](https://docs.astral.sh/uv/reference/settings/#no-build),
resolution can fail if a dependency has no usable wheel. uv can reuse cached
wheels and may still build workspace projects and editable dependencies.
Keep the environment isolated. The helper also runs third-party tooling
in separate uv environments, outside the target project's build policy.

For initial discovery, [list candidates](list-candidates.md) reads existing
pins and queries PyPI without resolving or building candidate releases.

These controls reduce exposure during review and testing. An undetected
malicious release can still run with production permissions after deployment.

## Release cooldown

Set a minimum release age in the target project's root `pyproject.toml`.
Both uv and pip-tools projects support this setting.

```toml
[tool.python-update-clanker]
cooldown-hours = 72
```

Omit the setting to disable the cooldown. Use a strictly positive integer.
Zero, negative numbers, floats, strings and booleans produce `technical_error`.

The helper measures age from the earliest non-yanked PyPI file upload for
each release. It uses one UTC reference time throughout the review. A release
exactly 72 hours old passes a 72-hour cooldown. If the helper cannot establish
eligibility from upload times, the skill returns `technical_error`.

- With no target, the helper tries stable releases from newest to oldest.
  It skips recent candidates and proposals that require recent companions.
  If none qualifies and at least one was deferred, it reports the newest
  deferred candidate.
- `next-compatible` tries stable releases from oldest to newest within the
  requested ceiling. It uses the same cooldown checks and reports the oldest
  deferred candidate if none qualifies.
- `bump` checks only the next stable release. An exact target checks only that
  version. Neither mode substitutes a different version.
- After resolution, the helper queries PyPI for companion additions, upgrades
  and downgrades. Removals and unchanged pins need no age check. A recent
  companion defers that proposal. The helper does not re-resolve the same
  target with alternative companion pins.
- Deferred reviews skip changelog analysis. Eligible reviews still cover
  intermediate releases, regardless of age.

Use `review-package-update django bump --ignore-cooldown` to bypass the plugin's
age checks once. Configuration validation still applies.

uv also supports [dependency cooldowns](https://docs.astral.sh/uv/concepts/resolution/#dependency-cooldowns)
through a resolver setting in `pyproject.toml`.

```toml
[tool.uv]
exclude-newer = "72 hours"
```

The plugin filters review proposals. uv filters files during dependency
resolution, including outside this skill. Both settings can coexist.
`--ignore-cooldown` leaves uv restrictions in place.

## Response fields

The plugin maintains the [JSON Schema](../plugins/python-update-clanker/schemas/review-package-update.json)
independently of its release version. All eight fields are required. No extra
fields are allowed.

| Field | Type | Meaning |
| --- | --- | --- |
| `schema_version` | string | Exactly `"1.1"` for this contract. |
| `verdict` | string | One of the seven outcomes below. |
| `reason` | string | One non-empty sentence suitable for notifications or logs. Identify the specific outcome or failure. |
| `package` | string | Requested distribution name in canonical PyPI form. |
| `current_version` | string or null | Unique current pin among files using the package. Use null if unknown or if pins differ. |
| `packages` | object | Map package names to proposed version strings. |
| `removed_packages` | array | Unique package names proposed for removal. Use `[]` for none. |
| `report` | string | Self-contained Markdown for a merge request. Only `cooldown`, `technical_error` and `invalid_target` allow an empty string. |

Use lowercase names. Replace each run of dots, underscores or hyphens with
one hyphen. Keep version strings intact.

Include the requested package whenever a valid target is known, even if
resolution fails. Include companion additions, upgrades and downgrades.
Omit unchanged companions. Use `{}` when there is no valid proposal.
Keep removals separate. A proposed version alone does not establish compatibility.

## Verdicts and precedence

Apply the first matching rule. Consider conflicts for the selected target,
excluding skipped candidates when a later choice succeeds.

| Priority | Verdict | Condition | Suggested caller action |
| --- | --- | --- | --- |
| 1 | `invalid_target` | Malformed, unavailable, yanked-only or non-newer target, or no newer stable release within the requested ceiling before applying the cooldown. | Stop and log the reason. |
| 2 | `technical_error` | An operational failure prevents assessment. Examples include network failures, missing or stale locks, and resolver execution errors. | Stop and log the failing step. |
| 3 | `cooldown` | The target or a proposed companion is too recent. | Retry later. |
| 4 | `cannot_install` | Python or dependency conflict, no compatible release, confirmed project break, or required notes unavailable after independent checks. | Notify a developer. |
| 5 | `needs_review` | Unclear scope, uncertain compatibility or impact, or divergent proposals. | Request the specific check in the report. |
| 6 | `companion_changes_required` | Review passed and another package must change, including an addition or removal. | Decide how to review the companion changes. |
| 7 | `no_blockers` | Resolution and impact review passed for an independent upgrade. | Open an MR with the report. |

A failed lookup that prevents verification is a technical error. If completed
checks establish that release notes are missing, use `cannot_install`.
An explicitly empty changelog entry can still be assessed.

### Multiple requirements files

Combine results from all applicable files. A confirmed conflict in one file
blocks the upgrade. A file that does not use the requested package needs no
upgrade. A file already at or above the target keeps its version.

Compare resulting direct and transitive versions, including unchanged pins.
If versions differ, use `needs_review` unless a higher priority applies.
Name the discrepancy in `reason` and list the files and versions in `report`.
Omit ambiguous proposals from both collections. Keep the requested target
when known and explain any file already above it. Document different starting
versions even if they converge.

### Report contents

Follow the [plugin writing rules](../plugins/python-update-clanker/WRITING.md).
Summarize the upgrade and relevant changelog entries. Cite upstream sources
and project paths. Separate confirmed findings from risks and required actions.
Include the interpreter, platform, files, resolution outcomes and relaxed
constraints. List previous and proposed companion versions, additions and
removals. Identify unreviewed changes and any limits on the assessment.

## Calling applications

Version 1.1 adds the `cooldown` verdict without changing the eight fields.
Update 1.0 validators and verdict handling before consuming 1.1 responses.

A Python script or other caller can use any agent that can execute the skill.
If supported, supply the plugin schema to constrain generation. Extract the
assistant response from any provider-specific envelope. Validate it against
the published schema before acting. Check that the requested name and target
match the assessment and that no package appears in both collections.
Reject missing, malformed, incompatible or inconsistent responses. Report
such failures separately from a valid `technical_error` verdict.

## Examples

These fictional assessments use abbreviated reports.

### Independent upgrade

```json
{
  "schema_version": "1.1",
  "verdict": "no_blockers",
  "reason": "Alpha 1.1 resolves independently and the changed API is unused.",
  "package": "alpha",
  "current_version": "1.0",
  "packages": {"alpha": "1.1"},
  "removed_packages": [],
  "report": "## Alpha 1.1\n\nThe [release notes](https://example.org/alpha/1.1) describe a new parser option. The calls in `app/parser.py` use the default.\n\nThe uv.lock check passed on Linux with Python 3.12."
}
```

### Companion changes

```json
{
  "schema_version": "1.1",
  "verdict": "companion_changes_required",
  "reason": "Alpha 2.0 requires Beta 2.0 and removes Gamma.",
  "package": "alpha",
  "current_version": "1.0",
  "packages": {"alpha": "2.0", "beta": "2.0"},
  "removed_packages": ["gamma"],
  "report": "## Companion changes\n\n- Beta changes from 1.0 to 2.0.\n- Gamma 1.2 is removed.\n\nReview these changes separately."
}
```

### Divergent versions

```json
{
  "schema_version": "1.1",
  "verdict": "needs_review",
  "reason": "Production and local requirements resolve different versions of Beta.",
  "package": "alpha",
  "current_version": "1.0",
  "packages": {"alpha": "1.1"},
  "removed_packages": [],
  "report": "## Check the Beta constraints\n\n- `prod.in` resolves Beta 1.0.\n- `local.in` resolves Beta 2.0."
}
```

### Missing release notes

```json
{
  "schema_version": "1.1",
  "verdict": "cannot_install",
  "reason": "No release notes are available for Alpha 1.1.",
  "package": "alpha",
  "current_version": "1.0",
  "packages": {"alpha": "1.1"},
  "removed_packages": [],
  "report": "## Blocker\n\nThe upstream changelog, release page and source archive omit Alpha 1.1. The impact remains unknown."
}
```

### Operational failure

```json
{
  "schema_version": "1.1",
  "verdict": "technical_error",
  "reason": "Recompile the stale prod.txt file before reviewing Alpha.",
  "package": "alpha",
  "current_version": null,
  "packages": {},
  "removed_packages": [],
  "report": ""
}
```

### Invalid target

```json
{
  "schema_version": "1.1",
  "verdict": "invalid_target",
  "reason": "The project already pins Alpha 1.1.",
  "package": "alpha",
  "current_version": "1.1",
  "packages": {},
  "removed_packages": [],
  "report": ""
}
```

### Deferred upgrade

```json
{
  "schema_version": "1.1",
  "verdict": "cooldown",
  "reason": "Alpha 2.0 is within the 72-hour cooldown.",
  "package": "alpha",
  "current_version": "1.0",
  "packages": {"alpha": "2.0"},
  "removed_packages": [],
  "report": ""
}
```
