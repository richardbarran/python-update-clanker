"""Run an upstream upgrade tool against selected files in a Git checkout."""

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory


def git(*args, cwd=None):
    return subprocess.check_output(["git", *args], cwd=cwd)


def run(tool):
    parser = argparse.ArgumentParser()
    parser.add_argument("target", help="Minimum supported major.minor version")
    parser.add_argument("--tool-version", help="Exact upstream tool version")
    parser.add_argument("--include", action="append", default=[], metavar="PATHSPEC")
    parser.add_argument("--exclude", action="append", default=[], metavar="GLOB")
    parser.add_argument("--include-migrations", action="store_true")
    parser.add_argument("--list-files", action="store_true")
    parser.add_argument("--tool-option", action="append", default=[], metavar="OPTION")
    args = parser.parse_args()
    if not re.fullmatch(r"[0-9]+\.[0-9]+", args.target):
        parser.error("target must be a major.minor version, such as 3.10 or 4.2")
    if args.tool_version and not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9.+!_-]*", args.tool_version):
        parser.error("--tool-version requires an exact version")
    if any(not option.startswith("--") or option == "--" for option in args.tool_option):
        parser.error("pass tool options as --tool-option=--option")

    root = Path(os.fsdecode(git("rev-parse", "--show-toplevel").removesuffix(b"\n")))
    if git("status", "--porcelain=v1", "--untracked-files=all", cwd=root):
        sys.exit("The target checkout has local changes. Inspect git status before retrying.")

    excludes = [f":(top,exclude,glob){pattern}" for pattern in args.exclude]
    if not args.include_migrations:
        excludes.append(":(top,exclude,glob)**/migrations/**")
    tracked = git("ls-files", "-z", "--", *args.include, *excludes, cwd=root)
    paths = [
        path for path in dict.fromkeys(os.fsdecode(tracked).split("\0"))
        if path.endswith(".py") and (root / path).is_file() and not (root / path).is_symlink()
    ]
    if args.list_files:
        print(json.dumps(paths, indent=2))
        return
    if not paths:
        print("No tracked Python files matched the scope.")
        return

    pipx = shutil.which("pipx")
    if not pipx:
        sys.exit("Install pipx and make it available on PATH.")
    spec = f"{tool}=={args.tool_version}" if args.tool_version else tool
    with TemporaryDirectory(prefix="python-upgrade-") as directory:
        base = Path(directory)
        env = dict(os.environ, PIPX_HOME=str(base / "pipx"), PIPX_BIN_DIR=str(base / "bin"),
                   PIPX_MAN_DIR=str(base / "man"))
        subprocess.run([pipx, "install", spec], cwd=base, env=env, check=True)
        installed = subprocess.check_output([pipx, "list", "--json"], cwd=base, env=env)
        version = json.loads(installed)["venvs"][tool]["metadata"]["main_package"]["package_version"]
        print(f"{tool} {version}, target {args.target}, {len(paths)} files", flush=True)

        target_options = (
            ["--target-version", args.target] if tool == "django-upgrade"
            else [f"--py{args.target.replace('.', '')}-plus"]
        )
        command = [
            str(base / "bin" / tool), "--exit-zero-even-if-changed",
            *target_options, *args.tool_option, "--",
        ]
        batch = []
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


def main(tool):
    try:
        run(tool)
    except subprocess.CalledProcessError as error:
        sys.exit(f"{Path(error.cmd[0]).name} exited with status {error.returncode}. Inspect any changes before retrying.")
