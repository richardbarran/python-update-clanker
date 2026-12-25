# /// script
# requires-python = ">=3.10"
# dependencies = ["jsonschema>=4.18", "packaging>=24.2", "tomlkit"]
# ///
"""Preview and apply reviewed dependency changes in a single uv application."""

from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory
from typing import Any

import tomlkit
from check_companion_changes import (
    SCHEMAS,
    check,
    distribution,
    expect_root_pin,
    fixed_fields,
    read_lock,
    unique_keys,
)
from jsonschema import Draft202012Validator
from packaging.requirements import Requirement
from packaging.version import Version
from uv_commands import uv_output
from uv_pins import direct_groups, pinned_project, within_limit

PROJECT = Path('pyproject.toml')
LOCK = Path('uv.lock')
Files = dict[Path, bytes]


def fingerprint(*parts: bytes) -> str:
    """Bind an approval to an ordered sequence of exact byte strings."""
    digest = hashlib.sha256()
    for part in parts:
        digest.update(len(part).to_bytes(8, 'big'))
        digest.update(part)
    return digest.hexdigest()


def snapshot() -> Files:
    """Capture the project inputs without following links for writable files."""
    result = {}
    for path in (PROJECT, LOCK, Path('uv.toml'), Path('.python-version')):
        if path in (PROJECT, LOCK) and path.is_symlink():
            raise ValueError(f'Cannot safely replace a symlink at {path}.')
        if path in (PROJECT, LOCK) or path.exists():
            result[path] = path.read_bytes()
    if config := os.environ.get('UV_CONFIG_FILE'):
        result[Path(config).resolve()] = Path(config).read_bytes()
    return result


def baseline(files: Files) -> str:
    """Identify a specific application and its current dependency inputs."""
    return fingerprint(
        os.fsencode(Path.cwd()), *(part for path, data in files.items() for part in (os.fsencode(path), data))
    )


def replace_file(path: Path, data: bytes) -> None:
    """Replace one file atomically and retain its permission bits."""
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
        try:
            stream.write(data)
            stream.flush()
            shutil.copymode(path, temp)
            stream.close()
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)


def install(before: Files, after: Files) -> None:
    """Install verified bytes and roll back this turn if validation fails."""
    if snapshot() != before:
        raise ValueError('Project changed before application. Start a fresh review.')
    written = []
    try:
        for path in (PROJECT, LOCK):
            if after[path] == before[path]:
                continue
            if path.is_symlink() or path.read_bytes() != before[path]:
                raise ValueError(f'{path} changed during application.')
            replace_file(path, after[path])
            written.append(path)
        uv_output('lock', '--check')
        if snapshot() != after:
            raise ValueError('Project changed during validation.')
    except BaseException as error:
        conflicts = []
        for path in reversed(written):
            try:
                if path.is_symlink() or path.read_bytes() != after[path]:
                    conflicts.append(str(path))
                else:
                    replace_file(path, before[path])
            except OSError:
                conflicts.append(str(path))
        if conflicts:
            raise RuntimeError(
                f'Could not safely restore {", ".join(conflicts)}. Inspect the working files.'
            ) from error
        raise


def change_pin(data: bytes, name: str, old: str, new: str) -> bytes:
    """Replace only the target specifier in each matching direct declaration."""
    document = tomlkit.parse(data.decode())
    found = False
    for _, entries in direct_groups(document):
        for index, line in enumerate(entries):
            if not isinstance(line, str):
                continue
            requirement = Requirement(line)
            if distribution(requirement.name) != name:
                continue
            (spec,) = requirement.specifier
            if spec.operator != '==' or Version(spec.version) != Version(old):
                raise ValueError(f'Conflicting direct declaration for {name}.')
            # Replace the pin before the marker, leaving extras and spelling intact.
            match = re.search(r'==\s*(' + re.escape(spec.version) + r')(?=\s*[);]|\s*$)', line.partition(';')[0])
            if not match:
                raise ValueError(f'Cannot safely edit the pin for {name}.')
            entries[index] = line[: match.start(1)] + new + line[match.end(1) :]
            found = True
    if not found:
        raise ValueError(f'{name} is not a direct dependency.')
    return tomlkit.dumps(document).encode()


