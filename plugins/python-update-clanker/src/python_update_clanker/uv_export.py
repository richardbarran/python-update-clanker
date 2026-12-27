"""Read the consuming interpreter's active versions from a structured uv export."""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from typing import cast

import tomlkit
from packaging.pylock import Package, Pylock, PylockValidationError
from packaging.version import Version

from python_update_clanker.uv_commands import uv_output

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


def probe_environment(python: str) -> dict[str, str]:
    """Read marker values from the target interpreter."""
    result = subprocess.run(
        [python, '-I', '-c', ENVIRONMENT_PROBE],
        check=True,
        capture_output=True,
        text=True,
        timeout=20,
    )
    return cast(dict[str, str], json.loads(result.stdout))


@dataclass
class LockedEnvironment:
    """Interpreter and marker-selected packages from one locked export."""

    python: str
    markers: dict[str, str]
    packages: dict[str, list[Package]]

    def registry_version(self, name: str) -> Version | None:
        """Return a single registry pin, rejecting ambiguous active sources."""
        matches = self.packages.get(name, [])
        if len(matches) > 1:
            raise ValueError(f'Conflicting active pins for {name} in uv.lock.')
        if not matches or not matches[0].index:
            return None
        return matches[0].version


def active_packages(exported: str, markers: dict[str, str]) -> dict[str, list[Package]]:
    """Select active entries without filtering wheels by the plugin interpreter's tags."""
    try:
        lock = Pylock.from_dict(tomlkit.parse(exported).unwrap())
    except (tomlkit.exceptions.TOMLKitError, PylockValidationError) as error:
        raise ValueError(f'Invalid pylock.toml export from uv: {error}') from error
    active: dict[str, list[Package]] = {}
    for package in lock.packages:
        if package.marker is None or package.marker.evaluate(markers):
            active.setdefault(package.name, []).append(package)
    return active


def locked_environment(*, offline: bool = False) -> LockedEnvironment:
    """Export all dependency groups and extras for the project's selected Python."""
    python = uv_output('python', 'find', '--no-python-downloads')
    try:
        exported = uv_output(
            'export',
            '--locked',
            '--all-groups',
            '--all-extras',
            '--no-emit-project',
            '--format',
            'pylock.toml',
            '--no-header',
            *(['--offline', '--no-build'] if offline else []),
        )
    except ValueError as error:
        raise ValueError(
            f'uv could not export the locked dependencies across all groups and extras: {error}'
        ) from error
    markers = probe_environment(python)
    return LockedEnvironment(python, markers, active_packages(exported, markers))
