# /// script
# requires-python = ">=3.10,<3.12"
# dependencies = ["changelogs==0.15.0", "packaging>=24.2", "tomli; python_version < '3.11'"]
# ///
"""Review one published upgrade against the current uv project resolution."""

import argparse
import contextlib
import json
from pathlib import Path
import subprocess
import sys
from urllib.request import Request, urlopen

from packaging.requirements import InvalidRequirement, Requirement
from packaging.utils import (
    InvalidSdistFilename,
    InvalidWheelFilename,
    canonicalize_name,
    parse_sdist_filename,
    parse_wheel_filename,
)
from packaging.version import InvalidVersion, Version

if sys.version_info >= (3, 11):
    import tomllib
else:
    import tomli as tomllib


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


def run_uv(*args, input_text=None):
    return subprocess.run(
        ["uv", *args], input=input_text, capture_output=True, text=True, timeout=180
    )


def uv_output(*args):
    result = run_uv(*args)
    if result.returncode:
        raise ValueError(result.stderr.strip())
    return result.stdout.strip()


def parsed_line(line):
    try:
        return Requirement(line)
    except InvalidRequirement:
        return None  # uv also emits editable paths and index directives.


def published_releases(name):
    request = Request(
        f"https://pypi.org/simple/{name}/",
        headers={"Accept": "application/vnd.pypi.simple.v1+json"},
    )
    with urlopen(request, timeout=20) as response:
        files = json.load(response)["files"]

    versions = set()
    for file in files:
        if file["yanked"]:
            continue
        filename = file["filename"]
        try:
            if filename.endswith(".whl"):
                distribution, version, _, _ = parse_wheel_filename(filename)
            elif filename.endswith((".tar.gz", ".zip")):
                distribution, version = parse_sdist_filename(filename)
            else:
                continue
        except (InvalidSdistFilename, InvalidWheelFilename):
            continue
        # A legacy suffix may parse as a version while changing the distribution name.
        if distribution != name:
            continue
        versions.add(version)
    return versions


def target_version(value):
    if value == "next":
        return value
    try:
        return Version(value)
    except InvalidVersion as error:
        raise argparse.ArgumentTypeError("expected 'next' or a PEP 440 version") from error


def extract_notes(entries, version):
    for heading, notes in entries.items():
        try:
            if Version(heading) == version:
                return {"status": "found", "text": notes}
        except InvalidVersion:
            continue
    return {"status": "missing"}


def release_notes(name, versions):
    # The discovery library is best effort. Preserve a usable result on lookup failure.
    try:
        with contextlib.redirect_stdout(sys.stderr):
            import changelogs

            entries = changelogs.get(name)
    except Exception as error:
        return {
            str(version): {"status": "lookup_failed", "reason": str(error)}
            for version in versions
        }
    return {str(version): extract_notes(entries, version) for version in versions}


def default_groups(project):
    groups = project.get("tool", {}).get("uv", {}).get("default-groups", ["dev"])
    declared = project.get("dependency-groups", {})
    if groups == "all":
        return list(declared)
    return [group for group in groups if group in declared]


def requirements_with_candidate(lines, matches, version):
    for line in lines:
        if line in matches:
            requirement = matches[line]
            extras = f"[{','.join(sorted(requirement.extras))}]" if requirement.extras else ""
            marker = f" ; {requirement.marker}" if requirement.marker else ""
            yield f"{requirement.name}{extras}=={version}{marker}"
        else:
            yield line


def active_names(text, environment):
    return {
        canonicalize_name(req.name)
        for line in text.splitlines()
        if (req := parsed_line(line))
        and (req.marker is None or req.marker.evaluate(environment))
    }


def check_candidate(version, lines, matches, python, compile_args, environment, locked_names):
    requirements = "\n".join(requirements_with_candidate(lines, matches, version)) + "\n"
    resolved = run_uv(
        "pip", "compile", "-", *compile_args, "--python", python, "--no-python-downloads",
        "--no-header", "--no-annotate", input_text=requirements,
    )
    if resolved.returncode:
        reason = resolved.stderr.strip()
        status = "cannot_install" if "No solution found" in reason else "unverified"
        return {"status": status, "reason": reason}
    return {
        "status": "compatible",
        "new_dependencies": sorted(active_names(resolved.stdout, environment) - locked_names),
    }


def review(name, target=None):
    if not Path("uv.lock").is_file():
        raise ValueError("uv.lock is missing. Create a current lockfile before reviewing.")
    python = uv_output("python", "find", "--no-python-downloads")
    exported = uv_output(
        "export", "--locked", "--format", "requirements-txt",
        "--no-hashes", "--no-header", "--no-annotate",
    )
    lines = exported.splitlines()
    result = subprocess.run(
        [python, "-c", ENVIRONMENT_PROBE],
        check=True, capture_output=True, text=True, timeout=20,
    )
    environment = json.loads(result.stdout)
    matches = {}
    for line in lines:
        requirement = parsed_line(line)
        if requirement and canonicalize_name(requirement.name) == name and (
            requirement.marker is None or requirement.marker.evaluate(environment)
        ):
            matches[line] = requirement
    versions = {
        spec.version
        for requirement in matches.values()
        for spec in requirement.specifier
        if spec.operator == "=="
    }
    if len(versions) != 1 or any(requirement.url for requirement in matches.values()):
        raise ValueError(f"No unique registry version of {name} is locked for this environment.")
    installed = Version(versions.pop())
    report = {
        "package": name,
        "locked_version": str(installed),
        "python": environment["python_full_version"],
        "platform": environment["sys_platform"],
        "releases": {},
    }
    published = published_releases(name)
    stable = sorted(
        version for version in published
        if version > installed and not (version.is_prerelease or version.local)
    )
    if isinstance(target, Version):
        if target <= installed or target not in published:
            report["status"] = "invalid_target"
            report["reason"] = (
                f"{target} must be newer than {installed} and have a non-yanked PyPI file."
            )
            return report
        candidates = [target]
    elif not stable:
        report["status"] = "no_next_release" if target == "next" else "no_newer_release"
        return report
    else:
        candidates = stable[:1] if target == "next" else reversed(stable)

    with Path("pyproject.toml").open("rb") as file:
        project = tomllib.load(file)
    project_source = ["pyproject.toml"] if "project" in project else []
    group_args = [arg for group in default_groups(project) for arg in ("--group", group)]
    locked_names = active_names(exported, environment)
    for version in candidates:
        compatibility = check_candidate(
            version, lines, matches, python, project_source + group_args, environment, locked_names
        )
        if target is not None or compatibility["status"] != "cannot_install":
            break
        report.setdefault("skipped", {})[str(version)] = compatibility["reason"]
    else:
        report["status"] = "no_compatible_release"
        return report

    report["target_version"] = str(version)
    relevant = sorted({entry for entry in stable if entry < version} | {version})
    for release, notes in release_notes(name, relevant).items():
        report["releases"][release] = {"changelog": notes}
    report["releases"][str(version)]["compatibility"] = compatibility
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", type=lambda name: canonicalize_name(name, validate=True))
    parser.add_argument(
        "target", nargs="?", type=target_version,
        help="'next', an exact newer version, or omit for the latest compatible release",
    )
    args = parser.parse_args()
    try:
        report = review(args.package, args.target)
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        print(json.dumps({"status": "unverified", "reason": str(error)}))
        return 1
    print(json.dumps(report, indent=2))
    return int(report.get("status") == "invalid_target")


if __name__ == "__main__":
    sys.exit(main())
