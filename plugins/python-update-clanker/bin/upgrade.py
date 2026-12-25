"""Run an upstream upgrade tool against selected files in a Git checkout."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Iterable, Sequence
from pathlib import Path
from tempfile import TemporaryDirectory


def git(*args: str, cwd: Path | None = None) -> bytes:
    """Return raw Git output to preserve paths and NUL separators."""
    return subprocess.check_output(['git', *args], cwd=cwd)


def apply(command: Sequence[str], paths: Iterable[str], root: Path | None) -> None:
    """Run a rewrite in batches small enough for the command line."""
    batch: list[str] = []
    size = 0
    for path in paths:
        path_size = len(os.fsencode(path)) + 9
        if size + path_size > 32_768 and batch:
            subprocess.run([*command, *batch], cwd=root, check=True)
            batch = []
            size = 0
        batch.append(path)
        size += path_size
    subprocess.run([*command, *batch], cwd=root, check=True)


def run(tool: str) -> None:
    """Validate the requested scope and run the selected upgrade tool."""
    parser = argparse.ArgumentParser()
    parser.add_argument('target', nargs='?', help='Minimum supported major.minor version')
    parser.add_argument('--tool-version', help='Exact upstream tool version')
    parser.add_argument('--include', action='append', default=[], metavar='PATHSPEC')
    parser.add_argument('--exclude', action='append', default=[], metavar='GLOB')
    parser.add_argument('--include-migrations', action='store_true')
    parser.add_argument('--list-files', action='store_true')
    parser.add_argument('--tool-option', action='append', default=[], metavar='OPTION')
    if tool == 'django-upgrade':
        modes = parser.add_mutually_exclusive_group()
        modes.add_argument('--list-fixers', action='store_true')
        modes.add_argument('--only', metavar='FIXER', help='Run one fixer')
        modes.add_argument(
            '--each-fixer', action='store_true', help='Run fixers individually, stopping when files change'
        )
        parser.add_argument(
            '--start-after', metavar='FIXER', help='Resume --each-fixer after a reviewed and committed fixer'
        )
    else:
        parser.set_defaults(list_fixers=False, only=None, each_fixer=False, start_after=None)
    args = parser.parse_args()
    if not args.list_fixers and not args.target:
        parser.error('target is required unless --list-fixers is used')
    if args.target and not re.fullmatch(r'[0-9]+\.[0-9]+', args.target):
        parser.error('target must be a major.minor version, such as 3.10 or 4.2')
    if args.list_fixers and (args.target or args.list_files or args.include or args.exclude or args.include_migrations):
        parser.error('--list-fixers cannot be combined with a target or file scope options')
    if args.start_after is not None and not args.each_fixer:
        parser.error('--start-after requires --each-fixer')
    if args.start_after is not None and not args.tool_version:
        parser.error('--start-after requires --tool-version to preserve the fixer sequence')
    if (args.each_fixer or args.list_fixers) and args.tool_option:
        parser.error('--tool-option cannot be combined with --each-fixer or --list-fixers')
    if args.tool_version and not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9.+!_-]*', args.tool_version):
        parser.error('--tool-version requires an exact version')
    if any(not option.startswith('--') or option == '--' for option in args.tool_option):
        parser.error('pass tool options as --tool-option=--option')

    if args.only == '' or args.start_after == '':
        parser.error('fixer names must be nonempty')
    if args.only is not None and any(
        selector.startswith(option.split('=', 1)[0]) for option in args.tool_option for selector in ('--only', '--skip')
    ):
        parser.error('--only cannot be combined with upstream fixer selection options')

    if args.list_fixers:
        root = None
    else:
        root = Path(os.fsdecode(git('rev-parse', '--show-toplevel').removesuffix(b'\n')))
        if git('status', '--porcelain=v1', '--untracked-files=all', cwd=root):
            sys.exit('The target checkout has local changes. Inspect git status before retrying.')

        excludes = [f':(top,exclude,glob){pattern}' for pattern in args.exclude]
        if not args.include_migrations:
            excludes.append(':(top,exclude,glob)**/migrations/**')
        tracked = git('ls-files', '-v', '-z', '--', *args.include, *excludes, cwd=root)
        paths = {}
        for entry in os.fsdecode(tracked).split('\0'):
            flag, path = entry[:1], entry[2:]
            if path.endswith('.py') and (root / path).is_file() and not (root / path).is_symlink():
                paths[path] = flag
        if args.list_files:
            print(json.dumps(list(paths), indent=2))
            return
        if not paths:
            print('No tracked Python files matched the scope.')
            return

        hidden = [path for path, flag in paths.items() if flag.islower() or flag == 'S']
        if hidden:
            sys.exit(
                'Git may hide changes to these selected paths (assume-unchanged or skip-worktree): '
                + json.dumps(hidden)
            )

    pipx = shutil.which('pipx')
    if not pipx:
        sys.exit('Install pipx and make it available on PATH.')
    spec = f'{tool}=={args.tool_version}' if args.tool_version else tool
    with TemporaryDirectory(prefix='python-upgrade-') as directory:
        base = Path(directory)
        env = dict(
            os.environ, PIPX_HOME=str(base / 'pipx'), PIPX_BIN_DIR=str(base / 'bin'), PIPX_MAN_DIR=str(base / 'man')
        )
        subprocess.run([pipx, 'install', spec], cwd=base, env=env, check=True)
        installed = subprocess.check_output([pipx, 'list', '--json'], cwd=base, env=env)
        version = json.loads(installed)['venvs'][tool]['metadata']['main_package']['package_version']
        executable = str(base / 'bin' / tool)
        if args.list_fixers or args.only or args.each_fixer:
            fixers = subprocess.check_output([executable, '--list-fixers'], cwd=root, text=True).splitlines()
            if args.list_fixers:
                print('\n'.join(fixers))
                return
            for fixer in (args.only, args.start_after):
                if fixer and fixer not in fixers:
                    parser.error(f'unknown fixer: {fixer}')
        print(f'{tool} {version}, target {args.target}, {len(paths)} files', flush=True)

        target_options = (
            ['--target-version', args.target]
            if tool == 'django-upgrade'
            else [f'--py{args.target.replace(".", "")}-plus']
        )
        command = [executable, '--exit-zero-even-if-changed', *target_options, *args.tool_option]
        if args.each_fixer:
            if args.start_after:
                # Earlier fixers can become applicable after a later rewrite.
                cursor = fixers.index(args.start_after) + 1
                fixers = fixers[cursor:] + fixers[:cursor]
            for fixer in fixers:
                apply([*command, '--only', fixer, '--'], paths, root)
                if git('status', '--porcelain=v1', '--untracked-files=all', cwd=root):
                    print(f'{fixer}: files changed. Stop for review and validation.', flush=True)
                    print(
                        'After committing, resume with the same target and scope plus '
                        f'--each-fixer --start-after {fixer} --tool-version {version}.',
                        flush=True,
                    )
                    return
                print(f'{fixer}: no changes', flush=True)
            print('A full pass completed without changes.', flush=True)
        else:
            selection = ['--only', args.only] if args.only else []
            apply([*command, *selection, '--'], paths, root)


def main(tool: str) -> None:
    """Run an upgrade and report subprocess failures to the caller."""
    try:
        run(tool)
    except subprocess.CalledProcessError as error:
        sys.exit(
            f'{Path(error.cmd[0]).name} exited with status {error.returncode}. Inspect any changes before retrying.'
        )
