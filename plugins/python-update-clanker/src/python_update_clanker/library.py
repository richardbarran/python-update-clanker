"""Inspect a uv library without applying the application's exact-pin policy."""

from __future__ import annotations

import argparse
import json
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import tomlkit
from packaging.requirements import Requirement
from packaging.specifiers import SpecifierSet
from packaging.utils import canonicalize_name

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


def configure(parser: argparse.ArgumentParser) -> None:
    """Register the library workflow's commands."""
    commands = parser.add_subparsers(dest='operation', required=True)
    commands.add_parser('inspect', help='Read runtime, optional and development requirements.')


def execute(args: argparse.Namespace) -> int:
    """Return machine-readable library evidence and diagnostics."""
    try:
        project = inspect_library()
        result = project.report()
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
