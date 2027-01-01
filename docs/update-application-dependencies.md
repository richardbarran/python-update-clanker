# Update a uv application

Invoke `update-application-dependencies` from the application's root. Use uv 0.13.8 or later,
a current lockfile and [exact direct pins](exact-pins.md). The skill supports one application
with static dependencies. It stops for workspaces and dynamic dependencies.

Choose one update per dependency or review successive compatible releases individually.
Choose manual approval or opt in to automatic approval for this run. The skill shows
the report before applying a change. It revisits deferred versions for manual review
after the initial pass. You can decline a later update and keep earlier approvals.

[Dependency limits](review-dependency-update.md#update-policies) and
[uv cutoffs](review-dependency-update.md#release-cooldown) apply throughout.
[Lockstep companion rules](check-companion-changes.md) require separate approval.
A transitive batch always requires manual approval. The skill then syncs the test
environment, runs the project suite and commits only approved edits when tests pass.
You can ask it to skip the commit. It never pushes.

## If uv reports an outdated lockfile

The application lockfile no longer matches the project's requirements or uv
settings. For example, adding `exclude-newer` can change lockfile metadata
even when all dependency versions stay the same.

The skill stops without repairing the lockfile, even with automatic approval
enabled. From the application root, run:

```sh
uv lock
git diff -- uv.lock
```

Review the diff, including any dependency, source or marker changes. When
satisfied, retry the interrupted skill. If the check failed for another
reason, follow that diagnostic instead.

## dependency-update CLI

Use the skills for interactive reviews and approvals. For automation, set
`plugin` to the absolute plugin root and run the launcher from the target
project. In a source checkout the plugin root is `plugins/python-update-clanker`.

```sh
python3 "$plugin/bin/dependency_update.py" --help
python3 "$plugin/bin/dependency_update.py" review django next-compatible --max-update patch
```

The launcher runs `dependency-update` in an isolated uv environment with
the plugin's locked dependencies and an installed Python 3.10 or later.
Changelog retrieval runs separately under Python 3.10 or 3.11 because
`changelogs` imports `imp`. uv may download a compatible interpreter for
that step if none is installed and downloads are enabled.

| Command | Purpose |
| --- | --- |
| `list` | [Discover candidates](list-candidates.md) in Markdown or JSON |
| `review` | Collect resolver and release evidence for the [review skill](review-dependency-update.md) |
| `check-companions` | [Check eligibility](check-companion-changes.md) for a lockstep update |
| `baseline` | Capture the current project fingerprint |
| `direct` | Preview or apply one reviewed direct update |
| `batch` | Preview or apply a transitive dependency update |

The first three commands replace the separate listing, review and companion
scripts. The last three replace the corresponding update script subcommands.
Pass `--help` after any command for its arguments. The review skill accepts
`--json` to request a verdict. The CLI's `review` command always returns JSON
evidence and leaves the impact assessment to the skill.

## Inspect a proposal from the command line

Use an isolated checkout and follow the [review security guidance](review-dependency-update.md#security).
The helper copies project files to a temporary directory. Local path dependencies and
symlinks may still refer outside that copy. The copy does not isolate build code.

Set `plugin` to the absolute plugin root. Run the following before each review.

```sh
python3 "$plugin/bin/dependency_update.py" baseline
```

Save the returned `baseline` string. Obtain a fresh [JSON review](review-dependency-update.md)
for the dependency and target version. Save it outside the checkout. For example, to preview Django 5.2.11
with that review and the saved baseline, run

```sh
python3 "$plugin/bin/dependency_update.py" direct django 5.2.11 \
  --review "$review" --baseline "$baseline"
```

A preview leaves the application files unchanged. Inspect the full diff before approving it.
The helper rejects ambiguous lock entries during direct reviews. Changes to other direct
versions, sources or marker coverage block application. Unexpected companion or metadata
changes require manual review.

For a separate transitive dependency update, capture a fresh baseline and run

```sh
python3 "$plugin/bin/dependency_update.py" batch --baseline "$baseline"
```

The batch excludes all direct declarations, even inactive extras and groups. It updates
the remaining registry names together. It checks direct versions, sources and resolution
markers and writes only the lockfile. An unchanged batch needs no approval.

After deciding to apply a preview, repeat its command with `--approve "$approval"`.
Use the exact `approval` identifier from the preview. It binds the baseline, review and
proposed bytes. The helper resolves again and rejects a different result. It checks for
concurrent edits before replacing files and runs `uv lock --check` afterwards.
If validation fails, the helper restores changed files where it can preserve concurrent edits.
Each replacement is atomic. An interrupted process or machine failure may leave a partial
update. Keep the starting files until validation finishes.

The helper does not authenticate the reviewer or collect approval. Only use fresh, trusted
reviews. The [skill](../plugins/python-update-clanker/skills/update-application-dependencies/SKILL.md)
manages user decisions, testing and commits. Running the helper directly leaves those steps to you.
