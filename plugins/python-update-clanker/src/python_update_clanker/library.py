"""Command-line interface for library compatibility checks."""

from __future__ import annotations

import argparse
import json
import subprocess

import tomlkit

from python_update_clanker.library_project import inspect_library, matrix
from python_update_clanker.library_resolver import resolve


def selection(parser: argparse.ArgumentParser) -> None:
    """Add the common transient matrix options."""
    parser.add_argument('--environment', action='append', required=True, metavar='PYTHON[:DJANGO]')
    parser.add_argument('--extra', action='append', default=[], help='Include a published extra (repeatable).')


def configure(parser: argparse.ArgumentParser) -> None:
    """Register the library workflow's commands."""
    commands = parser.add_subparsers(dest='operation', required=True)
    selection(commands.add_parser('matrix', help='Validate explicit Python and Django pairs.'))
    selection(commands.add_parser('candidates', help='Resolve the lowest direct versions for each environment.'))
    commands.add_parser('inspect', help='Read runtime, optional and development requirements.')


def execute(args: argparse.Namespace) -> int:
    """Return machine-readable library evidence and diagnostics."""
    try:
        project = inspect_library()
        if args.operation == 'inspect':
            result = project.report()
        else:
            rows = matrix(project, args.environment, args.extra)
            if args.operation == 'candidates':
                result = {'environments': [resolve(row, args.extra, {}).report() for row in rows]}
            else:
                result = {'environments': [row.report() for row in rows]}
    except (
        ValueError,
        TypeError,
        AttributeError,
        OSError,
        subprocess.SubprocessError,
        tomlkit.exceptions.TOMLKitError,
    ) as error:
        print(json.dumps({'status': 'error', 'reason': str(error)}))
        return 1
    print(json.dumps(result, indent=2))
    return 0
