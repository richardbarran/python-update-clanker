# Dependency update review JSON format 2.0

For uv applications, dependency checks require [exact pins for all direct dependencies](exact-pins.md).

Use the [review-dependency-update skill](../plugins/python-update-clanker/skills/review-dependency-update/SKILL.md)
in the target checkout. Use your agent's skill invocation syntax with these arguments.

```text
review-dependency-update PACKAGE [TARGET] [--max-update {patch,minor}] [--json]
```

- Use `latest-compatible` or omit `TARGET` for the latest stable update allowed by the project's constraints.
- Use `next` for the next stable release, even if it conflicts.
- Use `next-compatible` for the earliest stable release that resolves. Add
  `--max-update patch` to stay within the current major and minor or
  `--max-update minor` to stay within the current major. Both ceilings keep
  the current version epoch.
- Supply an exact newer PEP 440 version for a specific release. PyPI must have
  at least one non-yanked file for it.

For example, `review-dependency-update django 5.2.3 --json` requests one JSON
object without code fences or commentary. Omit `--json` for interactive Markdown.
The Python helper supplies resolver and release evidence to the skill.
Calling it directly skips the project impact assessment.

## Update policies

Set optional limits in the application’s `pyproject.toml`.

```toml
[tool.python-update-clanker.allowed-updates]
django = "patch"
django-filter = "minor"
```

Use canonical distribution names. Lowercase the name and replace each run of
dots, underscores or hyphens with one hyphen. For example, use `django-filter`
for `Django_Filter`. The plugin validates the entire table before discovery
or review, including entries for packages outside the current environment.

| Setting | From 5.2.10, consider | Exclude |
|---|---|---|
| `"patch"` | 5.2.11 | 5.3 and 6.0 |
| `"minor"` | 5.2.11 and 5.3 | 6.0 |
| No entry | All newer stable public releases | No version ceiling |

Both limits preserve the version epoch. They apply to the requested dependency
in every mode. A stricter `--max-update` narrows `next-compatible`. It cannot
widen the project limit. An exact target outside the limit returns
`invalid_target` before resolution. If no eligible stable release remains,
the helper returns `no_next_release` for `next` or `no_newer_release` otherwise.

Limits guide plugin selection. They do not change uv’s dependency constraints
or authorize updates. Keep [exact direct pins](exact-pins.md) and review any
companion changes separately.

## Scope

The skill reads the project's documentation, configuration and lockfiles.
It discovers dependency files without requiring paths from the caller.
The helper resolves the proposal without updating the project's lockfiles or
installing the candidate into the project environment.

- For uv, the resolver checks the lock across the declared Python range.
  Every mode checks the locked versions across all dependency groups and extras.
  The reader uses the same in-memory `pylock.toml` export as candidate discovery.
  It evaluates markers for the project interpreter and requires one active registry pin.
  If uv cannot export them together, the review reports a technical error
  with the uv diagnostic.
- In uv projects every review temporarily relaxes the requested direct pin.
  The report identifies those bounds. Other direct pins stay fixed.

The skill reviews the requested dependency's release notes from the first newer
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

For uv projects only, a caller can [check pre-approved companion updates](check-companion-changes.md)
after the review. The review verdict and JSON schema stay the same.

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
  `exclude-newer` to enforce the cutoff during resolution. See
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
the project setting blocked a source-only dependency in `uv lock --dry-run`.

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

