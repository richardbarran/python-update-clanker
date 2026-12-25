# List direct dependency updates

For uv applications, dependency checks require [exact pins for all direct dependencies](exact-pins.md).

Run the script from the target project root with uv. It prints Markdown by default.
Use the absolute path to the plugin's bin directory.

```sh
uv run --script /path/to/bin/list_candidates.py
uv run --script /path/to/bin/list_candidates.py --mode latest --json
uv run --script /path/to/bin/list_candidates.py --requirements prod.in --requirements dev.in
```

The script queries public PyPI for package names. Use it with public dependencies.
It reads existing locks without resolving, installing or reviewing the proposed
updates. Keep the locks current. Pass the selected package and exact target to
the review skill for compatibility and release notes.

## Scope

- For uv, the script reads project dependencies, extras and dependency groups
  and runs a frozen export of uv.lock. Workspaces and dynamic dependencies
  are unsupported.
- For pip-tools, it looks for root-level .in files and requirements/*.in,
  each paired with a sibling .txt file. Repeat --requirements to choose inputs
  explicitly, or use --uv to select uv in a mixed project.
- Markers are evaluated for the selected interpreter and current platform.
  Requirements included with -r count as declarations. Constraints supplied
  with -c restrict direct dependencies without adding packages to the report.
  When -r includes a compiled .txt with a sibling .in, the .in identifies
  direct packages and the .txt supplies constraints. Without a sibling,
  the script treats the included file as handwritten requirements.
- Only locks where the package is directly required contribute versions and
  constraints. Equal versions share a row. Different direct versions get
  separate rows. Incompatible explicit bounds produce a conflict.

## Selection and output

The default bump mode selects the next stable release. Latest mode selects
the newest stable release outside cooldown, or reports the newest as deferred
if all are too recent. Both skip yanked files and local versions. Set
cooldown-hours under [tool.python-update-clanker] in pyproject.toml or override
it with --cooldown-hours N (a positive integer). The earliest non-yanked upload
determines eligibility.

The [JSON schema](../plugins/python-update-clanker/schemas/list-candidates.json)
defines the machine-readable report. The within_constraints field describes
the combined declared bounds. A candidate may exceed those bounds. The
update_type field classifies epoch or major changes as major, minor changes
as minor and other upgrades as patch. It does not predict breaking changes.

Exit code 0 covers candidate, cooldown, up_to_date and unsupported rows.
Exit code 1 indicates a conflict or technical_error and preserves other results.
Invalid inputs or project setup errors exit with code 2 and a diagnostic on stderr.