def read_review(data: bytes, name: str, target: str) -> dict[str, Any]:
    """Accept only a complete assessment of this specific proposed update."""
    review: dict[str, Any] = json.loads(data, object_pairs_hook=unique_keys)
    schema = json.loads((SCHEMAS / 'review-package-update.json').read_bytes())
    if not Draft202012Validator(schema).is_valid(review) or not review['report'].strip():
        raise ValueError('Invalid or incomplete review. Obtain a fresh assessment.')
    if review['verdict'] not in {'no_blockers', 'needs_review', 'companion_changes_required'}:
        raise ValueError(f'Cannot apply verdict {review["verdict"]}.')
    if review['package'] != name or review['packages'].get(name) != target or not review['current_version']:
        raise ValueError('The assessment does not match the requested package and target.')
    if set(review['removed_packages']) & review['packages'].keys():
        raise ValueError('Contradictory package changes in the review.')
    return review


def diff(before: Files, after: Files) -> str:
    """Show every proposed declaration and lockfile edit."""
    return ''.join(
        line
        for path in (PROJECT, LOCK)
        for line in difflib.unified_diff(
            before[path].decode().splitlines(True),
            after[path].decode().splitlines(True),
            fromfile=f'a/{path}',
            tofile=f'b/{path}',
        )
    )


def compare(before: Files, after: Files, review: dict[str, Any], direct: set[str]) -> list[str]:
    """Identify discrepancies requiring manual approval of the full diff."""
    name = review['package']
    old = review['current_version']
    target = review['packages'][name]
    settings, previous = read_lock(before[LOCK])
    updated, following = read_lock(after[LOCK])
    if previous.get(name, {}).get('version') != old or following.get(name, {}).get('version') != target:
        raise ValueError('The target does not match the reviewed version transition.')
    expect_root_pin(previous, name, old, target)
    issues = []
    if settings != updated:
        issues.append('Lock settings or resolution markers changed.')
    actual = {}
    removed = set()
    for key in sorted(previous.keys() | following.keys()):
        start = previous.get(key)
        end = following.get(key)
        if start == end:
            continue
        if key in direct and key != name:
            if (
                not start
                or not end
                or any(start.get(k) != end.get(k) for k in ('version', 'source', 'resolution-markers'))
            ):
                raise ValueError(f'Unrelated direct pin changed: {key}.')
        if not end:
            removed.add(key)
        elif not start:
            actual[key] = end['version']
        elif start.get('version') != end.get('version'):
            actual[key] = end['version']
            if fixed_fields(start) != fixed_fields(end):
                issues.append(f'{key}: source, artifact origin, markers or dependency metadata changed.')
        else:
            issues.append(f'{key}: unexpected metadata change.')
    if actual != review['packages'] or removed != set(review['removed_packages']):
        issues.append('Resolved versions, additions or removals differ from the review.')
    return issues


def resolve(root: Path, before: Files, updated: bytes, upgrades: list[str]) -> Files:
    """Resolve the requested changes together in an isolated project copy."""
    if root.is_relative_to(Path.cwd()):
        raise ValueError('Scratch directory must be outside the application.')
    # Copy local inputs, keeping generated environments and VCS state out of the scratch tree.
    shutil.copytree(
        Path.cwd(),
        root,
        dirs_exist_ok=True,
        symlinks=True,
        ignore=shutil.ignore_patterns('.git', '.venv', '__pycache__', '.pytest_cache', '.mypy_cache', '.ruff_cache'),
    )
    if (root / PROJECT).is_symlink() or (root / LOCK).is_symlink():
        raise ValueError('Refusing to edit linked scratch files.')
    (root / PROJECT).write_bytes(updated)
    (root / LOCK).write_bytes(before[LOCK])
    options = [part for package in upgrades for part in ('--upgrade-package', package)]
    uv_output('--directory', str(root), 'lock', *options)
    if (root / PROJECT).read_bytes() != updated:
        raise ValueError('Scratch declarations changed during resolution.')
    return {**before, PROJECT: updated, LOCK: (root / LOCK).read_bytes()}


def transitive_names(data: bytes, direct: set[str]) -> list[str]:
    """Collect registry-only transitives across all lock resolution markers."""
    packages = tomlkit.parse(data.decode()).unwrap()['package']
    registry = set()
    excluded = direct.copy()
    for package in packages:
        name = distribution(package['name'])
        if 'registry' in package['source']:
            registry.add(name)
        else:
            excluded.add(name)
    return sorted(registry - excluded)


def check_direct_pins(before: bytes, after: bytes, direct: set[str]) -> None:
    """Reject alterations to direct versions, sources or marker coverage in a batch."""

    def pins(data: bytes) -> list[str]:
        lock = tomlkit.parse(data.decode()).unwrap()
        records = [json.dumps(lock.get('resolution-markers', []))]
        for package in lock['package']:
            if distribution(package['name']) in direct:
                records.append(
                    json.dumps(
                        {key: package.get(key) for key in ('name', 'version', 'source', 'resolution-markers')},
                        sort_keys=True,
                    )
                )
        return sorted(records)

    if pins(before) != pins(after):
        raise ValueError('Transitive refresh would change a direct pin or resolution markers.')


