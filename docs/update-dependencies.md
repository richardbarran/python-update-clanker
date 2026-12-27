# Update a uv application

Invoke `update-dependencies` from the consuming application's root. Use uv 0.13.8 or later,
a current lockfile and [exact direct pins](exact-pins.md). The skill supports one application
with static dependencies. It stops for workspaces and dynamic dependencies.

Choose one upgrade per package or review successive compatible releases individually.
Choose manual approval or opt in to automatic acceptance for this pass. The skill shows
the assessment before applying a change. It revisits deferred versions for manual review
after the initial pass. You can decline a later upgrade and keep earlier approvals.

[Package limits](review-package-update.md#update-policies) and
[uv cutoffs](review-package-update.md#release-cooldown) apply throughout.
[Lockstep companion rules](check-companion-changes.md) require separate consent.
A transitive batch always requires manual approval. The skill then syncs the test
environment, runs the project suite and commits only approved edits when tests pass.
You can ask it to skip the commit. It never pushes.

## Inspect a proposal from the command line

Use an isolated checkout and follow the [review security guidance](review-package-update.md#security).
The helper copies project files to a temporary directory. Local path dependencies and
symlinks may still refer outside that copy. The copy does not isolate build code.

Set `plugin` to the absolute plugin root. Run the following before each review.

```sh
uv run --isolated --no-config --locked --no-build --project "$plugin" "$plugin/bin/update_dependencies.py" baseline
```

Save the returned `baseline` string. Obtain a fresh [JSON review](review-package-update.md)
for the package and target. Save it outside the checkout. For example, to preview Django 5.2.11
with that review and the saved baseline, run

```sh
uv run --isolated --no-config --locked --no-build --project "$plugin" "$plugin/bin/update_dependencies.py" direct django 5.2.11 \
  --review "$review" --baseline "$baseline"
```

A preview leaves the application files unchanged. Inspect the full diff before approving it.
The helper rejects ambiguous lock entries during direct reviews. Changes to other direct
versions, sources or marker coverage block application. Unexpected companion or metadata
changes require manual review.

For a separate transitive refresh, capture a fresh baseline and run

```sh
uv run --isolated --no-config --locked --no-build --project "$plugin" "$plugin/bin/update_dependencies.py" batch --baseline "$baseline"
```

The batch excludes all direct declarations, even inactive extras and groups. It upgrades
the remaining registry names together. It checks direct versions, sources and resolution
markers and writes only the lockfile. An unchanged batch needs no approval.

After deciding to apply a preview, repeat its command with `--approve "$approval"`.
Use the exact `approval` identifier from the preview. It binds the baseline, review and
proposed bytes. The helper resolves again and rejects a different result. It checks for
concurrent edits before replacing files and runs `uv lock --check` afterwards.
On failure it restores this turn's writes where doing so would preserve concurrent edits.
Each replacement is atomic. An interrupted process or machine failure may leave a partial
update. Keep the starting files until validation finishes.

The helper does not authenticate the reviewer or collect consent. Only use fresh, trusted
reviews. The [skill](../plugins/python-update-clanker/skills/update-dependencies/SKILL.md)
manages user decisions, testing and commits. Running the helper directly leaves those steps to you.
