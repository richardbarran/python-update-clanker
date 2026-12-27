# Pre-approved companion upgrades

For uv applications, dependency checks require [exact pins for all direct dependencies](exact-pins.md).

**Only uv projects with a uv.lock file are supported.**

A package such as `psycopg[binary]` can require a matching release of
`psycopg-binary`. Add a rule to the consuming project's trusted
`pyproject.toml` when you want to allow that pair to move together.

```toml
[tool.python-update-clanker.preapproved-companions]
psycopg = ["psycopg-binary"]
```

The key identifies the requested distribution. The array lists permitted
companions. The relationship is directional. Use distribution names without
extras or version specifiers. Case and runs of dots, underscores or hyphens
are normalised. Empty lists, wildcards, duplicate names after normalisation
and self-references invalidate the configuration. Unchanged companions
do not have to participate.

Pre-approval cannot override [package limits](review-package-update.md#update-policies).
The checker revalidates the requested package and each reviewed companion
against the current limits before accepting a lockstep change.

## Interactive workflow

The checker evaluates eligibility only. It never prompts, installs packages,
runs a resolver or edits files. The calling workflow must handle consent and
apply the update.

1. Obtain explicit auto-accept consent for this pass. Keep a separate copy of
   the working uv.lock and retain the trusted project configuration from the
   start of the review. Repeat the snapshot for each new proposal.
2. Run [review-package-update](review-package-update.md) with `--json`.
   Confirm the requested package and intended target, and display the complete
   report, including both old and new versions for every change. Only a
   `companion_changes_required` verdict can use this rule. Keep the existing
   handling for independent updates and all other verdicts.
3. In a disposable copy, change only the requested direct pin to the
   reviewed version and regenerate uv.lock.
   From the original project root run the following command, substituting
   the paths to the plugin and the files saved for this proposal.

```sh
uv run --isolated --no-config --locked --no-build --project /path/to /path/to/bin/check_companion_changes.py psycopg \
    --baseline /tmp/review/baseline.lock \
    --proposed /tmp/review/scratch/uv.lock \
    --review /tmp/review/assessment.json --json
```

4. Require exit code 0 and a valid [eligibility response](../plugins/python-update-clanker/schemas/check-companion-changes.json)
   with `eligible: true`. Confirm that the inputs are still the ones reviewed,
   the working lock and project configuration remain unchanged, and the pass
   still has consent. Obtain separate approval for the direct pin change.
   Verify that this is the only declaration change. Apply the approved pin
   and verified scratch lock together and run `uv lock --check`.
5. Without consent or with any discrepancy, leave the working lock untouched.
   Defer for human review or follow the original verdict, including cooldowns
   and technical errors. Never retry by silently overriding a failed check.

## Verification limits

The checker validates the [review 1.1 response](../plugins/python-update-clanker/schemas/review-package-update.json)
and compares the working lock byte for byte with the saved baseline. It
compares parsed baseline and scratch locks against the exact set of reviewed
package names and destination versions. Every participating package must
move from the same existing version to the same higher version. The root
package metadata must reflect the requested pin change wherever it records
that exact pin in `requires-dist` or `requires-dev`. All other
package entries and top-level lock settings must remain unchanged.

Version 1 of the checker conservatively declines ambiguous pins, additions,
removals, non-registry upgrades, changed registries or artifact origins,
changed markers and other changes to dependency metadata. Release-specific
filenames, hashes and sizes can change. The review does not authenticate
artifacts or verify companion release notes independently. Use a fresh,
trusted review and the lock generated for that review. The checker cannot
infer impact from prose or verify which project produced a review.

For example, the [Psycopg 3.3.7 SSL change](https://www.psycopg.org/psycopg3/docs/news.html#psycopg-3-3-8)
could break connections. Unresolved TLS impact requires `needs_review` even
if the package pair moves together. A rule cannot override that verdict.

Exit code 1 means ineligible or unverifiable. The JSON includes a reason and
an empty changes list. Invalid CLI usage exits with code 2. Treat missing or
malformed output and all other failures as ineligible.
