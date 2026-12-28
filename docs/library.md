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
