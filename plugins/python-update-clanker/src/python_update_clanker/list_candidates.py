"""List direct dependency upgrades without resolving or installing dependencies."""

from __future__ import annotations

import argparse
import json
import subprocess
from collections import defaultdict
from datetime import datetime, timezone
from http.client import HTTPException
from typing import Any, Iterator, TypedDict

import tomlkit
from packaging.requirements import Requirement
from packaging.specifiers import SpecifierSet
from packaging.utils import canonicalize_name
from packaging.version import Version

from python_update_clanker import review_package_update as reviewer
from python_update_clanker.review_package_update import (
    parsed_line,
    probe_environment,
    stable_upgrades,
    without_comment,
)
from python_update_clanker.uv_commands import uv_output
from python_update_clanker.uv_cutoffs import Cutoffs
from python_update_clanker.uv_pins import direct_groups, pinned_project, update_type, within_limit


class Candidate(TypedDict, total=False):
    package: str
    current_version: str | None
    target: str | None
    target_uploaded_at: str | None
    exclude_newer: str | None
    update_type: str | None
    within_constraints: bool | None
    reason: str | None
    sources: list[str]
    status: str


def uv_files(project: dict[str, Any]) -> tuple[list[tuple[str, bool]], list[str]]:
    """Read direct declarations and export the current uv lock."""
    metadata = project.get('project', {})
    settings = project.get('tool', {}).get('uv', {})
    if 'workspace' in settings or 'dependencies' in metadata.get('dynamic', []):
        raise ValueError('Workspace or dynamic dependency discovery is unsupported.')
    declarations = [(line, False) for _, group in direct_groups(project) for line in group if isinstance(line, str)]
    declarations.extend((line, True) for line in settings.get('constraint-dependencies', []))
    exported = uv_output(
        'export',
        '--locked',
        '--no-build',
        '--offline',
        '--all-groups',
        '--all-extras',
        '--no-hashes',
        '--no-header',
        '--no-annotate',
        '--no-emit-project',
        '--format',
        'requirements-txt',
    )
    return declarations, exported.splitlines()


def discover(project: dict[str, Any]) -> Iterator[tuple[str, list[Requirement], Version | None]]:
    """Match active direct declarations to the selected interpreter's uv pins."""
    inputs, lines = uv_files(project)
    environment = probe_environment(uv_output('python', 'find', '--no-python-downloads'))
    direct: set[str] = set()
    active: dict[str, list[Requirement]] = defaultdict(list)
    for line, constraint in inputs:
        requirement = Requirement(line)
        if requirement.marker and not requirement.marker.evaluate(environment):
            continue
        name = canonicalize_name(requirement.name)
        active[name].append(requirement)
        if not constraint:
            direct.add(name)
    pins: dict[str, Version | None] = {}
    for line in lines:
        pin = parsed_line(without_comment(line))
        if not pin or (pin.marker and not pin.marker.evaluate(environment)):
            continue
        name = canonicalize_name(pin.name)
        if name not in direct:
            continue
        version = None
        if len(pin.specifier) == 1:
            spec = next(iter(pin.specifier))
            if spec.operator == '==' and '*' not in spec.version:
                version = Version(spec.version)
        if name in pins and pins[name] != version:
            raise ValueError(f'Conflicting active pins for {name} in uv.lock.')
        pins[name] = version
    for package in sorted(direct):
        yield package, active[package], pins.get(package)


def first_upload(
    name: str, version: Version, times: list[str | None], cutoff: datetime | None
) -> tuple[datetime | None, str | None]:
    """Check whether at least one non-yanked file predates the lock cutoff."""
    uploads = []
    for value in times:
        if not isinstance(value, str):
            continue
        try:
            uploaded = datetime.fromisoformat(value.replace('Z', '+00:00'))
        except ValueError:
            continue
        if uploaded.tzinfo is not None:
            uploads.append(uploaded.astimezone(timezone.utc))
    if not uploads:
        raise ValueError(f'Cannot verify the PyPI upload time for {name} {version}.')
    first = min(uploads)
    complete = len(uploads) == len(times)
    if cutoff is not None and first >= cutoff:
        if not complete:
            raise ValueError(f'Incomplete PyPI upload times for {name} {version}.')
        return first, f'{name} {version} has no file uploaded before the uv cutoff {cutoff.isoformat()}.'
    return first if complete else None, None