Use uv 0.13.8 or later. Set [uv’s native cutoff](https://docs.astral.sh/uv/reference/settings/#exclude-newer)
in the application’s `pyproject.toml`. In `uv.toml`, omit the table header.

```toml
[tool.uv]
exclude-newer = "3 days"
exclude-newer-package = { django = "7 days" }
```

To migrate from `[tool.python-update-clanker].cooldown-hours = 72`, remove
that key, add the three-day setting above and run `uv lock`. Inspect the
diff and run `uv lock --check`. The plugin rejects the retired key so an
existing cooldown cannot silently disappear. Remove `--ignore-cooldown`
and `--cooldown-hours` from callers. These overrides are no longer available.

A duration advances with the clock. An absolute timestamp such as
`"2026-03-10T12:00:00Z"` stays fixed. uv compares individual distribution
files with the cutoff and excludes a file uploaded exactly at that instant.
A package-specific value overrides the global setting. Setting a package’s
value to `false` exempts that package. Review exceptions carefully.

The helper uses uv’s dry-run resolution for targets and companions, including
per-index policies. uv can select an older eligible companion. When resolution
fails and uv explicitly reports filtering by `exclude-newer`, the helper
returns the diagnostic as a cooldown reason. A generic conflict alone does
not establish that a release was filtered.

- With `latest-compatible` or no target, try stable releases from newest to oldest.
- With `next-compatible`, try them from oldest to newest within the ceiling.
- With `next` or an exact version, check only the requested release.

Automatic searches continue past deferred versions. If none resolves, report
the first deferred target in search order when one exists. A deferred review
skips changelog analysis. Successful reviews still cover intermediate releases.
For a fixed cutoff, waiting will not make a later upload eligible.

## Response fields

The plugin maintains the [JSON Schema](../plugins/python-update-clanker/schemas/review-dependency-update.json)
independently of its release version. All eight fields are required. No extra
fields are allowed.

| Field | Type | Meaning |
| --- | --- | --- |
| `schema_version` | string | Exactly `"2.0"` for this contract. |
| `verdict` | string | One of the seven outcomes below. |
| `reason` | string | One non-empty sentence suitable for notifications or logs. Identify the specific outcome or failure. |
| `package` | string | Requested distribution name in canonical PyPI form. |
| `locked_version` | string or null | Current registry version in uv.lock. Use null if unknown or ambiguous. |
| `packages` | object | Map package names to proposed version strings. |
| `removed_packages` | array | Unique package names proposed for removal. Use `[]` for none. |
| `report` | string | Self-contained Markdown for a merge request. Only `cooldown`, `technical_error` and `invalid_target` allow an empty string. |

Use lowercase names. Replace each run of dots, underscores or hyphens with
one hyphen. Keep version strings intact.

Include the requested dependency whenever a valid target is known, even if
resolution fails. Include companion additions, updates and downgrades.
Omit unchanged companions. Use `{}` when there is no valid proposal.
Keep removals separate. A proposed version alone does not establish compatibility.

## Verdicts and precedence

Apply the first matching rule. Consider conflicts for the selected target,
excluding skipped candidates when a later choice succeeds.

| Priority | Verdict | Condition | Suggested caller action |
| --- | --- | --- | --- |
| 1 | `invalid_target` | Malformed, unavailable, yanked-only or non-newer target, or no newer stable release within the requested ceiling before applying the cooldown. | Stop and log the reason. |
| 2 | `technical_error` | An operational failure prevents the review. Examples include network failures, missing or stale locks, and resolver execution errors. | Stop and log the failing step. |
| 3 | `cooldown` | uv reports filtering the target or a companion. | Check the cutoff before retrying. |
| 4 | `cannot_install` | Python or dependency conflict, no compatible release, confirmed project break, or required notes unavailable after independent checks. | Notify a developer. |
| 5 | `needs_review` | Unclear scope, uncertain compatibility or impact, or divergent proposals. | Request the specific check in the report. |
| 6 | `companion_changes_required` | Review passed and another dependency must change, including an addition or removal. | Decide how to review the companion changes. |
| 7 | `no_blockers` | Resolution and impact review passed for an independent update. | Open an MR with the report. |

A failed lookup that prevents verification is a technical error. If completed
checks establish that release notes are missing, use `cannot_install`.
An explicitly empty changelog entry can still be assessed.

### Report contents

Follow the [plugin writing rules](../plugins/python-update-clanker/WRITING.md).
Summarize the update and relevant changelog entries. Cite upstream sources
and project paths. Separate confirmed findings from risks and required actions.
Include the interpreter, platform, files, resolution outcomes and relaxed
constraints. List previous and proposed companion versions, additions and
removals. Identify unreviewed changes and any limits on the assessment.

## Calling applications

Version 2.0 renames `current_version` to `locked_version`. Update validators
and callers together. Generate a fresh review before applying changes.
Callers migrating from 1.0 must also handle the `cooldown` verdict added in 1.1.

A Python script or other caller can use any agent that can execute the skill.
If supported, supply the plugin schema to constrain generation. Extract the
assistant response from any provider-specific envelope. Validate it against
the published schema before acting. Check that the requested name and target
match the review and that no package appears in both collections.
Reject missing, malformed, incompatible or inconsistent responses. Report
such failures separately from a valid `technical_error` verdict.

## Examples

These fictional reviews use abbreviated reports.

### Independent update

```json
{
  "schema_version": "2.0",
  "verdict": "no_blockers",
  "reason": "Alpha 1.1 resolves independently and the changed API is unused.",
  "package": "alpha",
  "locked_version": "1.0",
  "packages": {"alpha": "1.1"},
  "removed_packages": [],
  "report": "## Alpha 1.1\n\nThe [release notes](https://example.org/alpha/1.1) describe a new parser option. The calls in `app/parser.py` use the default.\n\nThe uv.lock check passed on Linux with Python 3.12."
}
```

### Companion changes

```json
{
  "schema_version": "2.0",
  "verdict": "companion_changes_required",
  "reason": "Alpha 2.0 requires Beta 2.0 and removes Gamma.",
  "package": "alpha",
  "locked_version": "1.0",
  "packages": {"alpha": "2.0", "beta": "2.0"},
  "removed_packages": ["gamma"],
  "report": "## Companion changes\n\n- Beta changes from 1.0 to 2.0.\n- Gamma 1.2 is removed.\n\nReview these changes separately."
}
```

### Uncertain impact

```json
{
  "schema_version": "2.0",
  "verdict": "needs_review",
  "reason": "The impact of an Alpha API change needs verification.",
  "package": "alpha",
  "locked_version": "1.0",
  "packages": {"alpha": "1.1"},
  "removed_packages": [],
  "report": "## Check the Alpha API\n\nConfirm whether the application relies on the changed default."
}
```

### Missing release notes

```json
{
  "schema_version": "2.0",
  "verdict": "cannot_install",
  "reason": "No release notes are available for Alpha 1.1.",
  "package": "alpha",
  "locked_version": "1.0",
  "packages": {"alpha": "1.1"},
  "removed_packages": [],
  "report": "## Blocker\n\nThe upstream changelog, release page and source archive omit Alpha 1.1. The impact remains unknown."
}
```

### Operational failure

```json
{
  "schema_version": "2.0",
  "verdict": "technical_error",
  "reason": "uv reports that uv.lock no longer matches the project configuration. Run uv lock from the application root, review git diff -- uv.lock, then retry the review.",
  "package": "alpha",
  "locked_version": null,
  "packages": {},
  "removed_packages": [],
  "report": ""
}
```

### Invalid target

```json
{
  "schema_version": "2.0",
  "verdict": "invalid_target",
  "reason": "The project already pins Alpha 1.1.",
  "package": "alpha",
  "locked_version": "1.1",
  "packages": {},
  "removed_packages": [],
  "report": ""
}
```

### Deferred update

```json
{
  "schema_version": "2.0",
  "verdict": "cooldown",
  "reason": "uv excluded Alpha 2.0 because it was uploaded after the cutoff.",
  "package": "alpha",
  "locked_version": "1.0",
  "packages": {"alpha": "2.0"},
  "removed_packages": [],
  "report": ""
}
```
