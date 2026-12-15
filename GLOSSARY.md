# Python upgrade workflows

These terms describe Python and Django upgrades and dependency reviews across projects.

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

**Locked version**
The version recorded for a package in the uv lockfile or a compiled requirements file, for the Python interpreter and platform under review.

**Next release** (`bump`)
The earliest stable release by version order above the **locked version** that has at least one distribution file available for ordinary installation.

**Dependency compatibility**
The ability to resolve a target release within the project's Python range and applicable dependency constraints. Resolution may require companion package changes.

**Changelog assessment**
A review of the **next release's** notes against the **target project's** code and configuration to identify breaking changes and uncertain impacts.
