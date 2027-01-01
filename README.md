# Python Update Clanker

Use Codex or Claude Code to modernize Python and Django code, fix deprecations
and review dependency updates.

[Install the plugin and try your first request](docs/getting-started.md).

## Choose a workflow

| Your goal | Where to start |
| --- | --- |
| Bring an application up to date while keeping its supported Python and Django versions | [Application maintenance](docs/workflows/application-maintenance.md) |
| Change the Python or Django versions an application supports | [Application upgrade](docs/workflows/application-upgrade.md) |
| Review a library's dependency ranges across supported environments | [Library maintenance](docs/workflows/library-maintenance.md) |

If a project is both a library and an application, choose by the requirements
you are changing. Use the library workflow for ranges published to users.
Use the application workflow for a separately pinned deployment.

Select [`maintain-project`](docs/skills.md#maintain-project) to plan or run
application maintenance and guide an upgrade. For a read-only migration plan,
use [`change-supported-versions`](docs/skills.md#change-supported-versions).
You choose and adopt the versions manually. See [all skills](docs/skills.md).

## Dependency reference

- [List available updates without an agent](docs/list-candidates.md)
- [Check application requirements](docs/exact-pins.md) and [configure update policies](docs/configuration.md)
- [Use the application CLI](docs/update-application-dependencies.md#dependency-update-cli) or [library CLI](docs/library.md#manual-cli-workflow)
- [Read the review JSON format](docs/review-dependency-update.md) and [check companion changes](docs/check-companion-changes.md)
- [Keep a separate installation for pip-tools](docs/legacy-pip-tools.md)

## Project information

[Glossary](GLOSSARY.md) · [Contributing](docs/contributing.md) · [Roadmap](ROADMAP.md) · [MIT license](LICENSE)
