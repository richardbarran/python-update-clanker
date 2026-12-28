# Published library dependencies

Run from the root of a single uv library with static project requirements.
Set `plugin` to the absolute plugin root. This workflow accepts dependency
ranges. The [exact-pin policy](exact-pins.md) still applies to applications.

```sh
python3 "$plugin/bin/dependency_update.py" library inspect
```

The JSON inventory keeps repeated declarations, extras and markers. Runtime
requirements, optional features and development groups are separate. Group
includes refer to declarations in their original groups. Dynamic dependencies
and workspaces need manual review. Inspection does not need a lockfile.

## Support matrix

Use one `--environment` per confirmed pair. Omit the Django suffix for
plain Python. The CLI uses installed interpreters and checks their actual
patch versions against `requires-python`. Specify optional features with
repeated `--extra` flags. No settings are written.

```sh
python3 "$plugin/bin/dependency_update.py" library matrix \
  --environment 3.12:5.2 --environment 3.14:6.0
```

This checks declarations and markers. The resolver and test suite still
need to establish whether the combinations work on this host.

## Candidate versions

```sh
python3 "$plugin/bin/dependency_update.py" library candidates \
  --environment 3.12:5.2 --environment 3.14:6.0
```

For each row, uv compiles the project's requirements with `lowest-direct`,
the selected interpreter and an optional Django series requirement. This
uses the project's indexes and release cutoffs. Candidate selection excludes
prereleases and reports yanked-release warnings. The CLI checks direct
versions against their bounds. A successful resolution alone says nothing
about runtime compatibility. Keep credentials out of the environment.
Resolution may execute package build code.

## Common minimums

Run `library minimums` with the same matrix. For each direct requirement,
start with the highest of the per-row lower candidates and resolve again.
Repeat until each active row selects the same version. Explicit Django
series remain separate. The proposed Django minimum is the earliest
selected release among applicable rows. Inspect both initial and final
versions and the resolver diagnostics. A missing common solution may call
for conditional requirements. The search does not exhaust every combination
or prove global minimality.

After diagnosing an incompatibility, repeat with a constraint such as
`--floor 'addon>1.0'`. Use one lower bound per active package. The resolver
retains existing exclusions and upper bounds. Investigate infrastructure
failures independently before changing a published requirement.
