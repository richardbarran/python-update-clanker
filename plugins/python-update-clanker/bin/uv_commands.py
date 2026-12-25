"""Run uv without changing the caller’s working directory."""

from __future__ import annotations

import subprocess


def run_uv(*args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    """Run uv and capture both output streams for diagnostics."""
    result = subprocess.run(['uv', *args], capture_output=True, text=True, timeout=180, env=env)
    # A settings parse failure can leave uv running with no configured cutoff.
    if 'Failed to parse' in result.stderr and (
        'during settings discovery' in result.stderr or 'exclude-newer' in result.stderr
    ):
        raise ValueError('uv could not parse project settings. Check the uv configuration, including exclude-newer.')
    return result


def uv_output(*args: str, env: dict[str, str] | None = None) -> str:
    """Return uv output or raise with its diagnostic."""
    result = run_uv(*args, env=env)
    if result.returncode:
        raise ValueError(result.stderr.strip())
    return result.stdout.strip()
