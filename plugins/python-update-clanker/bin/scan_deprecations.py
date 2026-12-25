#!/usr/bin/env python3
"""Capture warnings inside a serial Python test process and render a report."""

from __future__ import annotations

import argparse
import json
import os
import runpy
import sys
import traceback
import unittest
import warnings
from pathlib import Path
from typing import TextIO, TypedDict


class WarningGroup(TypedDict):
    count: int
    sites: set[tuple[str, int]]
    tests: set[str]
    unresolved: int


def record(args: argparse.Namespace) -> None:
    """Run a test command and record each deprecation with its call stack."""
    command = args.command
    if not command or command == ['-m']:
        raise SystemExit('Supply a Python script or -m module after --.')
    module = command[0] == '-m'
    entry_args = command[2:] if module else command[1:]
    for index, option in enumerate(entry_args):
        if option.partition('=')[0] == '--parallel' and option != '--parallel=1':
            if option != '--parallel' or entry_args[index + 1 : index + 2] != ['1']:
                raise SystemExit('Use a documented serial test command.')

    output = args.output_dir.resolve()
    output.mkdir()
    root = args.project_root.resolve()
    recorder = Path(__file__).resolve()
    current_test = None
    original_run = unittest.TestCase.run
    original_showwarning = warnings.showwarning

    def track_test(self: unittest.TestCase, result: unittest.TestResult | None = None) -> unittest.TestResult | None:
        nonlocal current_test
        previous = current_test
        current_test = self.id()
        try:
            return original_run(self, result)
        finally:
            current_test = previous

    with (output / 'warnings.jsonl').open('x', encoding='utf-8', buffering=1) as stream:

        def capture(
            message: Warning | str,
            category: type[Warning],
            filename: str,
            lineno: int,
            file: TextIO | None = None,
            line: str | None = None,
        ) -> None:
            if not issubclass(category, (DeprecationWarning, PendingDeprecationWarning)):
                original_showwarning(message, category, filename, lineno, file, line)
                return
            stack = traceback.extract_stack()[:-1]
            site = None
            for frame in reversed(stack):
                if frame.filename.startswith('<'):
                    continue
                path = Path(os.path.abspath(frame.filename))
                if path == recorder or {'site-packages', 'dist-packages'}.intersection(path.parts):
                    continue
                if path.is_relative_to(root):
                    site = [path.relative_to(root).as_posix(), frame.lineno]
                    break
            pytest_test = os.environ.get('PYTEST_CURRENT_TEST', '').rpartition(' (')[0]
            stream.write(
                json.dumps(
                    {
                        'category': category.__name__,
                        'message': str(message),
                        'reported': [filename, lineno],
                        'site': site,
                        'test': pytest_test or current_test,
                        'stack': [[frame.filename, frame.lineno, frame.name] for frame in stack],
                    }
                )
                + '\n'
            )

        unittest.TestCase.run = track_test  # type: ignore[method-assign]
        with warnings.catch_warnings():
            warnings.showwarning = capture
            warnings.simplefilter('always', DeprecationWarning)
            warnings.simplefilter('always', PendingDeprecationWarning)
            # unittest applies its own default filter unless warning options
            # were supplied. Keep the explicit capture filters above in force.
            sys.warnoptions.append('always::DeprecationWarning')
            sys.argv = command[1:] if module else command
            try:
                if module:
                    sys.path[0] = os.getcwd()
                    runpy.run_module(command[1], run_name='__main__', alter_sys=True)
                else:
                    sys.path[0] = str(Path(command[0]).resolve().parent)
                    runpy.run_path(command[0], run_name='__main__')
            except SystemExit as error:
                if error.code not in (0, None):
                    raise
            finally:
                sys.warnoptions.pop()
                unittest.TestCase.run = original_run  # type: ignore[method-assign]
    (output / 'complete').touch()


def report(args: argparse.Namespace) -> None:
    """Group captured warnings by category and message in a Markdown report."""
    if not (args.output_dir / 'complete').is_file():
        raise SystemExit('No completed scan. The full serial suite must pass before reporting.')
    groups: dict[tuple[str, str], WarningGroup] = {}
    with (args.output_dir / 'warnings.jsonl').open(encoding='utf-8') as stream:
        for line in stream:
            occurrence = json.loads(line)
            key = occurrence['category'], ' '.join(occurrence['message'].split())
            group = groups.setdefault(key, {'count': 0, 'sites': set(), 'tests': set(), 'unresolved': 0})
            group['count'] += 1
            if occurrence['site']:
                group['sites'].add(tuple(occurrence['site']))
            else:
                group['unresolved'] += 1
            if occurrence['test'] and len(group['tests']) < 3:
                group['tests'].add(occurrence['test'])

    lines = [
        '# Deprecation report',
        '',
        'Report generated with [python-update-clanker](https://github.com/richardbarran/python-update-clanker)',
        '',
        f'Revision: {args.revision}',
        '',
        'Serial test command:',
        '',
        '    ' + args.test_command.replace('\n', '\n    '),
        '',
    ]
    if not groups:
        lines.extend(['No deprecation warnings captured.', ''])
    for index, ((category, message), group) in enumerate(sorted(groups.items()), 1):
        lines.extend([f'## {index}. {category}', '', '    ' + message, '', f'Occurrences: {group["count"]}', ''])
        for path, line in sorted(group['sites']):
            lines.append(f'- `{path}:{line}`')
        if group['unresolved']:
            lines.append(f'- {group["unresolved"]} occurrence(s) need manual tracing.')
        for test in sorted(group['tests']):
            lines.append(f'- Example test: `{test}`')
        lines.append('')
    with args.output.open('x', encoding='utf-8') as stream:
        stream.write('\n'.join(lines))


def main() -> None:
    """Dispatch the recording or reporting command."""
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest='mode', required=True)
    capture = modes.add_parser('record')
    capture.add_argument('--output-dir', required=True, type=Path)
    capture.add_argument('--project-root', default=Path.cwd(), type=Path)
    capture.add_argument('command', nargs=argparse.REMAINDER)
    render = modes.add_parser('report')
    render.add_argument('--output-dir', required=True, type=Path)
    render.add_argument('--output', required=True, type=Path)
    render.add_argument('--revision', required=True)
    render.add_argument('--test-command', required=True)
    args = parser.parse_args()
    if args.mode == 'record':
        if args.command[:1] == ['--']:
            args.command.pop(0)
        record(args)
    else:
        report(args)


if __name__ == '__main__':
    main()
