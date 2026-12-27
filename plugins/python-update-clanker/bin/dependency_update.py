"""Run the plugin CLI from the consuming project's working directory."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


def main() -> int:
    """Run the locked plugin with an installed Python and forward its exit status."""
    plugin = Path(__file__).resolve().parents[1]
    command = [
        'uv',
        'run',
        '--isolated',
        # Override UV_CONFIG_FILE for this invocation only. Nested app commands inherit it.
        '--config-file',
        os.devnull,
        '--locked',
        '--no-build',
        '--no-python-downloads',
        '--project',
        str(plugin),
        'dependency-update',
        *sys.argv[1:],
    ]
    try:
        return subprocess.run(command, check=False).returncode
    except FileNotFoundError:
        print('dependency-update requires uv on PATH.', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
