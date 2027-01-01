# List direct dependency updates

For uv applications, dependency checks require [exact pins for all direct dependencies](exact-pins.md).

Run the script from the target project root with uv. It prints Markdown by default.
Set `plugin` to the absolute plugin root containing `bin/` and `uv.lock`.

```sh
python3 "$plugin/bin/dependency_update.py" list
python3 "$plugin/bin/dependency_update.py" list --mode latest --json
```

The script queries public PyPI for package names. Use it with public dependencies.
It reads existing locks without resolving, installing or reviewing the proposed
updates. Keep the locks current. Pass the selected dependency and exact target version to
the review skill for compatibility and release notes.

## Scope

- For uv, the script reads project dependencies, extras and dependency groups
  and runs an offline `uv export --locked --no-build --format pylock.toml`. Workspaces and dynamic dependencies
  are unsupported. The export stays in memory. Local paths and direct URLs do not count as registry pins.
- Markers are evaluated for the selected interpreter and current platform.
  Only direct dependencies appear in the report. Resolver constraints can
  restrict these dependencies without adding new ones. Conflicting declarations
  produce a conflict. The legacy `--uv` selector is still accepted.

## Selection and output

Both modes apply the project’s [dependency limits](review-dependency-update.md#update-policies)
before checking release dates. When a limit excludes every newer stable
release, the row is `up_to_date` with an explanation in `reason`.

The default `next` mode selects the next stable release. `latest` selects
the newest stable release outside cooldown, or reports the newest as deferred
if all are too recent. Both skip yanked files and local versions.

## Cutoffs and JSON migration

Use uv 0.13.8 or later. Configure [native release cutoffs](review-dependency-update.md#release-cooldown)
and update the lock with `uv lock`. The export checks that the lock is current.
Discovery uses the global and per-package settings in `uv.lock`, including
absolute cutoffs and exemptions. It measures relative durations at one UTC
instant for the entire listing. The earliest non-yanked PyPI upload must
precede the cutoff. Incomplete evidence that cannot establish eligibility
produces a technical error.

Discovery is a preview. The lock does not record per-index cutoff overrides,
and the earliest file may be incompatible with the application. Review both
`candidate` and `cooldown` rows with `next-compatible` to let uv resolve
against its actual indexes and supported environments.

Candidate JSON **3.0** and dependency review JSON **2.0** rename
`current_version` to `locked_version`. Candidate mode `next` replaces `bump`.

Candidate JSON **2.0** removed the top-level `cooldown_hours`. Read each
row’s `exclude_newer` instead. It contains the lock-derived UTC timestamp or
`null` when no lock cutoff applies to that package. Update validators and
remove `--cooldown-hours` before upgrading.

The [JSON schema](../plugins/python-update-clanker/schemas/list-candidates.json)
defines the machine-readable report. The within_constraints field describes
the combined declared bounds. A candidate may exceed those bounds. The
update_type field classifies epoch or major changes as major, minor changes
as minor and other upgrades as patch. It does not predict breaking changes.

Exit code 0 covers candidate, cooldown, up_to_date and unsupported rows.
Exit code 1 indicates a conflict or technical_error and preserves other results.
Invalid inputs or project setup errors exit with code 2 and a diagnostic on stderr.
