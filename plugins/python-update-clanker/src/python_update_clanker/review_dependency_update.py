"""Review one dependency update against a uv project."""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
from http.client import HTTPException, IncompleteRead
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Iterable, TypedDict
from urllib.request import Request, urlopen

import tomlkit
from packaging.requirements import Requirement
from packaging.specifiers import SpecifierSet
from packaging.utils import (
    InvalidSdistFilename,
    InvalidWheelFilename,
    canonicalize_name,
    parse_sdist_filename,
    parse_wheel_filename,
)
from packaging.version import InvalidVersion, Version
from tomlkit.toml_document import TOMLDocument

from python_update_clanker.release_notes import Note, release_notes
from python_update_clanker.uv_commands import run_uv
from python_update_clanker.uv_export import locked_environment
from python_update_clanker.uv_pins import direct_groups, pinned_project, within_limit

Uploads = dict[Version, list[str | None]]
Change = TypedDict('Change', {'package': str, 'from': str | None, 'to': str | None})


class Compatibility(TypedDict, total=False):
    status: str
    reason: str
    relaxed_requirements: list[str]
    companion_changes: list[Change]


class Release(TypedDict, total=False):
    changelog: Note
    compatibility: Compatibility | None


class Review(TypedDict, total=False):
    package: str
    locked_version: str
    python: str
    platform: str
    releases: dict[str, Release]
    status: str
    reason: str
    skipped: dict[str, str]
    target_version: str
    compatibility: Compatibility


def published_releases(name: str) -> Uploads:
    """Group non-yanked PyPI files by release and upload time."""
    request = Request(
        f'https://pypi.org/simple/{name}/',
        headers={'Accept': 'application/vnd.pypi.simple.v1+json'},
    )
    attempts = 3
    for attempt in range(attempts):
        try:
            with urlopen(request, timeout=20) as response:
                files = json.load(response)['files']
            break
        except IncompleteRead:
            if attempt == attempts - 1:
                raise

    versions: Uploads = {}
    for file in files:
        if file['yanked'] is not False:  # Even an empty reason string marks a yanked file.
            continue
        filename = file['filename']
        try:
            if filename.endswith('.whl'):
                distribution, version, _, _ = parse_wheel_filename(filename)
            elif filename.endswith(('.tar.gz', '.zip')):
                distribution, version = parse_sdist_filename(filename)
            else:
                continue
        except (InvalidSdistFilename, InvalidWheelFilename):
            continue
        # A legacy suffix may parse as a version while changing the distribution name.
        if distribution != name:
            continue
        versions.setdefault(version, []).append(file.get('upload-time'))
    return versions


def stable_updates(published: Iterable[Version], locked_version: Version) -> list[Version]:
    """Select newer stable public versions in ascending order."""
    return sorted(
        version for version in published if version > locked_version and not (version.is_prerelease or version.local)
    )


def target_version(value: str) -> Version | str:
    """Parse a selection mode or explicit release version."""
    if value in ('next', 'next-compatible', 'latest-compatible'):
        return value
    try:
        return Version(value)
    except InvalidVersion as error:
        raise argparse.ArgumentTypeError(
            "expected 'next', 'next-compatible', 'latest-compatible', or a PEP 440 version"
        ) from error


def failed_resolution(resolved: subprocess.CompletedProcess[str], relaxed: list[str]) -> Compatibility:
    """Separate dependency conflicts from technical failures."""
    reason = resolved.stderr.strip()
    status = 'unverified'
    if 'No solution found' in reason:
        status = 'cannot_install'
        # uv names the filtered package, which can be a transitive dependency.
        hints = [line.strip() for line in reason.splitlines() if 'was filtered by `exclude-newer`' in line]
        if hints:
            status = 'cooldown'
            reason = '\n'.join(hint.partition(' Consider using')[0] for hint in hints)
    return {'status': status, 'reason': reason, 'relaxed_requirements': relaxed}


def successful_resolution(changes: list[Change], relaxed: list[str]) -> Compatibility:
    """Record the companion changes needed for a successful resolution."""
    return {
        'status': 'compatible_with_companion_changes' if changes else 'compatible',
        'companion_changes': changes,
        'relaxed_requirements': relaxed,
    }


def relax_target(project: TOMLDocument, name: str, version: Version) -> list[str]:
    """Relax only the requested direct pin in scratch metadata."""
    declarations = [entries for _, entries in direct_groups(project)]
    relaxed = set()
    for requirements in declarations:
        for index, value in enumerate(requirements):
            if not isinstance(value, str):
                continue  # Dependency group includes are tables.
            requirement = Requirement(value)
            if (
                canonicalize_name(requirement.name) == name
                and requirement.specifier
                and not requirement.specifier.contains(version, prereleases=True)
            ):
                requirement.specifier = SpecifierSet()
                requirements[index] = str(requirement)
                relaxed.add(value)
    return sorted(relaxed)


