# /// script
# requires-python = ">=3.10"
# dependencies = ["markdown-it-py", "packaging>=24.2", "tomlkit"]
# ///
"""Review one published upgrade against a uv project."""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from http.client import HTTPException, IncompleteRead
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Iterable, TypedDict, cast
from urllib.request import Request, urlopen

import tomlkit
from packaging.requirements import InvalidRequirement, Requirement
from packaging.specifiers import SpecifierSet
from packaging.utils import (
    InvalidSdistFilename,
    InvalidWheelFilename,
    canonicalize_name,
    parse_sdist_filename,
    parse_wheel_filename,
)
from packaging.version import InvalidVersion, Version
from release_notes import Note, release_notes
from tomlkit.toml_document import TOMLDocument
from uv_commands import run_uv, uv_output
from uv_pins import direct_groups, pinned_project, within_limit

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


ENVIRONMENT_PROBE = """
import json
import os
import platform
import sys

implementation = sys.implementation.version
implementation_version = ".".join(map(str, implementation[:3]))
if implementation.releaselevel != "final":
    implementation_version += implementation.releaselevel[0] + str(implementation.serial)
print(json.dumps({
    "implementation_name": sys.implementation.name,
    "implementation_version": implementation_version,
    "os_name": os.name,
    "sys_platform": sys.platform,
    "platform_machine": platform.machine(),
    "platform_release": platform.release(),
    "platform_system": platform.system(),
    "platform_version": platform.version(),
    "platform_python_implementation": platform.python_implementation(),
    "python_full_version": platform.python_version(),
    "python_version": ".".join(map(str, sys.version_info[:2])),
}))
"""


def parsed_line(line: str) -> Requirement | None:
    """Parse a requirement or skip non-requirement export lines."""
    try:
        return Requirement(line)
    except InvalidRequirement:
        return None  # uv also emits editable paths and index directives.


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


def stable_upgrades(published: Iterable[Version], installed: Version) -> list[Version]:
    """Select newer stable public versions in ascending order."""
    return sorted(
        version for version in published if version > installed and not (version.is_prerelease or version.local)
    )


def target_version(value: str) -> Version | str:
    """Parse a selection mode or explicit release version."""
    if value in ('bump', 'next-compatible'):
        return value
    try:
        return Version(value)
    except InvalidVersion as error:
        raise argparse.ArgumentTypeError("expected 'bump', 'next-compatible', or a PEP 440 version") from error


def probe_environment(python: str) -> dict[str, str]:
    """Read marker values from the target interpreter."""
    result = subprocess.run(
        [python, '-c', ENVIRONMENT_PROBE],
        check=True,
        capture_output=True,
        text=True,
        timeout=20,
    )
    return cast(dict[str, str], json.loads(result.stdout))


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
    """Dry-run a uv upgrade and collect companion changes."""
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


def locked_project(name: str) -> tuple[Version, str, dict[str, str]]:
    """Return the version in uv.lock with the interpreter and environment it applies to."""
    python = uv_output('python', 'find', '--no-python-downloads')
    try:
        exported = uv_output(
            'export',
            '--locked',
            '--all-groups',
            '--all-extras',
            '--format',
            'requirements-txt',
            '--no-hashes',
            '--no-header',
            '--no-annotate',
            '--no-emit-project',
        )
    except ValueError as error:
        raise ValueError(
            f'uv could not export the locked dependencies across all groups and extras: {error}'
        ) from error
    environment = probe_environment(python)
    matches = []
    for line in exported.splitlines():
        requirement = parsed_line(line)
        if (
            requirement
            and canonicalize_name(requirement.name) == name
            and (requirement.marker is None or requirement.marker.evaluate(environment))
        ):
            matches.append(requirement)
    versions = {spec.version for requirement in matches for spec in requirement.specifier if spec.operator == '=='}
    if len(versions) != 1 or any(requirement.url for requirement in matches):
        raise ValueError(f'No unique registry version of {name} is locked for this environment.')
    return Version(versions.pop()), python, environment


def without_comment(line: str) -> str:
    """Strip a trailing requirement comment while preserving URL fragments."""
    return re.sub(r'(^|\s+)#.*', '', line).strip()


def review(
    name: str,
    target: Version | str | None = None,
    max_update: str | None = None,
) -> Review:
    """Evaluate candidate releases and collect notes up to the selected target."""
    explicit = target is not None
    next_compatible = target == 'next-compatible'
    _, limits = pinned_project()
    configured = limits.get(name)
    if configured == 'patch' or max_update is None:
        max_update = configured
    installed, python, environment = locked_project(name)
    report: Review = {
        'package': name,
        'locked_version': str(installed),
        'python': environment['python_full_version'],
        'platform': environment['sys_platform'],
        'releases': {},
    }
    if isinstance(target, Version) and not within_limit(installed, target, max_update):
        report['status'] = 'invalid_target'
        report['reason'] = f'{target} exceeds the {max_update} limit for {name} at {installed}.'
        return report
    published = published_releases(name)
    stable = stable_upgrades(published, installed)
    candidates: Iterable[Version]
    if isinstance(target, Version):
        if target <= installed or target not in published:
            report['status'] = 'invalid_target'
            report['reason'] = f'{target} must be newer than {installed} and have a non-yanked PyPI file.'
            return report
        candidates = [target]
    else:
        eligible = [version for version in stable if within_limit(installed, version, max_update)]
        if not eligible:
            report['status'] = 'no_next_release' if target == 'bump' else 'no_newer_release'
            if max_update:
                report['reason'] = f'No newer stable release within the {max_update} limit for {name}.'
            return report
        if next_compatible:
            candidates = eligible
        elif target == 'bump':
            candidates = eligible[:1]
        else:
            candidates = reversed(eligible)

    deferred: Review | None = None
    for version in candidates:
        compatibility = check_candidate(name, version, python)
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


def main() -> int:
    """Emit a review as JSON and signal unverified or invalid requests."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('package', type=lambda name: canonicalize_name(name, validate=True))
    parser.add_argument(
        'target',
        nargs='?',
        type=target_version,
        help="'bump', 'next-compatible', an exact newer version, or omit for the latest compatible release",
    )
    parser.add_argument('--max-update', choices=('patch', 'minor'), help='Version ceiling for next-compatible')
    args = parser.parse_args()
    if args.max_update and args.target != 'next-compatible':
        parser.error('--max-update requires next-compatible')
    try:
        report = review(args.package, args.target, args.max_update)
    except (ValueError, OSError, HTTPException, subprocess.SubprocessError) as error:
        print(json.dumps({'status': 'unverified', 'reason': str(error)}))
        return 1
    print(json.dumps(report, indent=2))
    return int(report.get('status') in ('invalid_target', 'unverified'))


if __name__ == '__main__':
    sys.exit(main())
