# Application dependency settings

Use these settings in the application's `pyproject.toml`. They affect
[discovery](list-candidates.md) and [dependency reviews](review-dependency-update.md).
Keep [exact direct pins](exact-pins.md) in place.

## Limit updates by dependency

In the application’s `pyproject.toml`, set the largest update to
consider for each dependency. Unlisted dependencies have no update ceiling.

```toml
[tool.python-update-clanker.allowed-updates]
django = "patch"
pillow = "minor"
```

This keeps Django on its current major and minor, and Pillow on its current
major. See [update policies](review-dependency-update.md#update-policies).

## Optional release cooldown

To defer reviews of recent PyPI releases, add this setting to the target
project's `pyproject.toml`. It applies to the requested dependency and companion changes.

```toml
[tool.uv]
exclude-newer = "3 days"
```

Run `uv lock` after changing the setting. If migrating, remove the old
`cooldown-hours` key and stop passing plugin cooldown flags.
See [cooldown behavior and uv settings](review-dependency-update.md#release-cooldown).

## Pre-approve companion changes

Configure [directional companion rules](check-companion-changes.md) for
dependencies that must move together. A rule lets the plugin check eligibility.
You still decide whether to enable automatic approval for the run and whether
it covers verified lockstep updates and their direct declaration changes.
