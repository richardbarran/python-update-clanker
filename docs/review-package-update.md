# Package update review JSON format 1.0

Use the [review-package-update skill](../plugins/python-update-clanker/skills/review-package-update/SKILL.md)
in the target checkout. Use your agent's skill invocation syntax with these arguments.

```text
review-package-update PACKAGE [TARGET] [--json]
```

- Omit `TARGET` for the latest stable upgrade allowed by the project's constraints.
- Use `bump` for the next stable release, even if it conflicts.
- Supply an exact newer PEP 440 version for a specific release. PyPI must have
  at least one non-yanked file for it.

For example, `review-package-update django 5.2.3 --json` requests one JSON
object without code fences or commentary. Omit `--json` for interactive Markdown.
The Python helper supplies resolver and release evidence to the skill.
Calling it directly skips the project impact assessment.

## Scope

The skill reads the project's documentation, configuration and lockfiles.
It discovers dependency files without requiring paths from the caller.
It leaves the checkout and target environment unchanged.

- For uv, the resolver checks the lock across the declared Python range.
- For pip-tools, the skill checks each applicable `.in` file against its
  adjacent compiled `.txt`. It processes inputs before files that use their
  compiled output. Results cover the compilation platform and the Python
  version in the compiled header.
- Explicit targets can relax bounds on the requested package during review.
  The report identifies those bounds. Other direct pins stay fixed.

The skill reviews the requested package's release notes from the first newer
release through the target. It checks relevant project usage, configuration,
templates and tests. It does not independently review companion release notes
or run the upgraded application. Keep normal MR review and CI checks.

If the changelog omits a release, the helper checks public GitHub releases
without a token. If notes are still missing, it looks for a changelog in the
target version's source archive on PyPI. It reads the archive without
extracting files or running code. The report explains any remaining gaps.

## Response fields

The plugin maintains the [JSON Schema](../plugins/python-update-clanker/schemas/review-package-update.json)
independently of its release version. All eight fields are required. No extra
fields are allowed.

| Field | Type | Meaning |
| --- | --- | --- |
| `schema_version` | string | Exactly `"1.0"` for this contract. |
| `verdict` | string | One of the six outcomes below. |
| `reason` | string | One non-empty sentence suitable for notifications or logs. Identify the specific outcome or failure. |
| `package` | string | Requested distribution name in canonical PyPI form. |
| `current_version` | string or null | Unique current pin among files using the package. Use null if unknown or if pins differ. |
| `packages` | object | Map package names to proposed version strings. |
| `removed_packages` | array | Unique package names proposed for removal. Use `[]` for none. |
| `report` | string | Self-contained Markdown for a merge request. Only `technical_error` and `invalid_target` allow an empty string. |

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
| 1 | `invalid_target` | Malformed, unavailable, yanked-only or non-newer target, or no newer eligible release. | Stop and log the reason. |
| 2 | `technical_error` | An operational failure prevents assessment. Examples include network failures, missing or stale locks, and resolver execution errors. | Stop and log the failing step. |
| 3 | `cannot_install` | Python or dependency conflict, no compatible release, confirmed project break, or required notes unavailable after independent checks. | Notify a developer. |
| 4 | `needs_review` | Unclear scope, uncertain compatibility or impact, or divergent proposals. | Request the specific check in the report. |
| 5 | `companion_changes_required` | Review passed and another package must change, including an addition or removal. | Decide how to review the companion changes. |
| 6 | `no_blockers` | Resolution and impact review passed for an independent upgrade. | Open an MR with the report. |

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
  "schema_version": "1.0",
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
  "schema_version": "1.0",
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
  "schema_version": "1.0",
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
  "schema_version": "1.0",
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
  "schema_version": "1.0",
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
  "schema_version": "1.0",
  "verdict": "invalid_target",
  "reason": "The project already pins Alpha 1.1.",
  "package": "alpha",
  "current_version": "1.1",
  "packages": {},
  "removed_packages": [],
  "report": ""
}
```
