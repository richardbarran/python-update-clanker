# Python Update Clanker

Run mechanical Python and Django upgrades with Codex or Claude Code skills in your target Git checkout.

## What this plugin can be used for

The `run-pyupgrade` skill runs [pyupgrade](https://github.com/asottile/pyupgrade) on your project and guides you through reviewing and validating the changes. Pyupgrade automatically rewrites Python source to use newer syntax and standard-library APIs based on the oldest Python version your project supports. Use it when you raise your minimum Python version or want to modernize code for the version you already support. For example, if your project supports Python 3.10 and you run the tool on 3.12, choose 3.10.

| Older code | Possible rewrite |
| --- | --- |
| `"Hello, {}".format(name)` | `f"Hello, {name}"` |
| `typing.List[str]` | `list[str]` |
| `typing.Optional[str]` | `str \| None` |
| `subprocess.run(cmd, universal_newlines=True)` | `subprocess.run(cmd, text=True)` |

The `run-django-upgrade` skill runs [django-upgrade](https://github.com/adamchainz/django-upgrade) on your project and guides you through reviewing and validating the changes. Django-upgrade rewrites Django-specific code to use newer APIs based on the oldest Django version the upgraded code must support. Use it when raising your minimum Django version or cleaning up deprecated API usage for the versions you already support. For example, if your library supports Django 4.2 and 5.0, target 4.2. The tool enables its version-specific rewrite rules up to and including the target.

| Older code | Possible rewrite |
| --- | --- |
| `url(r"^reports/$", views.reports)` | `path("reports/", views.reports)` |
| `request.META["HTTP_ACCEPT_LANGUAGE"]` | `request.headers["accept-language"]` |
| `force_text(value)` | `force_str(value)` |
| `ugettext_lazy("Reports")` | `gettext_lazy("Reports")` |

See the [django-upgrade fixer reference](https://django-upgrade.readthedocs.io/en/stable/fixers.html) for the supported rewrites.

The guide helps you choose a tool, review the resulting diff, and run the project's documented checks. Interpreter and dependency updates, CI matrix changes, and manual compatibility fixes are separate steps.

## Install the plugin

Applying rewrites requires Git, Python 3.9 or later, and `pipx` on PATH in the environment where the agent runs.

### Codex

Register the GitHub marketplace and install the plugin.

```sh
codex plugin marketplace add richardbarran/python-update-clanker
codex plugin add python-update-clanker@python-maintenance
```

Open Codex in the target checkout and type `$` to choose a skill.

### Claude Code

```sh
claude plugin marketplace add richardbarran/python-update-clanker
claude plugin install python-update-clanker@python-maintenance
```

Open Claude Code in the target checkout. Type `/` and select a skill, for example `/python-update-clanker:upgrade-guide`.

### Available skills

- `python-update-clanker:upgrade-guide` helps you choose a tool or coordinate a run of both tools.
- `python-update-clanker:run-pyupgrade` starts a Python source modernization pass.
- `python-update-clanker:run-django-upgrade` starts a Django API rewrite pass on a project that uses Django. The guide recommends pyupgrade for Python projects without Django.

- `python-update-clanker:scan-deprecations` runs the documented serial test suite and writes a Markdown warning report.
- `python-update-clanker:fix-deprecations` works through warning groups from a report and verifies the fixes.

## Project rules

An optional **Upgrade rules** section in the target project's AGENTS.md can record custom path exclusions, documented check commands, tool order, and review preferences. The skill can also follow existing runbooks and contributor docs.

For fixer-by-fixer review, select `python-update-clanker:run-django-upgrade` and ask to review each fixer separately. The skill pauses when a fixer changes files so you can review and validate the diff before continuing.

## Contributing

See the [contributing guide](docs/contributing.md) for local setup and test instructions.

## License

[MIT](LICENSE)
