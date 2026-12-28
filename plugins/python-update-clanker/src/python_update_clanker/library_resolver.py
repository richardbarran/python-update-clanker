"""Resolve a library's direct requirements using the consuming project's uv settings."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from packaging.specifiers import SpecifierSet
from packaging.version import Version

from python_update_clanker.library_project import Environment
from python_update_clanker.uv_commands import run_uv
from python_update_clanker.uv_export import active_packages


@dataclass
class Resolution:
    """One resolution and its in-memory pylock for a later isolated install."""

    row: Environment
    versions: dict[str, Version]
    exported: str

    def report(self) -> dict[str, Any]:
        """Report direct versions separately from the transient lock contents."""
        return {**self.row.report(), 'versions': {k: str(v) for k, v in self.versions.items()}}


def resolve(
    row: Environment, extras: list[str], bounds: dict[str, SpecifierSet], *, highest: bool = False
) -> Resolution:
    """Compile fresh per-interpreter pins, respecting the declared requirements and uv policy."""
    names = {d.name for d in row.active}
    if row.django:
        names.add('django')
    for d in row.active:
        if d.requirement.url:
            raise ValueError(f'{row.label}: direct URL for {d.name} needs manual review.')
    with TemporaryDirectory(prefix='library-constraints-') as directory:
        inputs = ['pyproject.toml']
        options = [item for extra in extras for item in ('--extra', extra)]
        if row.django:
            selection = Path(directory) / 'django.in'
            selection.write_text(f'django=={row.django}.*\n', encoding='utf-8')
            inputs.append(str(selection))
        if bounds:
            constraints = Path(directory) / 'bounds.txt'
            constraints.write_text(
                ''.join(f'{name}{limit}\n' for name, limit in bounds.items() if name in names), encoding='utf-8'
            )
            options.extend(['--constraints', str(constraints)])
        result = run_uv(
            'pip',
            'compile',
            *inputs,
            *options,
            '--format',
            'pylock.toml',
            '--no-header',
            '--python',
            row.python,
            '--no-python-downloads',
            '--prerelease',
            'disallow',
            '--resolution',
            'highest' if highest else 'lowest-direct',
        )
    if result.returncode or 'yanked' in result.stderr.lower():
        raise ValueError(f'{row.label}: {result.stderr.strip()}')
    packages = active_packages(result.stdout, row.markers)
    versions = {}
    for name in sorted(names):
        matches = packages.get(name, [])
        if len(matches) != 1 or not (matches[0].wheels or matches[0].sdist):
            raise ValueError(f'{row.label}: no unique registry distribution for {name}.')
        version = matches[0].version
        if version is None or version.is_prerelease or version.local:
            raise ValueError(f'{row.label}: expected a stable public version for {name}, got {version}.')
        limits = [d.requirement.specifier for d in row.active if d.name == name]
        if name == 'django' and row.django:
            limits.append(SpecifierSet(f'=={row.django}.*'))
        if name in bounds:
            limits.append(bounds[name])
        if not all(version in limit for limit in limits):
            raise ValueError(f'{row.label}: {name}=={version} violates required bounds {limits}.')
        versions[name] = version
    return Resolution(row, versions, result.stdout)
