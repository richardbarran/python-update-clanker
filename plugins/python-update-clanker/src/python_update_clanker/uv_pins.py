"""Direct dependency policy for uv application projects."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Iterator

import tomlkit
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name, is_normalized_name
from packaging.version import Version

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


def update_type(current: Version, target: Version) -> str:
    """Classify a version increase by its most significant changed component."""
    if current.epoch != target.epoch or current.major != target.major:
        return 'major'
    if current.minor != target.minor:
        return 'minor'
    return 'patch'


def within_limit(current: Version, target: Version, limit: str | None) -> bool:
    """Check a proposed increase against the allowed release series."""
    if limit is None:
        return True
    change = update_type(current, target)
    return change == 'patch' or (limit == 'minor' and change == 'minor')


def update_limits(settings: dict[str, Any]) -> dict[str, str]:
    """Validate all package ceilings before any candidates are considered."""
    rules = settings.get('allowed-updates', {})
    if not isinstance(rules, dict):
        raise ValueError('[tool.python-update-clanker.allowed-updates] must be a table.')
    limits = {}
    for name, value in rules.items():
        if not is_normalized_name(name):
            raise ValueError(
                f'Invalid allowed-updates key {name!r}. Use a canonical distribution name such as {canonicalize_name(name)!r}.'
            )
        if value not in ('patch', 'minor'):
            raise ValueError(f'Invalid allowed-updates value for {name}. Expected "patch" or "minor".')
        limits[name] = value
    return limits


def pinned_project() -> tuple[dict[str, Any], dict[str, str]]:
    """Read application metadata and update limits, rejecting non-exact direct requirements."""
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
            'https://github.com/richardbarran/python-update-clanker/blob/main/docs/review-dependency-update.md#release-cooldown'
        )
    limits = update_limits(settings)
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
    return project, limits
