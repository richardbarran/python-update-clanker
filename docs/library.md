# Published library dependencies

Use the `update-library-dependencies` skill for an interactive review with uv 0.13.8 or later.
It reads the tox or GitHub Actions matrix and asks you to update or confirm it.
Without a matrix, provide the supported combinations directly. The skill
reviews each proposed change and asks before applying the diff. It commits
approved edits together after all minimum and latest checks pass.

## Manual CLI workflow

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

## Review and approve

Run `library propose` with the confirmed selection and any diagnosed floors.
It previews changes to active runtime and selected optional declarations.
It preserves upper bounds, exclusions, compatible-release limits, names,
extras and markers. When a lock exists, uv refreshes it in a temporary
project copy and the preview includes its diff. A lockless project stays
lockless. Review all changes, including any transitive movement.

For public packages only, add `--notes` to collect upstream evidence. Review
intervening releases and project usage. Investigate missing evidence and
report any source changes separately. After explicit approval, repeat the
same selection with `--approve ID` from the preview. The CLI recomputes
the proposal and rejects stale approvals. The identifier binds the proposed
files and resolution. It does not establish approval or compatibility.

## Runtime verification

```sh
python3 "$plugin/bin/dependency_update.py" library verify \
  --environment 3.12:5.2 --environment 3.14:6.0 --group test -- -m pytest -q
```

Supply the project's Python test arguments after `--` (for example
`-- manage.py test`). Repeat `--group` for test requirements. Add
`--install-project` for libraries that must be installed before testing.
The optional install may run a build backend. Keep the checkout disposable
and free of credentials. Test code runs in the current directory and can
modify files there. Virtual environments do not sandbox code.

Each row gets separate minimum and latest environments. The helper checks
the installed versions before and after the suite. A group that cannot
coexist with those exact versions blocks verification. JSON records each
environment's status, installed direct versions and up to 8 KiB of test
output. A failed test or incomplete check returns exit 1. Inspect failures
before adjusting a floor. Passing both boundaries does not prove that every
intermediate version works.
