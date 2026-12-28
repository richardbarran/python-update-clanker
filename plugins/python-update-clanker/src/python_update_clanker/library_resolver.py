"""Resolve a library's direct requirements using the consuming project's uv settings."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from packaging.requirements import Requirement
from packaging.specifiers import SpecifierSet
from packaging.utils import canonicalize_name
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
    row: Environment,
    extras: list[str],
    bounds: dict[str, SpecifierSet],
    *,
    highest: bool = False,
    groups: list[str] | None = None,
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
        for group in groups or []:
            options.extend(['--group', group])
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


@dataclass
class Plan:
    """A common proposal and the actual per-row resolutions that support it."""

    initial: list[Resolution]
    minimum: list[Resolution]
    floors: dict[str, Version]
    reasons: dict[str, str]

    def report(self) -> dict[str, Any]:
        """Expose the evidence and distinguish resolution from passing tests."""
        return dict(
            status='resolved',
            minimums={name: str(value) for name, value in sorted(self.floors.items())},
            reasons=self.reasons,
            initial=[r.report() for r in self.initial],
            environments=[r.report() for r in self.minimum],
        )


def proposed_floors(rows: list[Environment], extras: list[str], requested: list[str]) -> Plan:
    """Raise shared lower bounds until every active row selects the same direct versions."""
    direct = {d.name for row in rows for d in row.active}
    limits: dict[str, SpecifierSet] = {}
    for text in requested:
        req = Requirement(text)
        name: str = canonicalize_name(req.name)
        specs = list(req.specifier)
        if (
            name not in direct
            or name in limits
            or req.marker
            or req.extras
            or len(specs) != 1
            or specs[0].operator not in ('>=', '>')
        ):
            raise ValueError(f'Expected one lower bound per active direct dependency, got {text!r}.')
        limits[name] = req.specifier
    initial = [resolve(row, extras, limits) for row in rows]
    current = initial
    reasons = {}
    # A matrix axis deliberately has different versions in different rows.
    split_django = any(row.django for row in rows)
    for _ in range(32):
        floors = {}
        changed = False
        for name in sorted(direct):
            selected = [(r.versions[name], r.row.label) for r in current if any(d.name == name for d in r.row.active)]
            axis = name == 'django' and split_django
            version, label = (min if axis else max)(selected)
            floors[name] = version
            if name in limits:
                reasons[name] = f'{label} resolved {version} with requested bound {limits[name]}.'
            else:
                reasons[name] = f'{label} resolved {version} under the declared bounds and matrix constraints.'
            if not axis and any(value != version for value, _ in selected):
                changed = True
        if not changed:
            return Plan(initial, current, floors, reasons)
        shared = {name: SpecifierSet(f'>={version}') for name, version in floors.items()}
        try:
            current = [resolve(row, extras, shared) for row in rows]
        except ValueError as error:
            raise ValueError(
                f'Cannot verify common bounds {floors}. Check conditional requirements and conflicts. {error}'
            ) from error
    raise ValueError('Common bounds did not converge after 32 rounds. Review the dependency combinations manually.')
