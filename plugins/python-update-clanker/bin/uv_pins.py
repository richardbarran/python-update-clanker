"""Direct dependency policy for uv application projects."""

from pathlib import Path

import tomlkit
from packaging.requirements import Requirement

GUIDE = 'https://github.com/richardbarran/python-update-clanker/blob/main/docs/exact-pins.md'


def direct_groups(project):
    metadata = project.get('project', {})
    yield 'project.dependencies', metadata.get('dependencies', [])
    for extra, entries in metadata.get('optional-dependencies', {}).items():
        yield f'project.optional-dependencies.{extra}', entries
    for group, entries in project.get('dependency-groups', {}).items():
        yield f'dependency-groups.{group}', entries
    yield 'tool.uv.dev-dependencies', project.get('tool', {}).get('uv', {}).get('dev-dependencies', [])


def pinned_project():
    project = tomlkit.parse(Path('pyproject.toml').read_text(encoding='utf-8')).unwrap()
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
    return project