def select(
    row: Candidate, current: Version, constraints: SpecifierSet, mode: str, cutoff: datetime | None, limit: str | None
) -> Candidate:
    """Choose the first eligible release or report the first deferred release."""
    name = row['package']
    published = reviewer.published_releases(name)
    versions = stable_upgrades(published, current)
    if not versions:
        return row | {'status': 'up_to_date'}
    if limit:
        versions = [version for version in versions if within_limit(current, version, limit)]
        if not versions:
            return row | {
                'status': 'up_to_date',
                'reason': f'No newer stable release within the {limit} limit for {name}.',
            }
    if mode == 'latest':
        versions.reverse()
    else:
        versions = versions[:1]
    deferred = None
    for target in versions:
        uploaded, reason = first_upload(name, target, published[target], cutoff)
        if not reason:
            break
        if deferred is None:
            deferred = (target, uploaded, reason)
    else:
        assert deferred is not None
        target, uploaded, reason = deferred
    return row | {
        'status': 'cooldown' if reason else 'candidate',
        'reason': reason,
        'target': str(target),
        'target_uploaded_at': uploaded.isoformat() if uploaded else None,
        'update_type': update_type(current, target),
        'within_constraints': constraints.contains(target),
    }


def candidates(args: argparse.Namespace) -> Iterator[Candidate]:
    """Yield a result for each direct dependency and distinct locked version."""
    project, limits = pinned_project()
    packages = list(discover(project))
    cutoffs = Cutoffs.from_lock()
    for name, declarations, current in packages:
        cutoff = cutoffs.for_package(name)
        row: Candidate = dict(
            package=name,
            current_version=None,
            target=None,
            target_uploaded_at=None,
            exclude_newer=cutoff.isoformat() if cutoff else None,
            update_type=None,
            within_constraints=None,
            reason=None,
            sources=['uv.lock'],
        )
        bounds = SpecifierSet(','.join(str(req.specifier) for req in declarations))
        if bounds.is_unsatisfiable():
            detail = ', '.join(str(req.specifier) for req in declarations)
            yield row | {'status': 'conflict', 'reason': f'Conflicting declarations ({detail}).'}
            continue
        if current is None or any(req.url for req in declarations):
            yield row | {'status': 'unsupported', 'reason': 'No unique exact registry pin.'}
            continue
        row['current_version'] = str(current)
        try:
            yield select(row, current, bounds, args.mode, cutoff, limits.get(name))
        except (ValueError, OSError, HTTPException, KeyError, TypeError) as error:
            yield row | {'status': 'technical_error', 'reason': str(error)}


def markdown(report: dict[str, Any]) -> None:
    """Print the candidate report as a Markdown table."""
    print(f'## Dependency updates ({report["mode"]})\n')
    print(
        '| Package | Current | Target | Type | Within constraints | Uploaded | Lock cutoff | Status | Sources | Reason |'
    )
    print('|---|---|---|---|---|---|---|---|---|---|')
    for row in report['results']:
        values = [
            row[key]
            for key in (
                'package',
                'current_version',
                'target',
                'update_type',
                'within_constraints',
                'target_uploaded_at',
                'exclude_newer',
                'status',
            )
        ]
        values.extend([', '.join(row['sources']), row['reason']])
        print(
            '| '
            + ' | '.join(
                '—' if value is None else str(value).replace('|', r'\|').replace('\n', ' ') for value in values
            )
            + ' |'
        )


def main() -> int:
    """List candidates and signal conflicts or technical errors."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mode', choices=['bump', 'latest'], default='bump')
    parser.add_argument('--json', action='store_true', help='Emit JSON instead of Markdown')
    # Keep accepting --uv for existing callers.
    parser.add_argument('--uv', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args()
    try:
        results = list(candidates(args))
    except (ValueError, OverflowError, OSError, subprocess.SubprocessError, tomlkit.exceptions.TOMLKitError) as error:
        parser.error(str(error))
    report = dict(schema_version='2.0', mode=args.mode, results=results)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        markdown(report)
    return int(any(row['status'] in ('technical_error', 'conflict') for row in results))


if __name__ == '__main__':
    raise SystemExit(main())
