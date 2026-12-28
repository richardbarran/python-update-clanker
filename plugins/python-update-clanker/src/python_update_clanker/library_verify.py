"""Run a library's Python test command against both dependency boundaries."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from packaging.specifiers import SpecifierSet
from packaging.utils import canonicalize_name
from packaging.version import Version

from python_update_clanker.library_changes import lower_bound
from python_update_clanker.library_project import Environment, Library
from python_update_clanker.library_resolver import Resolution, resolve
from python_update_clanker.uv_commands import uv_output


def installed(python: Path, expected: dict[str, Version]) -> dict[str, str]:
    """Check actual distribution versions, including any selected Django series."""
    uv_output('pip', 'check', '--python', str(python))
    packages = json.loads(uv_output('pip', 'list', '--format', 'json', '--python', str(python)))
    versions: dict[str, str] = {canonicalize_name(p['name']): p['version'] for p in packages}
    for name, value in expected.items():
        found = versions.get(name)
        if not found or Version(found) != value:
            raise ValueError(f'Expected {name}=={value}, found {found}.')
    return {name: versions[name] for name in expected}


def run_suite(resolution: Resolution, command: list[str], install_project: bool) -> dict[str, Any]:
    """Test the current checkout using a fresh temporary interpreter, without a shell."""
    with TemporaryDirectory(prefix='library-test-') as directory:
        root = Path(directory)
        venv = root / 'venv'
        python = venv / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
        lock = root / 'pylock.toml'
        lock.write_text(resolution.exported, encoding='utf-8')
        uv_output('venv', '--python', resolution.row.python, '--no-python-downloads', str(venv))
        uv_output('pip', 'sync', '--python', str(python), str(lock))
        if install_project:
            uv_output('pip', 'install', '--python', str(python), '--no-deps', '.')
        versions = installed(python, resolution.versions)
        env = dict(os.environ, VIRTUAL_ENV=str(venv), UV_PROJECT_ENVIRONMENT=str(venv), UV_PYTHON=str(python))
        env['PATH'] = str(python.parent) + os.pathsep + env.get('PATH', '')
        for key in ('PYTHONHOME', 'PYTHONPATH', 'CHANGELOGS_GITHUB_API_TOKEN'):
            env.pop(key, None)
        # Keep test logs off stdout so the CLI's JSON remains parseable.
        with (root / 'tests.log').open('w+b') as log:
            result = subprocess.run([str(python), *command], env=env, stdout=log, stderr=subprocess.STDOUT, check=False)
            log.seek(max(0, log.tell() - 8192))
            output = log.read().decode(errors='replace')
        installed(python, resolution.versions)
        return dict(
            status='passed' if result.returncode == 0 else 'failed',
            installed=versions,
            exit_code=result.returncode,
            output_tail=output,
        )


def boundary(row: Environment, extras: list[str], groups: list[str], highest: bool) -> Resolution:
    """Prevent test dependencies from silently raising minimums or lowering latest versions."""
    chosen = resolve(row, extras, {}, highest=highest)
    if not highest:
        for declaration in row.active:
            name = declaration.name
            floor = lower_bound(declaration)
            # Later Django series deliberately exercise a higher minimum.
            if name == 'django' and row.django and floor is not None:
                floor = max(floor, Version(row.django))
            if floor is None or chosen.versions[name] != floor:
                raise ValueError(
                    f'{name} resolved to {chosen.versions[name]} instead of the advertised minimum {floor}. Review library propose.'
                )
    if not groups:
        return chosen
    exact = {name: SpecifierSet(f'=={version}') for name, version in chosen.versions.items()}
    return resolve(row, extras, exact, highest=True, groups=groups)


def verify(
    project: Library,
    rows: list[Environment],
    extras: list[str],
    groups: list[str],
    command: list[str],
    install_project: bool,
) -> dict[str, Any]:
    """Run every selected pair and keep infrastructure errors distinct from failing tests."""
    if unknown := set(groups) - project.groups:
        raise ValueError(f'Unknown test groups: {sorted(unknown)}')
    if command[:1] != ['--'] or len(command) < 2:
        raise ValueError('Supply Python test arguments after --, for example -- -m pytest.')
    checks = []
    for row in rows:
        for mode in ('minimum', 'latest'):
            try:
                resolution = boundary(row, extras, groups, mode == 'latest')
                result = run_suite(resolution, command[1:], install_project)
            except (OSError, ValueError, subprocess.SubprocessError) as error:
                result = {'status': 'error', 'reason': str(error)}
            checks.append(dict(environment=row.label, python=row.markers['python_full_version'], mode=mode, **result))
    passed = all(check['status'] == 'passed' for check in checks)
    return dict(status='passed' if passed else 'incomplete', checks=checks)
