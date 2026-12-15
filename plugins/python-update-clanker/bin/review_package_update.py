# /// script
# requires-python = ">=3.10"
# dependencies = ["markdown-it-py", "packaging>=24.2", "tomlkit"]
# ///
"""Review one published upgrade against the current uv project resolution."""

import argparse
from http.client import HTTPException, IncompleteRead
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.error import HTTPError
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen

from markdown_it import MarkdownIt
from packaging.requirements import InvalidRequirement, Requirement
from packaging.specifiers import SpecifierSet
from packaging.utils import (
    InvalidSdistFilename,
    InvalidWheelFilename,
    canonicalize_name,
    parse_sdist_filename,
    parse_wheel_filename,
)
from packaging.version import InvalidVersion, Version
import tomlkit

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


def run_uv(*args):
    return subprocess.run(
        ["uv", *args], capture_output=True, text=True, timeout=180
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
    attempts = 3
    for attempt in range(attempts):
        try:
            with urlopen(request, timeout=20) as response:
                files = json.load(response)["files"]
            break
        except IncompleteRead:
            if attempt == attempts - 1:
                raise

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


def extract_notes(content, name, versions):
    # Markdown tokens exclude version-like body text, block quotes, and code fences.
    tokens = MarkdownIt().parse(content)
    headings = [
        (token.tag, *token.map, "".join(
            child.content for child in tokens[index + 1].children
            if child.type in {"text", "code_inline"}
        ))
        for index, token in enumerate(tokens)
        if token.type == "heading_open" and token.level == 0
    ]
    lines = content.splitlines(keepends=True)
    targets = {version: str(version) for version in versions}
    notes = {key: {"status": "missing"} for key in targets.values()}
    prefix = r"[-_. ]+".join(re.escape(part) for part in name.split("-"))
    title = re.compile(
        rf"(?:{prefix}\s+)?(?:(?:version|release)\s+)?"
        r"(?P<version>\S+?)(?:\s*[-–—:]?\s*\(?\d{4}-\d{2}-\d{2}\)?)?",
        re.IGNORECASE,
    )
    releases = {}
    for index, (_, _, _, heading) in enumerate(headings):
        match = title.fullmatch(heading.strip())
        if match is None:
            continue
        try:
            releases[index] = Version(match["version"])
        except InvalidVersion:
            continue
    for index, version in releases.items():
        if version not in targets:
            continue
        level, _, start, _ = headings[index]
        key = targets[version]
        if notes[key]["status"] != "missing":
            notes[key] = {"status": "suspect", "reason": "Multiple matching release headings."}
            continue
        end = next(
            (
                line for following, (next_level, line, _, _) in enumerate(
                    headings[index + 1:], start=index + 1
                )
                if next_level <= level or following in releases
            ),
            len(lines),
        )
        notes[key] = {"status": "found", "text": "".join(lines[start:end]).strip()}
    return notes


def github_repository(name):
    with urlopen(f"https://pypi.org/pypi/{name}/json", timeout=20) as response:
        info = json.load(response)["info"]
    links = info.get("project_urls") or {}
    source_labels = {"source", "source code", "repository", "code", "github"}
    preferred = [url for label, url in links.items() if label.lower() in source_labels]
    for candidates in (preferred, [info.get("home_page"), *links.values()]):
        repositories = set()
        for url in filter(None, candidates):
            parsed = urlsplit(url)
            path = parsed.path.strip("/").removesuffix(".git")
            if parsed.hostname == "github.com" and re.fullmatch(r"[\w.-]+/[\w.-]+", path):
                repositories.add(path.lower())
        if repositories:
            return next(iter(repositories)) if len(repositories) == 1 else None
    return None


def github_release_notes(repository, version):
    for tag in (f"v{version}", version):
        request = Request(
            f"https://api.github.com/repos/{repository}/releases/tags/{quote(tag, safe='')}",
            headers={"Accept": "application/vnd.github+json"},
        )
        try:
            with urlopen(request, timeout=20) as response:
                release = json.load(response)
        except HTTPError as error:
            if error.code == 404:
                continue
            raise
        return {
            "status": "found", "text": release.get("body") or "", "url": release["html_url"],
        }
    return {"status": "missing", "reason": "GitHub has no release for either version tag."}


def release_notes(name, versions):
    # changelogs uses imp, which was removed in Python 3.12.
    lookup = (
        "import contextlib, json, sys\n"
        "with contextlib.redirect_stdout(sys.stderr):\n"
        "    import changelogs\n"
        "    def raw_content(content, **kwargs):\n"
        "        return {'content': content} if content else {}\n"
        "    result = changelogs.get(sys.argv[1], functions={'parse': raw_content})\n"
        "print(json.dumps(result))"
    )
    try:
        result = json.loads(uv_output(
            "run", "--isolated", "--no-project", "--python", "3.10",
            "--with", "changelogs==0.15.0", "python", "-c", lookup, name,
        ))
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        notes = {
            str(version): {"status": "lookup_failed", "reason": str(error)}
            for version in versions
        }
    else:
        notes = extract_notes(result.get("content", ""), name, versions)

    pending = [version for version, entry in notes.items() if entry["status"] != "found"]
    if not pending:
        return notes
    try:
        repository = github_repository(name)
        if repository is not None:
            for version in pending:
                entry = github_release_notes(repository, version)
                if entry["status"] == "found" or notes[version]["status"] == "missing":
                    notes[version] = entry
    except (ValueError, OSError, HTTPException, KeyError) as error:
        for version in pending:
            if notes[version]["status"] != "found":
                notes[version] = {"status": "lookup_failed", "reason": f"GitHub fallback: {error}"}
    return notes


def probe_environment(python):
    result = subprocess.run(
        [python, "-c", ENVIRONMENT_PROBE],
        check=True, capture_output=True, text=True, timeout=20,
    )
    return json.loads(result.stdout)


def failed_resolution(resolved, relaxed):
    reason = resolved.stderr.strip()
    status = "cannot_install" if "No solution found" in reason else "unverified"
    return {"status": status, "reason": reason, "relaxed_requirements": relaxed}


def successful_resolution(changes, relaxed):
    return {
        "status": "compatible_with_companion_changes" if changes else "compatible",
        "companion_changes": changes,
        "relaxed_requirements": relaxed,
    }


def relax_target(project, name, version):
    metadata = project.get("project", {})
    uv = project.get("tool", {}).get("uv", {})
    declarations = [
        metadata.get("dependencies", []),
        *metadata.get("optional-dependencies", {}).values(),
        *project.get("dependency-groups", {}).values(),
        uv.get("constraint-dependencies", []),
    ]
    relaxed = set()
    for requirements in declarations:
        for index, value in enumerate(requirements):
            if not isinstance(value, str):
                continue  # Dependency group includes are tables.
            requirement = Requirement(value)
            if (
                canonicalize_name(requirement.name) == name
                and requirement.specifier
                and not requirement.specifier.contains(version, prereleases=True)
            ):
                requirement.specifier = SpecifierSet()
                requirements[index] = str(requirement)
                relaxed.add(value)
    return sorted(relaxed)


def check_candidate(name, version, python, explicit):
    args = (
        "lock", "--dry-run", "--upgrade-package", f"{name}=={version}",
        "--python", python, "--no-python-downloads", "--color", "never",
    )
    relaxed = []
    root = Path.cwd()
    if explicit:
        project = tomlkit.parse((root / "pyproject.toml").read_text(encoding="utf-8"))
        relaxed = relax_target(project, name, version)
    if relaxed:
        # Give uv the original lock preferences and project files with only the target bounds relaxed.
        with TemporaryDirectory(prefix="package-review-") as directory:
            shadow = Path(directory)
            for entry in root.iterdir():
                if entry.name not in {"pyproject.toml", "uv.lock", ".venv", ".git"}:
                    (shadow / entry.name).symlink_to(entry, target_is_directory=entry.is_dir())
            (shadow / "pyproject.toml").write_text(tomlkit.dumps(project), encoding="utf-8")
            shutil.copyfile(root / "uv.lock", shadow / "uv.lock")
            resolved = run_uv(*args, "--project", directory)
    else:
        resolved = run_uv(*args)

    if resolved.returncode:
        return failed_resolution(resolved, relaxed)

    changes = []
    for line in resolved.stderr.splitlines():
        match = re.fullmatch(r"(Update|Add|Remove) (\S+) (v.+)", line)
        if match is None:
            continue
        action, package, versions = match.groups()
        if canonicalize_name(package) == name:
            continue
        old, _, new = re.sub(r"\bv(?=\d)", "", versions).partition(" -> ")
        changes.append({
            "package": package,
            "from": old if action != "Add" else None,
            "to": (new if action == "Update" else old) if action != "Remove" else None,
        })
    return successful_resolution(changes, relaxed)


def locked_project(name):
    """Return the version in uv.lock with the interpreter and environment it applies to."""
    if not Path("uv.lock").is_file():
        raise ValueError("uv.lock is missing. Create a current lockfile before reviewing.")
    python = uv_output("python", "find", "--no-python-downloads")
    exported = uv_output(
        "export", "--locked", "--format", "requirements-txt",
        "--no-hashes", "--no-header", "--no-annotate", "--no-emit-project",
    )
    environment = probe_environment(python)
    matches = []
    for line in exported.splitlines():
        requirement = parsed_line(line)
        if requirement and canonicalize_name(requirement.name) == name and (
            requirement.marker is None or requirement.marker.evaluate(environment)
        ):
            matches.append(requirement)
    versions = {
        spec.version
        for requirement in matches
        for spec in requirement.specifier
        if spec.operator == "=="
    }
    if len(versions) != 1 or any(requirement.url for requirement in matches):
        raise ValueError(f"No unique registry version of {name} is locked for this environment.")
    return Version(versions.pop()), python, environment


def review(name, target=None):
    installed, python, environment = locked_project(name)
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

    for version in candidates:
        compatibility = check_candidate(name, version, python, explicit=target is not None)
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
    except (ValueError, OSError, HTTPException, subprocess.SubprocessError) as error:
        print(json.dumps({"status": "unverified", "reason": str(error)}))
        return 1
    print(json.dumps(report, indent=2))
    return int(report.get("status") == "invalid_target")


if __name__ == "__main__":
    sys.exit(main())
