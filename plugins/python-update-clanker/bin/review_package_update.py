# /// script
# requires-python = ">=3.10"
# dependencies = ["markdown-it-py", "packaging>=24.2", "tomlkit"]
# ///
"""Review one published upgrade against a uv project or compiled requirements files."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from http.client import HTTPException, IncompleteRead
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Iterable, Sequence, TypedDict, cast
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
from uv_pins import direct_groups, pinned_project

Uploads = dict[Version, list[str | None]]
Pins = dict[str, Version | str]
Change = TypedDict('Change', {'package': str, 'from': str | None, 'to': str | None})


class Compatibility(TypedDict, total=False):
    status: str
    reason: str
    relaxed_requirements: list[str]
    companion_changes: list[Change]
    requirements: dict[str, Compatibility]
    divergent_versions: dict[str, dict[str, str]]


class Release(TypedDict, total=False):
    changelog: Note
    compatibility: Compatibility | None


class Review(TypedDict, total=False):
    package: str
    locked_version: str
    locked_versions: dict[str, str | None]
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


# pip-compile leaves these out of its output unless told otherwise.
PIP_TOOLS_OMITS = {'distribute', 'pip', 'setuptools'}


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


def cooldown_hours() -> int | None:
    """Read and validate the optional project cooldown in hours."""
    path = Path('pyproject.toml')
    if not path.is_file():
        return None
    project = tomlkit.parse(path.read_text(encoding='utf-8')).unwrap()
    tools = project.get('tool', {})
    if not isinstance(tools, dict):
        raise ValueError('[tool] must be a table.')
    settings = tools.get('python-update-clanker', {})
    if not isinstance(settings, dict):
        raise ValueError('[tool.python-update-clanker] must be a table.')
    if 'cooldown-hours' not in settings:
        return None
    hours = settings['cooldown-hours']
    if type(hours) is not int or hours <= 0:
        raise ValueError('cooldown-hours must be a positive integer. Omit this setting to disable the cooldown.')
    return hours


class Cooldown:
    """Compare every proposed version against the same instant for this review."""

    def __init__(self, hours: int | None) -> None:
        self.hours = hours or 0
        self.now = datetime.now(timezone.utc)
        self.releases: dict[str, Uploads] = {}

    def published(self, name: str) -> Uploads:
        """Cache PyPI metadata for the duration of a review."""
        if name not in self.releases:
            self.releases[name] = published_releases(name)
        return self.releases[name]

    def first_upload(self, name: str, version: Version) -> tuple[datetime, bool]:
        """Return the earliest known upload and whether every file had a timestamp."""
        times = self.published(name).get(version, [])
        uploads = []
        for value in times:
            if isinstance(value, str):
                try:
                    uploaded = datetime.fromisoformat(value.replace('Z', '+00:00'))
                except ValueError:
                    continue
                if uploaded.tzinfo is not None:
                    uploads.append(uploaded)
        if not uploads:
            raise ValueError(f'Cannot verify the PyPI upload time for {name} {version}.')
        return min(uploads), len(uploads) == len(times)

    def reason(self, name: str, version: Version) -> str | None:
        """Explain why a release is still within the cooldown."""
        # One sufficiently old upload proves eligibility even if another lacks a time.
        first, complete = self.first_upload(name, version)
        if (self.now - first).total_seconds() >= self.hours * 3600:
            return None
        if not complete:
            raise ValueError(f'Incomplete PyPI upload times for {name} {version}.')
        return f'{name} {version} is within the {self.hours}-hour cooldown.'

    def companion_reason(self, compatibility: Compatibility) -> str | None:
        """Return the first cooldown blocking a companion upgrade."""
        results = compatibility.get('requirements', {'project': compatibility})
        for result in results.values():
            for change in result.get('companion_changes', []):
                if change['to'] is None:
                    continue
                name = canonicalize_name(change['package'])
                reason = self.reason(name, Version(change['to']))
                if reason:
                    return reason
        return None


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
    status = 'cannot_install' if 'No solution found' in reason else 'unverified'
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
    if not Path('uv.lock').is_file():
        raise ValueError('uv.lock is missing. Create a current lockfile before reviewing.')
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


def read_pins(path: Path, environment: dict[str, str]) -> Pins:
    """Map each package in a compiled file to its version, or to its URL."""
    pins: Pins = {}
    for line in path.read_text(encoding='utf-8').splitlines():
        # Hash options follow the requirement on continuation lines.
        requirement = parsed_line(without_comment(line).removesuffix('\\').strip())
        if requirement is None or (requirement.marker is not None and not requirement.marker.evaluate(environment)):
            continue
        name = canonicalize_name(requirement.name)
        if requirement.url:
            pins[name] = requirement.url
            continue
        versions = [spec.version for spec in requirement.specifier if spec.operator == '==']
        if len(versions) == 1:
            pins[name] = Version(versions[0])
    return pins


def included_files(path: Path) -> list[Path]:
    """Return a requirements file and the local files it includes or is constrained by."""
    found = []
    pending = [path]
    while pending:
        current = pending.pop()
        if current in found:
            continue
        found.append(current)
        for line in current.read_text(encoding='utf-8').splitlines():
            match = re.fullmatch(
                r'(?:-r|-c|--requirement|--constraint)(?:\s+|=|(?<=-[rc]))(\S+)',
                without_comment(line),
            )
            if match and '://' not in match[1]:
                pending.append(Path(os.path.normpath(current.parent / match[1])))
    return found


def mirror_project(source: Path, destination: Path, copied: set[Path]) -> None:
    """Link a project into a new directory, with real copies of the files to change."""
    for entry in source.iterdir():
        mirrored = destination / entry.name
        if entry in copied:
            shutil.copyfile(entry, mirrored)
        elif any(entry in path.parents for path in copied):
            mirrored.mkdir()
            mirror_project(entry, mirrored, copied)
        elif entry.name not in {'.venv', '.git'}:
            mirrored.symlink_to(entry, target_is_directory=entry.is_dir())


def relax_requirements(path: Path, name: str, version: Version, explicit: bool) -> list[str]:
    """Drop bounds on the package that exclude the version, and return the originals."""
    relaxed = []
    lines = path.read_text(encoding='utf-8').splitlines()
    for index, line in enumerate(lines):
        original = without_comment(line)
        requirement = parsed_line(original)
        if (
            requirement is None
            or canonicalize_name(requirement.name) != name
            or requirement.specifier.contains(version, prereleases=True)
        ):
            continue
        # Pins record the last upgrade. Only an explicit review overrides a range.
        pinned = any(
            spec.operator in {'==', '==='} and not spec.version.endswith('.*') for spec in requirement.specifier
        )
        if explicit or pinned:
            requirement.specifier = SpecifierSet()
            lines[index] = str(requirement)
            relaxed.append(original)
    if relaxed:
        path.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    return relaxed


def requirements_python(locks: Iterable[Path]) -> str:
    """Find the interpreter identified by compiled requirement headers."""
    versions = set()
    for lock in locks:
        header = re.search(
            r'^# This file is autogenerated by pip-compile with Python (\S+)$',
            lock.read_text(encoding='utf-8'),
            re.MULTILINE,
        )
        if header:
            versions.add(header[1])
    if len(versions) > 1:
        raise ValueError(f'The requirements were compiled for Python {" and ".join(sorted(versions))}.')

    environment = dict(os.environ)
    if Path(environment.get('VIRTUAL_ENV', '')) == Path(sys.prefix):
        del environment['VIRTUAL_ENV']
        environment['PATH'] = os.pathsep.join(
            entry for entry in environment['PATH'].split(os.pathsep) if Path(entry) != Path(sys.executable).parent
        )
    return uv_output(
        'python',
        'find',
        *versions,
        '--no-python-downloads',
        '--python-preference',
        'system',
        env=environment,
    )


class RequirementsProject:
    """Requirements files that are each compiled into a .txt file beside them."""

    def __init__(self, name: str, inputs: Sequence[str]) -> None:
        self.name = name
        self.root = Path.cwd()
        self.locks = {}
        for value in inputs:
            path = Path(os.path.normpath(self.root / value))
            if path.suffix != '.in' or not path.is_relative_to(self.root):
                raise ValueError(f'{value} must be a .in file inside the current directory.')
            if not path.is_file() or not path.with_suffix('.txt').is_file():
                raise ValueError(f'{value} and its compiled .txt file must both exist.')
            self.locks[path] = path.with_suffix('.txt')

        self.included = {path: included_files(path) for path in self.locks}
        self.files = {file for files in self.included.values() for file in files}
        self.files.update(self.locks.values())
        for file in self.files:
            if not file.is_relative_to(self.root):
                raise ValueError(f'{file} is outside the current directory.')
        self.check_order()

        self.python = requirements_python(self.locks.values())
        self.environment = probe_environment(self.python)
        self.pins = {path: read_pins(lock, self.environment) for path, lock in self.locks.items()}
        self.locked: dict[Path, Version | None] = {}
        for path, pins in self.pins.items():
            pin = pins.get(name)
            if isinstance(pin, str):
                raise ValueError(f'{name} is installed from a URL, not from PyPI.')
            self.locked[path] = pin
        if not any(self.locked.values()):
            raise ValueError(f'{name} is not pinned in any of the requirements files.')
        self.check_locks()

    def label(self, path: Path) -> str:
        """Format a project-relative source label for the report."""
        return path.relative_to(self.root).as_posix()

    def check_order(self) -> None:
        """Verify that compiled constraints precede their consumers."""
        compiled = set()
        for path, lock in self.locks.items():
            for other, other_lock in self.locks.items():
                if other_lock in self.included[path] and other_lock not in compiled:
                    raise ValueError(f'List {self.label(other)} before {self.label(path)}, which uses its output.')
            compiled.add(lock)

    def compile(self, shadow: Path, path: Path, *args: str) -> tuple[subprocess.CompletedProcess[str], Pins | None]:
        """Compile a scratch input and read its resulting pins."""
        source = path.relative_to(self.root)
        resolved = run_uv(
            '--directory',
            str(shadow),
            'pip',
            'compile',
            source.as_posix(),
            '--output-file',
            source.with_suffix('.txt').as_posix(),
            '--python',
            self.python,
            '--no-python-downloads',
            '--no-strip-extras',
            '--quiet',
            '--color',
            'never',
            *args,
        )
        if resolved.returncode:
            return resolved, None
        pins = read_pins(shadow / source.with_suffix('.txt'), self.environment)
        for omitted in PIP_TOOLS_OMITS - self.pins[path].keys():
            pins.pop(omitted, None)
        return resolved, pins

    def check_locks(self) -> None:
        """Check that all compiled locks match their current inputs."""
        with TemporaryDirectory(prefix='package-review-') as directory:
            shadow = Path(directory).resolve()
            mirror_project(self.root, shadow, self.files)
            for path, lock in self.locks.items():
                resolved, pins = self.compile(shadow, path)
                if pins is None:
                    raise ValueError(f'{self.label(path)}: {resolved.stderr.strip()}')
                if pins != self.pins[path]:
                    changed = sorted(
                        package
                        for package in pins.keys() | self.pins[path].keys()
                        if pins.get(package) != self.pins[path].get(package)
                    )
                    raise ValueError(
                        f'{self.label(lock)} differs from what uv resolves for '
                        f'{self.label(path)}: {", ".join(changed)}. Recompile it before reviewing.'
                    )

    def check_candidate(self, version: Version, explicit: bool) -> Compatibility:
        """Compile each affected input and compare its pins with the baseline."""
        results: dict[str, Compatibility] = {}
        resolved_pins = {}
        with TemporaryDirectory(prefix='package-review-') as directory:
            shadow = Path(directory).resolve()
            mirror_project(self.root, shadow, self.files)
            # A compiled constraint changes only by compiling its own .in file.
            compiled = {file for file in self.files if file.suffix == '.txt' and file.with_suffix('.in').is_file()}
            relaxed = {
                file: relax_requirements(shadow / file.relative_to(self.root), self.name, version, explicit)
                for file in self.files - compiled
            }
            for path, locked in self.locked.items():
                if locked is None or locked >= version:
                    resolved_pins[self.label(path)] = self.pins[path]
                    results[self.label(path)] = {'status': 'not_used' if locked is None else 'already_satisfied'}
                    continue
                originals = sorted({line for file in self.included[path] for line in relaxed.get(file, [])})
                resolved, pins = self.compile(shadow, path, '--upgrade-package', f'{self.name}=={version}')
                if pins is None:
                    results[self.label(path)] = failed_resolution(resolved, originals)
                    continue
                resolved_pins[self.label(path)] = pins
                before = self.pins[path]
                changes: list[Change] = [
                    {
                        'package': package,
                        'from': str(before[package]) if package in before else None,
                        'to': str(pins[package]) if package in pins else None,
                    }
                    for package in sorted(before.keys() | pins.keys())
                    if package != self.name and before.get(package) != pins.get(package)
                ]
                results[self.label(path)] = successful_resolution(changes, originals)

        # Deltas alone miss versions that stayed pinned in another environment.
        versions: dict[str, dict[str, Version]] = {}
        for label, pins in resolved_pins.items():
            for package, pin in pins.items():
                if isinstance(pin, Version):
                    versions.setdefault(package, {})[label] = pin
        divergent = {
            package: {label: str(pin) for label, pin in files.items()}
            for package, files in versions.items()
            if len(set(files.values())) > 1
        }

        statuses = [result['status'] for result in results.values()]
        compatibility: Compatibility = {
            'status': next(
                status
                for status in (
                    'cannot_install',
                    'unverified',
                    'compatible_with_companion_changes',
                    'compatible',
                )
                if status in statuses
            ),
            'requirements': results,
        }
        if divergent:
            compatibility['divergent_versions'] = divergent
        reasons = [f'{label}: {result["reason"]}' for label, result in results.items() if 'reason' in result]
        if reasons:
            compatibility['reason'] = '\n'.join(reasons)
        return compatibility


def review(
    name: str,
    target: Version | str | None = None,
    requirements: Sequence[str] = (),
    ignore_cooldown: bool = False,
    max_update: str | None = None,
) -> Review:
    """Evaluate candidate releases and collect notes up to the selected target."""
    hours = cooldown_hours()
    cooldown = Cooldown(hours) if hours and not ignore_cooldown else None
    explicit = target is not None
    next_compatible = target == 'next-compatible'
    if requirements:
        project = RequirementsProject(name, requirements)
        environment = project.environment
        # Start from the oldest version so that the notes cover every file.
        installed = min(version for version in project.locked.values() if version)
        locked: Review = {
            'locked_versions': {
                project.label(path): str(version) if version else None for path, version in project.locked.items()
            }
        }

        def check(version: Version) -> Compatibility:
            return project.check_candidate(version, explicit)
    else:
        pinned_project()
        installed, python, environment = locked_project(name)
        locked = {'locked_version': str(installed)}

        def check(version: Version) -> Compatibility:
            return check_candidate(name, version, python)

    report: Review = {
        'package': name,
        **locked,
        'python': environment['python_full_version'],
        'platform': environment['sys_platform'],
        'releases': {},
    }
    published = cooldown.published(name) if cooldown else published_releases(name)
    stable = stable_upgrades(published, installed)
    candidates: Iterable[Version]
    if isinstance(target, Version):
        if target <= installed or target not in published:
            report['status'] = 'invalid_target'
            report['reason'] = f'{target} must be newer than {installed} and have a non-yanked PyPI file.'
            return report
        candidates = [target]
    elif not stable:
        report['status'] = 'no_next_release' if target == 'bump' else 'no_newer_release'
        return report
    elif next_compatible:
        candidates = stable
        if max_update:
            candidates = [
                version
                for version in stable
                if (version.epoch, version.major) == (installed.epoch, installed.major)
                and (max_update == 'minor' or version.minor == installed.minor)
            ]
            if not candidates:
                report['status'] = 'no_newer_release'
                report['reason'] = f'No newer stable release within --max-update {max_update}.'
                return report
    else:
        candidates = stable[:1] if target == 'bump' else reversed(stable)

    deferred: Review | None = None
    for version in candidates:
        reason = cooldown.reason(name, version) if cooldown else None
        compatibility = None
        if not reason:
            compatibility = check(version)
            if compatibility['status'] == 'cannot_install' and (not explicit or next_compatible):
                report.setdefault('skipped', {})[str(version)] = compatibility['reason']
                continue
            if compatibility['status'] == 'unverified' and next_compatible:
                report.update(
                    {'status': 'unverified', 'target_version': str(version), 'reason': compatibility['reason']}
                )
                return report
            if cooldown and compatibility['status'] == 'compatible_with_companion_changes':
                reason = cooldown.companion_reason(compatibility)
        if not reason:
            break

        # Keep the first deferred release in search order.
        if deferred is None:
            deferred = {'status': 'cooldown', 'target_version': str(version), 'reason': reason}
            if compatibility:
                deferred['compatibility'] = compatibility
        report.setdefault('skipped', {})[str(version)] = reason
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
    parser.add_argument(
        '--requirements',
        action='append',
        default=[],
        metavar='FILE.in',
        help='a pip-tools input file compiled to a .txt beside it, instead of uv.lock; '
        'repeat for each file, with a file before any that use its output',
    )
    parser.add_argument(
        '--ignore-cooldown',
        action='store_true',
        help='Bypass the plugin cooldown for this review without changing uv settings.',
    )
    args = parser.parse_args()
    if args.max_update and args.target != 'next-compatible':
        parser.error('--max-update requires next-compatible')
    try:
        report = review(args.package, args.target, args.requirements, args.ignore_cooldown, args.max_update)
    except (ValueError, OSError, HTTPException, subprocess.SubprocessError) as error:
        print(json.dumps({'status': 'unverified', 'reason': str(error)}))
        return 1
    print(json.dumps(report, indent=2))
    return int(report.get('status') in ('invalid_target', 'unverified'))


if __name__ == '__main__':
    sys.exit(main())
