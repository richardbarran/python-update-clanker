# Python Update Clanker glossary

Use these terms in the plugin, its documentation and its reports. The
[roadmap](ROADMAP.md) lists planned interface changes. For current commands,
see the [README](README.md).

## Projects

| Term | Meaning |
| --- | --- |
| Project | The Python software project you are working on. Use **target project** when distinguishing it from the plugin or another project. |
| Application | A project intended to run or be deployed, with dependencies managed for its own execution. |
| Library | A project intended for use as a dependency by other projects. |
| Codebase | The project's source code. |
| Repository | The version-controlled files and their history. |
| Checkout | A local working copy of a repository. |

A project can serve both roles. Choose the workflow according to how the
project is distributed and which versions it must support. Exact pins alone
do not establish that a project is an application.

## Packages and dependencies

| Term | Meaning |
| --- | --- |
| Package | An independently distributed unit of software. Use **distribution** when identifying Python distribution names or artifacts. |
| Dependency | A package the project requires directly or indirectly. |
| Direct dependency | A dependency the project explicitly declares. |
| Transitive dependency | A dependency required through another dependency. |
| Dependency declaration | An entry specifying a dependency requirement. |
| Dependency constraint | A restriction on the versions the resolver can select. |
| Exact pin | A requirement specifying one exact version. |

For example, the plugin queries PyPI for package metadata when reviewing
an update to a direct dependency.

## Maintenance and upgrades

| Term | Meaning |
| --- | --- |
| Maintenance | Bringing a project up to date within its existing compatibility requirements. |
| Modernization | Adopting newer syntax, language features or APIs within the supported versions. |
| Application upgrade | Adapting an application to new Python or Django compatibility requirements. |
| Migration | The transition from one set of compatibility requirements to another, possibly in stages. |
| Dependency update | Moving a dependency to a newer version, including a patch, minor or major update. |
| Downgrade | Moving a dependency to an older version. |
| Dependency change | An addition, removal, update or downgrade of a dependency. |
| Batch update | Updating several dependencies together. |

Updating the Django pin is a dependency update. Adapting the application
to a new Django release series can also require source and environment changes.

## Versions and releases

| Term | Meaning |
| --- | --- |
| Version | An identifier such as `5.2.3`. |
| Release | A published version of a package. |
| Release series | Releases sharing a major and minor version, such as Django 5.2.x. |
| Locked version | The version recorded in the lockfile or compiled requirements for the interpreter and platform under review. |
| Installed version | The version installed in a particular environment. |
| Target version | The version selected for a proposed change. |
| Supported versions | The versions the project intends to support. |
| Minimum supported version | The oldest version the project intends to support. Use this for mechanical rewrites. |
| Support matrix | The combinations of versions the project intends to support and test. |

### Release selection

| Term | Meaning |
| --- | --- |
| Next release | The earliest stable release above the locked version in version order with at least one file available for ordinary installation. |
| Latest release | The highest available stable release in version order. |
| Eligible release | A release allowed by the applicable update and release policies, including any cooldown. |
| Compatible release | A release the resolver can select within the project's Python range and applicable dependency constraints. |
| Next compatible release | The earliest newer eligible release that resolves. |
| Latest compatible release | The highest newer eligible release that resolves. |

Dependency compatibility can require companion changes. A release can
resolve during its cooldown and still be ineligible. Successful resolution
alone cannot establish that the application works with the release.

## Dependency review

| Term | Meaning |
| --- | --- |
| Discovery | Identifying available dependency updates. |
| Candidate | A potential dependency update identified during discovery. |
| Review | Evaluating a candidate or requested release and its implications for the project. |
| Assessment | Evaluation of one aspect of an update, such as dependency compatibility or impact on project code. |
| Release notes assessment | Checking release notes against project code and configuration for breaking changes and uncertain effects. Also called a changelog assessment. |
| Proposal | The specific dependency changes under consideration. |
| Verdict | The structured outcome of a review. |
| Report | The human-readable presentation of the results. |
| Preview | The concrete changes a proposal would make to project files. |

Discovery can identify a candidate before resolution. A review can uncover
a conflict and end without a proposal. A favorable verdict alone grants no approval.

### Related dependencies

| Term | Meaning |
| --- | --- |
| Requested dependency | The dependency selected for an update. |
| Companion dependency | Another dependency affected by the requested update. |
| Companion change | A change to a companion dependency resulting from the requested update. |
| Lockstep update | An update in which related dependencies must move together according to a required version relationship. |

For example, updating `psycopg[binary]` can require a matching release of
`psycopg-binary`. Other companion changes can include additions, removals
and downgrades.

## Decisions and outcomes

| Term | Meaning |
| --- | --- |
| Confirm | Verify a fact or choice, such as the intended support matrix. |
| Approve | Authorize the plugin to apply a specific proposal. |
| Decline | Decide against applying a proposal during this workflow. |
| Defer | Set aside a proposal for later consideration. |
| Manual approval | The developer approves an individual proposal. |
| Automatic approval | The developer permits the plugin to approve qualifying proposals during a specific run. |
| Pre-approval | A standing rule permitting a defined class of changes. A rule alone does not enable automatic approval. |
| Blocked | An identified problem prevents the operation from proceeding. |
| Skipped | The workflow deliberately omitted the operation. |
| Failed | An attempted operation was unsuccessful. |
| Applied | The plugin made the proposed changes. |
| Validated | The changes passed the required checks. |

## Workflows and execution

| Term | Meaning |
| --- | --- |
| Workflow | An ordered sequence of operations to accomplish a user objective. |
| Phase | A logical division of a workflow. |
| Step | An individual operation within a phase. |
| Skill | A reusable capability provided by the plugin, such as `run-pyupgrade`. |
| External tool | A separate program such as `pyupgrade`. |
| CLI | A command-line interface such as `dependency-update`. |
| Helper | Code that implements a specific operation for the plugin. |
| Run | One execution of a skill or tool. |
| Pass | One traversal of a collection of items. |
| Batch | A group of changes processed together. |
| Baseline | A recorded starting state used for comparison. |

One run can make several passes over direct dependencies and then update
transitive dependencies in a batch.

## Source changes and deprecations

| Term | Meaning |
| --- | --- |
| Upgrade rules | Project instructions for choosing files, validating changes and preparing them for review. |
| Mechanical rewrite | A source edit a tool applies according to its built-in transformation rules. |
| Review group | Related mechanical rewrites presented together for review. |
| Stacked review requests | Pull or merge requests in which each later request targets the preceding request's branch. Each shows changes relative to its own base. |
| Warning occurrence | One emission of a deprecation warning during a test run. |
| Warning group | Warning occurrences believed to share an underlying deprecation. |
| Deprecation report | A record of warning groups and source locations observed during a test run, used to plan and review fixes. |
