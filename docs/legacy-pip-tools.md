# Keep a pip-tools project on 0.4.7

Use a separate checkout and Codex home for projects that still compile
requirements files. This keeps the legacy marketplace and plugin cache
independent of your normal Codex installation. The checkout is pinned to
the commit that shipped 0.4.7. It will not receive subsequent fixes.

Run once, outside your application repository, using new directories.

```sh
legacy="$HOME/python-update-clanker-0.4.7"
git clone https://github.com/richardbarran/python-update-clanker.git "$legacy"
git -C "$legacy" checkout --detach 6f1e0bee01e9a4d331a8e7289019a9615577fedf
(
    export CODEX_HOME="$HOME/.codex-pip-tools"
    mkdir -p "$CODEX_HOME"
    codex plugin marketplace add "$legacy"
    codex plugin add python-update-clanker@python-maintenance
)
```

Check that the installation reports version 0.4.7. Keep the checkout in
place. The separate home also isolates configuration and sign-in state.
Start Codex from the pip-tools application root with the following command.

```sh
CODEX_HOME="$HOME/.codex-pip-tools" codex
```

Use the [0.4.7 review instructions](https://github.com/richardbarran/python-update-clanker/blob/6f1e0bee01e9a4d331a8e7289019a9615577fedf/plugins/python-update-clanker/skills/review-package-update/SKILL.md).
You can also run the frozen helper directly from the application root.

```sh
uv run --script "$HOME/python-update-clanker-0.4.7/plugins/python-update-clanker/bin/review_package_update.py" --help
```

The help should list `--requirements FILE.in`. After migrating to uv, start
Codex normally and use the current plugin with [exact pins](exact-pins.md).
