# Python upgrade workflows

These terms describe mechanical Python and Django upgrades across projects.

## Language

**Target project**
The project whose source code is being upgraded.

**Upgrade rules**
The **target project's** instructions for choosing files, validating changes, and preparing them for review.

**Mechanical rewrite**
A source edit applied by an upgrade tool according to its built-in transformation rules.

**Review group**
A set of related **mechanical rewrites** presented together for review. Examples include annotation rewrites and standard-library updates.

**Stacked review requests**
Pull or merge requests arranged so that a later request targets the branch of the preceding request. Each request presents the changes relative to its own base.

**Warning occurrence**
One emission of a deprecation warning during a test run.

**Warning group**
A set of **warning occurrences** believed to share an underlying deprecation.

**Deprecation report**
A record of **warning groups** and the source locations identified during a test run, used to plan and review fixes.