def direct_preview(
    args: argparse.Namespace, root: Path, before: Files, direct: set[str], limits: dict[str, str]
) -> tuple[Files, bytes, bool, list[str]]:
    """Compare a reviewed target with the actual resolver proposal."""
    name = distribution(args.package)
    raw = args.review.read_bytes()
    review = read_review(raw, name, args.target)
    current = Version(review['current_version'])
    target = Version(args.target)
    if target <= current or target.is_prerelease or target.local or not within_limit(current, target, limits.get(name)):
        raise ValueError('Expected a newer stable release within the project policy.')
    updated = change_pin(before[PROJECT], name, review['current_version'], args.target)
    after = resolve(root, before, updated, [f'{name}=={target}'])
    issues = compare(before, after, review, direct)
    automatic = review['verdict'] == 'no_blockers' and not issues
    if review['verdict'] == 'companion_changes_required' and not issues:
        try:
            check(name, LOCK, root / LOCK, args.review)
        except ValueError as error:
            issues.append(str(error))
        else:
            automatic = args.allow_companions
    if args.review.read_bytes() != raw:
        raise ValueError('Review changed during preview.')
    return after, raw, automatic, issues


def run(args: argparse.Namespace) -> dict[str, Any]:
    """Validate a baseline, preview a review or apply an approved preview."""
    before = snapshot()
    project, limits = pinned_project()
    if 'workspace' in project.get('tool', {}).get('uv', {}) or 'dependencies' in project.get('project', {}).get(
        'dynamic', []
    ):
        raise ValueError('Workspace and dynamic dependencies are unsupported.')
    token = baseline(before)
    if args.command != 'baseline' and token != args.baseline:
        raise ValueError('Stale baseline. Re-review using the current project.')
    uv_output('lock', '--check')
    if snapshot() != before:
        raise ValueError('Project changed during baseline validation.')
    if args.command == 'baseline':
        return {'baseline': token}
    direct = {
        distribution(Requirement(line).name)
        for _, entries in direct_groups(project)
        for line in entries
        if isinstance(line, str)
    }
    # A sibling directory preserves relative dependencies such as ../shared.
    parent = Path.cwd().parent
    with TemporaryDirectory(prefix='clanker-', dir=parent if os.access(parent, os.W_OK) else None) as directory:
        root = Path(directory)
        if args.command == 'batch':
            upgrades = transitive_names(before[LOCK], direct)
            if not upgrades:
                return {'status': 'unchanged'}
            after = resolve(root, before, before[PROJECT], upgrades)
            check_direct_pins(before[LOCK], after[LOCK], direct)
            if after == before:
                return {'status': 'unchanged'}
            raw = b''
            automatic = False
            issues: list[str] = []
        else:
            after, raw, automatic, issues = direct_preview(args, root, before, direct, limits)
    if snapshot() != before:
        raise ValueError('Project changed during preview. Re-review before applying.')
    approval = fingerprint(token.encode(), raw, after[PROJECT], after[LOCK])
    result: dict[str, Any] = {
        'status': 'preview',
        'approval': approval,
        'auto_eligible': automatic,
        'findings': issues,
        'diff': diff(before, after),
    }
    if args.approve is not None or args.auto_accept is not None:
        if approval != (args.approve if args.approve is not None else args.auto_accept):
            raise ValueError('The proposal changed. Preview again and request fresh approval.')
        if args.auto_accept is not None and not automatic:
            raise ValueError('This proposal requires separate manual approval.')
        install(before, after)
        result['status'] = 'applied'
    return result


def main() -> int:
    """Print a JSON preview by default and write only for an explicit approval."""
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('baseline')
    batch = commands.add_parser('batch')
    batch.add_argument('--baseline', required=True)
    batch.add_argument('--approve')
    batch.set_defaults(auto_accept=None)
    direct = commands.add_parser('direct')
    direct.add_argument('package')
    direct.add_argument('target')
    direct.add_argument('--review', type=Path, required=True)
    direct.add_argument('--baseline', required=True)
    direct.add_argument('--allow-companions', action='store_true')
    consent = direct.add_mutually_exclusive_group()
    consent.add_argument('--approve')
    consent.add_argument('--auto-accept')
    args = parser.parse_args()
    try:
        result = run(args)
    except (
        ValueError,
        OSError,
        RuntimeError,
        subprocess.SubprocessError,
        tomlkit.exceptions.TOMLKitError,
        KeyError,
        TypeError,
    ) as error:
        print(json.dumps({'status': 'error', 'reason': str(error)}))
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
