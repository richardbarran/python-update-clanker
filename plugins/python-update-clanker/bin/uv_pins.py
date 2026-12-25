"""Direct dependency policy for uv application projects."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Iterator

import tomlkit
from packaging.requirements import Requirement

GUIDE = 'https://github.com/richardbarran/python-update-clanker/blob/main/docs/exact-pins.md'


def direct_groups(project: dict[str, Any]) -> Iterator[tuple[str, list[Any]]]:
    """Yield each direct dependency section and its original entries."""
    metadata = project.get('project', {})
    yield 'project.dependencies', metadata.get('dependencies', [])
    for extra, entries in metadata.get('optional-dependencies', {}).items():
        yield f'project.optional-dependencies.{extra}', entries
    for group, entries in project.get('dependency-groups', {}).items():
        yield f'dependency-groups.{group}', entries
    yield 'tool.uv.dev-dependencies', project.get('tool', {}).get('uv', {}).get('dev-dependencies', [])


LEGACY_GUIDE = 'https://github.com/richardbarran/python-update-clanker/blob/main/docs/legacy-pip-tools.md'


def pinned_project() -> dict[str, Any]:
    """Read the application metadata and reject non-exact direct requirements."""
    path = Path('pyproject.toml')
    if not path.is_file():
        raise ValueError(
            f'Run from a uv project root with pyproject.toml and uv.lock. For pip-tools see {LEGACY_GUIDE}'
        )
    project = tomlkit.parse(path.read_text(encoding='utf-8')).unwrap()
    settings = project.get('tool', {}).get('python-update-clanker', {})
    if not isinstance(settings, dict):
        raise ValueError('[tool.python-update-clanker] must be a table.')
    if 'cooldown-hours' in settings:
        raise ValueError(
            'Replace [tool.python-update-clanker].cooldown-hours with [tool.uv].exclude-newer '
            '(for example, "3 days") and run uv lock. See '
            'https://github.com/richardbarran/python-update-clanker/blob/main/docs/review-package-update.md#release-cooldown'
        )
    problems = []
    for section, entries in direct_groups(project):
        for entry in entries:
            if not isinstance(entry, str):
                continue  # Group includes are tables. Each group is checked separately.
            requirement = Requirement(entry)
            specs = list(requirement.specifier)
            if len(specs) != 1 or specs[0].operator != '==' or specs[0].version.endswith('.*'):
                problems.append(f'{section} ({requirement.name}{requirement.specifier})')
    if problems:
        raise ValueError(
            'pyproject.toml requires exact pins (name==version) for all direct dependencies. '
            f'Check {", ".join(problems)}. See {GUIDE}'
        )
    if not Path('uv.lock').is_file():
        raise ValueError(
            f'uv.lock is missing. Create a current lockfile before reviewing. For pip-tools see {LEGACY_GUIDE}'
        )
    return project
