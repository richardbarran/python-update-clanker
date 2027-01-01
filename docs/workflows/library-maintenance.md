# Maintain a library

Use `update-library-dependencies` to review the minimum dependency versions
your library promises to support. Keep the ranges your users rely on.
A library can use a lockfile for development without publishing exact pins.

Start in a trusted, isolated checkout of a single uv library with static
requirements. Use uv 0.13.8 or later. A lockfile is optional.

## 1. Confirm the support matrix

[Select the skill](../getting-started.md#install-the-plugin) and request a
review. For example:

> Review the runtime requirements and the database extra. Show me the
> supported environments and proposed lower bounds before editing files.

Check the rows detected from tox or GitHub Actions. Supply missing combinations
and confirm which extras should work together. Two Python versions and two
Django series do not necessarily imply four supported combinations.
Install missing interpreters before continuing. Update the support policy
yourself if it needs to change.

## 2. Review proposed lower bounds

Check whether the proposed minimum versions resolve across the confirmed
matrix. Review release notes and the effect on users of older dependencies.
Inspect runtime requirements, extras and development groups separately.
If a combination fails, investigate it before approving changes.

Stop after the report for a review-only run. Otherwise, inspect the preview
and approve only the changes you want applied.

## 3. Verify both ends of the ranges

Run the project's tests with minimum and latest dependency versions for
each confirmed environment. Review failures and approve any further changes
separately. The skill commits approved edits together after all checks pass.

For individual commands and the evidence each produces, see the
[library CLI reference](../library.md). For a separately deployed application
with exact pins, follow [application maintenance](application-maintenance.md).
