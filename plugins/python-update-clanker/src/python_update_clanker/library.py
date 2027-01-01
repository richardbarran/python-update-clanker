"""Command-line interface for library compatibility checks."""

from __future__ import annotations

import argparse
import json
import subprocess

import tomlkit

from python_update_clanker.library_changes import proposal
from python_update_clanker.library_project import inspect_library, matrix
from python_update_clanker.library_resolver import proposed_floors, resolve
from python_update_clanker.library_verify import verify
from python_update_clanker.update_application_dependencies import snapshot


def selection(parser: argparse.ArgumentParser) -> None:
    """Add the common transient matrix options."""
    parser.add_argument('--environment', action='append', required=True, metavar='PYTHON[:DJANGO]')
    parser.add_argument('--extra', action='append', default=[], help='Include a published extra (repeatable).')


def configure(parser: argparse.ArgumentParser) -> None:
    """Register the library workflow's commands."""
    commands = parser.add_subparsers(dest='operation', required=True)
    selection(commands.add_parser('matrix', help='Validate explicit Python and Django pairs.'))
    selection(commands.add_parser('candidates', help='Resolve the lowest direct versions for each environment.'))
    minimums = commands.add_parser('minimums', help='Check common lower bounds for the matrix.')
    selection(minimums)
    minimums.add_argument('--floor', action='append', default=[], metavar='NAME>=VERSION')
    propose = commands.add_parser('propose', help='Preview or approve lower-bound changes.')
    selection(propose)
    propose.add_argument('--floor', action='append', default=[], metavar='NAME>=VERSION')
    propose.add_argument('--notes', action='store_true', help='Fetch public release notes for changed packages.')
    propose.add_argument('--approve', help='Apply the reviewed proposal with this identifier.')
    tests = commands.add_parser('verify', help='Test minimum and latest versions in isolated environments.')
    selection(tests)
    tests.add_argument('--group', action='append', default=[], help='Add a test dependency group.')
    tests.add_argument(
        '--install-project', action='store_true', help='Install the library without changing dependencies.'
    )
    tests.add_argument(
        'test_args', nargs=argparse.REMAINDER, help='Python arguments after --, for example -- -m pytest.'
    )
    commands.add_parser('inspect', help='Read runtime, optional and development requirements.')


def execute(args: argparse.Namespace) -> int:
    """Return machine-readable library evidence and diagnostics."""
    try:
        before = snapshot(optional_lock=True) if args.operation == 'propose' else {}
        project = inspect_library()
        if args.operation == 'inspect':
            result = project.report()
        else:
            rows = matrix(project, args.environment, args.extra)
            if args.operation == 'verify':
                result = verify(project, rows, args.extra, args.group, args.test_args, args.install_project)
            elif args.operation == 'propose':
                result = proposal(before, proposed_floors(rows, args.extra, args.floor), args.approve, args.notes)
            elif args.operation == 'minimums':
                result = proposed_floors(rows, args.extra, args.floor).report()
            elif args.operation == 'candidates':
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
    return int(result.get('status') == 'incomplete')