def check_candidate(name: str, version: Version, python: str) -> Compatibility:
    """Dry-run a dependency update with uv and collect companion changes."""
    args = (
        'lock',
        '--dry-run',
        '--upgrade-package',
        f'{name}=={version}',
        '--python',
        python,
        '--no-python-downloads',
        '--color',
        'never',
    )
    root = Path.cwd()
    project = tomlkit.parse((root / 'pyproject.toml').read_text(encoding='utf-8'))
    relaxed = relax_target(project, name, version)
    if relaxed:
        # Give uv the original lock preferences and project files with only the target bounds relaxed.
        with TemporaryDirectory(prefix='package-review-') as directory:
            shadow = Path(directory)
            for entry in root.iterdir():
                if entry.name not in {'pyproject.toml', 'uv.lock', '.venv', '.git'}:
                    (shadow / entry.name).symlink_to(entry, target_is_directory=entry.is_dir())
            (shadow / 'pyproject.toml').write_text(tomlkit.dumps(project), encoding='utf-8')
            shutil.copyfile(root / 'uv.lock', shadow / 'uv.lock')
            resolved = run_uv(*args, '--project', directory)
    else:
        resolved = run_uv(*args)

    if resolved.returncode:
        return failed_resolution(resolved, relaxed)

    changes: list[Change] = []
    for line in resolved.stderr.splitlines():
        match = re.fullmatch(r'(Update|Add|Remove) (\S+) (v.+)', line)
        if match is None:
            continue
        action, package, versions = match.groups()
        if canonicalize_name(package) == name:
            continue
        old, _, new = re.sub(r'\bv(?=\d)', '', versions).partition(' -> ')
        changes.append(
            {
                'package': package,
                'from': old if action != 'Add' else None,
                'to': (new if action == 'Update' else old) if action != 'Remove' else None,
            }
        )
    return successful_resolution(changes, relaxed)


def review(
    name: str,
    target: Version | str | None = None,
    max_update: str | None = None,
) -> Review:
    """Evaluate candidate releases and collect notes up to the selected target."""
    explicit = target not in (None, 'latest-compatible')
    next_compatible = target == 'next-compatible'
    _, limits = pinned_project()
    configured = limits.get(name)
    if configured == 'patch' or max_update is None:
        max_update = configured
    lock = locked_environment()
    locked_version = lock.registry_version(name)
    if locked_version is None:
        raise ValueError(f'No unique registry version of {name} is locked for this environment.')
    report: Review = {
        'package': name,
        'locked_version': str(locked_version),
        'python': lock.markers['python_full_version'],
        'platform': lock.markers['sys_platform'],
        'releases': {},
    }
    if isinstance(target, Version) and not within_limit(locked_version, target, max_update):
        report['status'] = 'invalid_target'
        report['reason'] = f'{target} exceeds the {max_update} limit for {name} at {locked_version}.'
        return report
    published = published_releases(name)
    stable = stable_updates(published, locked_version)
    candidates: Iterable[Version]
    if isinstance(target, Version):
        if target <= locked_version or target not in published:
            report['status'] = 'invalid_target'
            report['reason'] = f'{target} must be newer than {locked_version} and have a non-yanked PyPI file.'
            return report
        candidates = [target]
    else:
        eligible = [version for version in stable if within_limit(locked_version, version, max_update)]
        if not eligible:
            report['status'] = 'no_next_release' if target == 'next' else 'no_newer_release'
            if max_update:
                report['reason'] = f'No newer stable release within the {max_update} limit for {name}.'
            return report
        if next_compatible:
            candidates = eligible
        elif target == 'next':
            candidates = eligible[:1]
        else:
            candidates = reversed(eligible)

    deferred: Review | None = None
    for version in candidates:
        compatibility = check_candidate(name, version, lock.python)
        status = compatibility['status']
        if status == 'cooldown':
            reason = compatibility['reason']
            report.setdefault('skipped', {})[str(version)] = reason
            if deferred is None:
                deferred = {'status': 'cooldown', 'target_version': str(version), 'reason': reason}
            continue
        if status == 'cannot_install' and (not explicit or next_compatible):
            report.setdefault('skipped', {})[str(version)] = compatibility['reason']
            continue
        if status == 'unverified' and next_compatible:
            report.update({'status': 'unverified', 'target_version': str(version), 'reason': compatibility['reason']})
            return report
        break
    else:
        report.update(deferred or {'status': 'no_compatible_release'})
        return report

    report['target_version'] = str(version)
    relevant = sorted({entry for entry in stable if entry < version} | {version})
    for release, notes in release_notes(name, relevant).items():
        report['releases'][release] = {'changelog': notes}
    report['releases'][str(version)]['compatibility'] = compatibility
    return report


def execute(args: argparse.Namespace) -> int:
    """Emit a review as JSON and signal unverified or invalid requests."""
    try:
        report = review(args.package, args.target, args.max_update)
    except (ValueError, OSError, HTTPException, subprocess.SubprocessError) as error:
        print(json.dumps({'status': 'unverified', 'reason': str(error)}))
        return 1
    print(json.dumps(report, indent=2))
    return int(report.get('status') in ('invalid_target', 'unverified'))
