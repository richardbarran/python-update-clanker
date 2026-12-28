"""Inspect a uv library without applying the application's exact-pin policy."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import tomlkit
from packaging.requirements import Requirement
from packaging.specifiers import SpecifierSet
from packaging.utils import canonicalize_name

from python_update_clanker.uv_commands import uv_output
from python_update_clanker.uv_export import probe_environment
from python_update_clanker.uv_pins import direct_groups


@dataclass(frozen=True)
class Declaration:
    """One published or development requirement, with its source location."""

    section: str
    index: int
    text: str
    requirement: Requirement

    @property
    def name(self) -> str:
        """Return the normalised distribution name."""
        return canonicalize_name(self.requirement.name)

    def report(self) -> dict[str, Any]:
        """Describe the declaration, including bounds and markers."""
        req = self.requirement
        return dict(
            section=self.section,
            index=self.index,
            name=self.name,
            specifier=str(req.specifier),
            marker=str(req.marker) if req.marker else None,
            extras=sorted(req.extras),
            direct_url=bool(req.url),
        )


@dataclass
class Library:
    """Static dependencies of one library project."""

    name: str
    python: SpecifierSet
    entries: list[Declaration]
    extras: set[str]
    groups: set[str]

    def report(self) -> dict[str, Any]:
        """Separate published dependencies from development requirements."""
        return dict(
            name=self.name,
            requires_python=str(self.python),
            runtime=[d.report() for d in self.entries if d.section == 'project.dependencies'],
            optional=[d.report() for d in self.entries if d.section.startswith('project.optional-dependencies.')],
            development=[d.report() for d in self.entries if not d.section.startswith('project.')],
            extras=sorted(self.extras),
            groups=sorted(self.groups),
        )


def inspect_library() -> Library:
    """Read static PEP 621 declarations, preserving repeated and conditional entries."""
    data = tomlkit.parse(Path('pyproject.toml').read_text(encoding='utf-8')).unwrap()
    project = data.get('project', {})
    if not isinstance(project, dict) or not project.get('name'):
        raise ValueError('Expected a named [project] in pyproject.toml.')
    if 'workspace' in data.get('tool', {}).get('uv', {}):
        raise ValueError('Library inspection supports one uv project at a time, outside workspaces.')
    if {'dependencies', 'optional-dependencies', 'requires-python'}.intersection(project.get('dynamic', [])):
        raise ValueError('Dynamic dependencies or Python requirements need manual review.')
    entries = []
    for section, lines in direct_groups(data):
        if not isinstance(lines, list):
            raise ValueError(f'Expected an array in {section}.')
        for index, line in enumerate(lines):
            if section.startswith('dependency-groups.') and isinstance(line, dict) and 'include-group' in line:
                continue
            if not isinstance(line, str):
                raise ValueError(f'Invalid requirement in {section} at index {index}.')
            entries.append(Declaration(section, index, line, Requirement(line)))
    return Library(
        canonicalize_name(project['name'], validate=True),
        SpecifierSet(project.get('requires-python', '')),
        entries,
        set(project.get('optional-dependencies', {})),
        set(data.get('dependency-groups', {})),
    )


@dataclass
class Environment:
    """One explicit, locally runnable matrix row."""

    label: str
    python: str
    django: str
    markers: dict[str, str]
    active: list[Declaration]

    def report(self) -> dict[str, Any]:
        """Describe the actual interpreter and applicable requirements."""
        return dict(
            environment=self.label,
            python=self.markers['python_full_version'],
            django=self.django or None,
            requirements=[d.text for d in self.active],
        )


def matrix(project: Library, labels: list[str], extras: list[str]) -> list[Environment]:
    """Resolve each requested pair independently without expanding a Cartesian product."""
    if unknown := set(extras) - project.extras:
        raise ValueError(f'Unknown extras: {sorted(unknown)}')
    if len(set(labels)) != len(labels):
        raise ValueError('Duplicate matrix entries.')
    sections = {'project.dependencies', *(f'project.optional-dependencies.{e}' for e in extras)}
    selected = [d for d in project.entries if d.section in sections]
    result = []
    for label in labels:
        if not re.fullmatch(r'3\.(?:0|[1-9][0-9]*)(?::[1-9][0-9]*\.(?:0|[1-9][0-9]*))?', label):
            raise ValueError(f'Expected PYTHON[:DJANGO] using major.minor versions, got {label!r}.')
        minor, _, django = label.partition(':')
        try:
            python = uv_output('python', 'find', '--no-python-downloads', minor)
            markers = probe_environment(python)
        except (ValueError, OSError, subprocess.SubprocessError) as error:
            raise ValueError(f'{label}: unable to select an installed Python: {error}') from error
        if markers['python_version'] != minor or not project.python.contains(markers['python_full_version']):
            raise ValueError(
                f'{label}: Python {markers["python_full_version"]} conflicts with requires-python {project.python}.'
            )
        active = [d for d in selected if not d.requirement.marker or d.requirement.marker.evaluate(markers)]
        if django:
            bounds = SpecifierSet(f'=={django}.*')
            for d in active:
                if d.name == 'django':
                    bounds &= d.requirement.specifier
            if bounds.is_unsatisfiable():
                raise ValueError(f'{label}: Django conflicts with declared bounds {bounds}.')
        result.append(Environment(label, python, django, markers, active))
    return result


def selection(parser: argparse.ArgumentParser) -> None:
    """Add the common transient matrix options."""
    parser.add_argument('--environment', action='append', required=True, metavar='PYTHON[:DJANGO]')
    parser.add_argument('--extra', action='append', default=[], help='Include a published extra (repeatable).')


def configure(parser: argparse.ArgumentParser) -> None:
    """Register the library workflow's commands."""
    commands = parser.add_subparsers(dest='operation', required=True)
    selection(commands.add_parser('matrix', help='Validate explicit Python and Django pairs.'))
    commands.add_parser('inspect', help='Read runtime, optional and development requirements.')


def execute(args: argparse.Namespace) -> int:
    """Return machine-readable library evidence and diagnostics."""
    try:
        project = inspect_library()
        if args.operation == 'inspect':
            result = project.report()
        else:
            rows = matrix(project, args.environment, args.extra)
            result = {'environments': [row.report() for row in rows]}
    except (
        ValueError,
        TypeError,
        AttributeError,
        OSError,
        subprocess.SubprocessError,
        tomlkit.exceptions.TOMLKitError,
    ) as error:
        print(json.dumps({'status': 'error', 'reason': str(error)}))
        return 1
    print(json.dumps(result, indent=2))
    return 0
