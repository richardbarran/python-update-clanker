# /// script
# requires-python = ">=3.10"
# dependencies = ["markdown-it-py", "packaging>=24.2", "tomlkit"]
# ///
"""Review one published upgrade against a uv project or compiled requirements files."""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import zlib
from datetime import datetime, timezone
from http.client import HTTPException, IncompleteRead
from io import BytesIO
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from urllib.error import HTTPError
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen
from zipfile import BadZipFile, ZipFile

import tomlkit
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


# pip-compile leaves these out of its output unless told otherwise.
PIP_TOOLS_OMITS = {'distribute', 'pip', 'setuptools'}

CHANGELOG_FILE = re.compile(
    r'(?:changes|change[-_]?log|history|news|release[-_]?notes)(?:[-_.][\w.-]+)?', re.IGNORECASE
)
CHANGELOG_SUFFIXES = {'', '.markdown', '.md', '.rst', '.txt'}
MAX_SDIST_BYTES = 100 * 1024 * 1024
MAX_CHANGELOG_BYTES = 5 * 1024 * 1024
MAX_TOTAL_CHANGELOG_BYTES = 10 * 1024 * 1024


def run_uv(*args, env=None):
    return subprocess.run(['uv', *args], capture_output=True, text=True, timeout=180, env=env)


def uv_output(*args, env=None):
    result = run_uv(*args, env=env)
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
        f'https://pypi.org/simple/{name}/',
        headers={'Accept': 'application/vnd.pypi.simple.v1+json'},
    )
    attempts = 3
    for attempt in range(attempts):
        try:
            with urlopen(request, timeout=20) as response:
                files = json.load(response)['files']
            break
        except IncompleteRead:
            if attempt == attempts - 1:
                raise

    versions = {}
    for file in files:
        if file['yanked'] is not False:  # Even an empty reason string marks a yanked file.
            continue
        filename = file['filename']
        try:
            if filename.endswith('.whl'):
                distribution, version, _, _ = parse_wheel_filename(filename)
            elif filename.endswith(('.tar.gz', '.zip')):
                distribution, version = parse_sdist_filename(filename)
            else:
                continue
        except (InvalidSdistFilename, InvalidWheelFilename):
            continue
        # A legacy suffix may parse as a version while changing the distribution name.
        if distribution != name:
            continue
        versions.setdefault(version, []).append(file.get('upload-time'))
    return versions


def stable_upgrades(published, installed):
    return sorted(
        version for version in published if version > installed and not (version.is_prerelease or version.local)
    )


def cooldown_hours():
    path = Path('pyproject.toml')
    if not path.is_file():
        return None
    project = tomlkit.parse(path.read_text(encoding='utf-8')).unwrap()
    tools = project.get('tool', {})
    if not isinstance(tools, dict):
        raise ValueError('[tool] must be a table.')
    settings = tools.get('python-update-clanker', {})
    if not isinstance(settings, dict):
        raise ValueError('[tool.python-update-clanker] must be a table.')
    if 'cooldown-hours' not in settings:
        return None
    hours = settings['cooldown-hours']
    if type(hours) is not int or hours <= 0:
        raise ValueError('cooldown-hours must be a positive integer. Omit this setting to disable the cooldown.')
    return hours


class Cooldown:
    """Compare every proposed version against the same instant for this review."""

    def __init__(self, hours):
        self.hours = hours
        self.now = datetime.now(timezone.utc)
        self.releases = {}

    def published(self, name):
        if name not in self.releases:
            self.releases[name] = published_releases(name)
        return self.releases[name]

    def first_upload(self, name, version):
        times = self.published(name).get(version, [])
        uploads = []
        for value in times:
            if isinstance(value, str):
                try:
                    uploaded = datetime.fromisoformat(value.replace('Z', '+00:00'))
                except ValueError:
                    continue
                if uploaded.tzinfo is not None:
                    uploads.append(uploaded)
        if not uploads:
            raise ValueError(f'Cannot verify the PyPI upload time for {name} {version}.')
        return min(uploads), len(uploads) == len(times)

    def reason(self, name, version):
        # One sufficiently old upload proves eligibility even if another lacks a time.
        first, complete = self.first_upload(name, version)
        if (self.now - first).total_seconds() >= self.hours * 3600:
            return None
        if not complete:
            raise ValueError(f'Incomplete PyPI upload times for {name} {version}.')
        return f'{name} {version} is within the {self.hours}-hour cooldown.'

    def companion_reason(self, compatibility):
        results = compatibility.get('requirements', {'project': compatibility})
        for result in results.values():
            for change in result.get('companion_changes', []):
                if change['to'] is None:
                    continue
                name = canonicalize_name(change['package'])
                reason = self.reason(name, Version(change['to']))
                if reason:
                    return reason
        return None


def target_version(value):
    if value in ('bump', 'next-compatible'):
        return value
    try:
        return Version(value)
    except InvalidVersion as error:
        raise argparse.ArgumentTypeError("expected 'bump', 'next-compatible', or a PEP 440 version") from error


def extract_notes(content, name, versions):
    # Markdown tokens exclude version-like body text, block quotes, and code fences.
    tokens = MarkdownIt().parse(content)
    headings = [
        (
            token.tag,
            *token.map,
            ''.join(child.content for child in tokens[index + 1].children if child.type in {'text', 'code_inline'}),
        )
        for index, token in enumerate(tokens)
        if token.type == 'heading_open' and token.level == 0
    ]
    lines = content.splitlines(keepends=True)
    targets = {version: str(version) for version in versions}
    notes = {key: {'status': 'missing'} for key in targets.values()}
    prefix = r'[-_. ]+'.join(re.escape(part) for part in name.split('-'))
    title = re.compile(
        r'(?:(?:changes|changelog)\s+(?:(?:in|for)\s+)?)?'
        rf'(?:{prefix}\s+)?(?:(?:version|release)\s+)?'
        r'(?P<version>\S+?)(?:\s*[-–—:]?\s*\(?'
        r'(?:\d{4}-\d{2}-\d{2}|\d{4}/\d{1,2}/\d{1,2}|\d{1,2}/\d{1,2}/\d{4})\)?)?',
        re.IGNORECASE,
    )
    releases = {}
    for index, (_, _, _, heading) in enumerate(headings):
        match = title.fullmatch(heading.strip())
        if match is None:
            continue
        try:
            releases[index] = Version(match['version'])
        except InvalidVersion:
            continue
    for index, version in releases.items():
        if version not in targets:
            continue
        level, _, start, _ = headings[index]
        key = targets[version]
        if notes[key]['status'] != 'missing':
            notes[key] = {'status': 'suspect', 'reason': 'Multiple matching release headings.'}
            continue
        end = next(
            (
                line
                for following, (next_level, line, _, _) in enumerate(headings[index + 1 :], start=index + 1)
                if next_level <= level or following in releases
            ),
            len(lines),
        )
        # Drop only standalone reStructuredText anchors for the next heading.
        # Keep the current release's named links, including URLs ending in a colon.
        if end < len(lines):
            while end > start and (
                not lines[end - 1].strip() or re.fullmatch(r'\.\. _(?:[^:\n]|:(?!\s))+:\s*', lines[end - 1])
            ):
                end -= 1
        notes[key] = {'status': 'found', 'text': ''.join(lines[start:end]).strip('\r\n')}
    return notes


def github_repository(name):
    with urlopen(f'https://pypi.org/pypi/{name}/json', timeout=20) as response:
        info = json.load(response)['info']
    links = info.get('project_urls') or {}
    source_labels = {'source', 'source code', 'repository', 'code', 'github'}
    preferred = [url for label, url in links.items() if label.lower() in source_labels]
    for candidates in (preferred, [info.get('home_page'), *links.values()]):
        repositories = set()
        for url in filter(None, candidates):
            parsed = urlsplit(url)
            path = parsed.path.strip('/').removesuffix('.git')
            if parsed.hostname == 'github.com' and re.fullmatch(r'[\w.-]+/[\w.-]+', path):
                repositories.add(path.lower())
        if repositories:
            return next(iter(repositories)) if len(repositories) == 1 else None
    return None


def github_rate_limit_reason(error):
    headers = {key.lower(): value for key, value in (error.headers or {}).items()}
    exhausted = headers.get('x-ratelimit-remaining') == '0'
    delay = headers.get('retry-after', '')
    if error.code == 403 and not exhausted and not delay.isdecimal():
        try:
            body = json.loads(error.read(8192))
        except (ValueError, OSError, HTTPException):
            return None
        message = body.get('message') if isinstance(body, dict) else None
        if not isinstance(message, str) or 'rate limit' not in message.lower():
            return None

    reason = 'GitHub API rate limit exceeded.'
    if delay.isdecimal():
        return f'{reason} Retry after {delay} seconds.'
    if exhausted and 'x-ratelimit-reset' in headers:
        try:
            reset = datetime.fromtimestamp(int(headers['x-ratelimit-reset']), timezone.utc)
        except (ValueError, OverflowError, OSError):
            return reason
        return f'{reason} Retry at {reset:%Y-%m-%d %H:%M:%S} UTC.'
    return reason


def github_release_notes(repository, version):
    for tag in (f'v{version}', version):
        request = Request(
            f'https://api.github.com/repos/{repository}/releases/tags/{quote(tag, safe="")}',
            headers={'Accept': 'application/vnd.github+json'},
        )
        try:
            with urlopen(request, timeout=20) as response:
                release = json.load(response)
        except HTTPError as error:
            if error.code == 404:
                continue
            if error.code in (403, 429):
                reason = github_rate_limit_reason(error)
                if reason:
                    raise ValueError(reason) from error
            raise
        return {
            'status': 'found',
            'text': release.get('body') or '',
            'url': release['html_url'],
        }
    return {'status': 'missing', 'reason': 'GitHub has no release for either version tag.'}


def sdist_changelogs(archive, filename):
    """Read changelogs at the root or in a docs directory, without extracting the archive."""

    def is_changelog(path):
        path = PurePosixPath(path)
        directories = path.parts[1:-1]  # The first part is the NAME-VERSION directory.
        return (
            CHANGELOG_FILE.fullmatch(path.name) is not None
            and path.suffix.lower() in CHANGELOG_SUFFIXES
            and (not directories or directories in {('doc',), ('docs',)})
        )

    contents = {}
    remaining = MAX_TOTAL_CHANGELOG_BYTES

    def read_changelog(path, size, stream):
        nonlocal remaining
        limit = min(MAX_CHANGELOG_BYTES, remaining)
        scope = 'combined' if remaining < MAX_CHANGELOG_BYTES else 'individual'
        if size > limit:
            raise ValueError(f'{path} exceeds the {scope} changelog size limit.')
        data = stream.read(limit + 1)
        if len(data) > limit:
            raise ValueError(f'{path} exceeds the {scope} changelog size limit.')
        remaining -= len(data)
        contents[path] = data.decode('utf-8', errors='replace')

    if filename.endswith('.zip'):
        with ZipFile(BytesIO(archive)) as source:
            for member in source.infolist():
                if not member.is_dir() and is_changelog(member.filename):
                    with source.open(member) as stream:
                        read_changelog(member.filename, member.file_size, stream)
    else:
        with tarfile.open(fileobj=BytesIO(archive)) as source:
            for member in source:
                if member.isfile() and is_changelog(member.name):
                    with source.extractfile(member) as stream:
                        read_changelog(member.name, member.size, stream)
    return {path: contents[path] for path in sorted(contents, key=lambda path: (path.count('/'), path))}


def sdist_release_notes(name, target, versions):
    """Look for every version in the changelogs that the target's source archive ships."""

    def missing(reason):
        return {str(version): {'status': 'missing', 'reason': reason} for version in versions}

    with urlopen(f'https://pypi.org/pypi/{name}/{target}/json', timeout=20) as response:
        files = json.load(response)['urls']
    sdist = next((file for file in files if file['packagetype'] == 'sdist'), None)
    if sdist is None:
        return missing(f'PyPI has no source archive for {target}.')
    if sdist['size'] > MAX_SDIST_BYTES:
        return missing(f'The {target} source archive is too large to search.')
    with urlopen(sdist['url'], timeout=60) as response:
        archive = response.read(MAX_SDIST_BYTES + 1)
    if len(archive) > MAX_SDIST_BYTES:
        return missing(f'The {target} source archive is too large to search.')
    changelogs = sdist_changelogs(archive, sdist['filename'])
    if not changelogs:
        return missing(f'The {target} source archive has no changelog file.')

    notes = missing(f'No heading matches this version in {", ".join(changelogs)} from the source archive.')
    for path, content in changelogs.items():
        for version, entry in extract_notes(content, name, versions).items():
            if entry['status'] != 'missing':
                entry |= {'file': path, 'url': f'https://pypi.org/project/{name}/{target}/#files'}
                notes[version] = better_notes(notes[version], entry)
    return notes


def better_notes(current, new):
    """Prefer the more useful entry, and keep both reasons when neither source had notes."""
    ranks = ['missing', 'lookup_failed', 'suspect', 'found']
    best = max(current, new, key=lambda entry: ranks.index(entry['status']))
    if best['status'] in {'missing', 'lookup_failed'}:
        return best | {'reason': f'{current["reason"]} {new["reason"]}'}
    return best


def linked_notes(documents, name, versions):
    reason = (
        'No heading matches this version in the linked changelog.'
        if documents
        else "No changelog was found through the project's links."
    )
    notes = {str(version): {'status': 'missing', 'reason': reason} for version in versions}
    for document in documents:
        url = document.get('url')
        try:
            parsed = urlsplit(url or '')
            valid_url = parsed.scheme in {'http', 'https'} and parsed.hostname and not parsed.username
        except ValueError:
            valid_url = False
        for version, entry in extract_notes(document['content'], name, versions).items():
            current = notes[version]
            if entry['status'] == 'missing' or current['status'] == 'suspect':
                continue
            if entry['status'] == 'found' and valid_url:
                entry['url'] = url
            if current['status'] == entry['status'] == 'found':
                if current['text'] != entry['text']:
                    notes[version] = {'status': 'suspect', 'reason': 'Conflicting linked changelog entries.'}
                    continue
                if 'url' in current:
                    continue
            notes[version] = entry
    return notes


def release_notes(name, versions):
    # If we hit GitHub rate limits, consider setting CHANGELOGS_GITHUB_API_TOKEN
    # for the changelogs library. Our direct GitHub fallback remains unauthenticated.
    # changelogs uses imp, which was removed in Python 3.12.
    try:
        result = json.loads(
            uv_output(
                'run',
                '--isolated',
                '--no-project',
                '--python',
                '3.10',
                '--with',
                'changelogs==0.15.0',
                'python',
                str(Path(__file__).with_name('changelog_documents.py')),
                name,
            )
        )
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        notes = {str(version): {'status': 'lookup_failed', 'reason': str(error)} for version in versions}
    else:
        notes = linked_notes(result.get('documents', []), name, versions)

    def pending():
        return [version for version in versions if notes[str(version)]['status'] != 'found']

    def merge(entries):
        for version, entry in entries.items():
            notes[version] = better_notes(notes[version], entry)

    def merge_failure(source, error):
        merge({str(version): {'status': 'lookup_failed', 'reason': f'{source}: {error}'} for version in pending()})

    if pending():
        try:
            repository = github_repository(name)
            for version in pending():
                merge(
                    {
                        str(version): (
                            github_release_notes(repository, str(version))
                            if repository
                            else {
                                'status': 'missing',
                                'reason': 'PyPI metadata does not link to a single GitHub repository.',
                            }
                        )
                    }
                )
        except (ValueError, OSError, HTTPException, KeyError) as error:
            merge_failure('GitHub fallback', error)
    if pending():
        try:
            merge(sdist_release_notes(name, max(versions), pending()))
        except (
            ValueError,
            OSError,
            HTTPException,
            KeyError,
            tarfile.TarError,
            BadZipFile,
            EOFError,
            zlib.error,
        ) as error:
            merge_failure('Source archive fallback', error)
    return notes


def probe_environment(python):
    result = subprocess.run(
        [python, '-c', ENVIRONMENT_PROBE],
        check=True,
        capture_output=True,
        text=True,
        timeout=20,
    )
    return json.loads(result.stdout)


def failed_resolution(resolved, relaxed):
    reason = resolved.stderr.strip()
    status = 'cannot_install' if 'No solution found' in reason else 'unverified'
    return {'status': status, 'reason': reason, 'relaxed_requirements': relaxed}


def successful_resolution(changes, relaxed):
    return {
        'status': 'compatible_with_companion_changes' if changes else 'compatible',
        'companion_changes': changes,
        'relaxed_requirements': relaxed,
    }


def relax_target(project, name, version):
    metadata = project.get('project', {})
    uv = project.get('tool', {}).get('uv', {})
    declarations = [
        metadata.get('dependencies', []),
        *metadata.get('optional-dependencies', {}).values(),
        *project.get('dependency-groups', {}).values(),
        uv.get('constraint-dependencies', []),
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
        'lock',
        '--dry-run',
        '--upgrade-package',
        f'{name}=={version}',
        '--python',
        python,
        '--no-python-downloads',
        '--color',
        'never',
    )
    relaxed = []
    root = Path.cwd()
    if explicit:
        project = tomlkit.parse((root / 'pyproject.toml').read_text(encoding='utf-8'))
        relaxed = relax_target(project, name, version)
    if relaxed:
        # Give uv the original lock preferences and project files with only the target bounds relaxed.
        with TemporaryDirectory(prefix='package-review-') as directory:
            shadow = Path(directory)
            for entry in root.iterdir():
                if entry.name not in {'pyproject.toml', 'uv.lock', '.venv', '.git'}:
                    (shadow / entry.name).symlink_to(entry, target_is_directory=entry.is_dir())
            (shadow / 'pyproject.toml').write_text(tomlkit.dumps(project), encoding='utf-8')
            shutil.copyfile(root / 'uv.lock', shadow / 'uv.lock')
            resolved = run_uv(*args, '--project', directory)
    else:
        resolved = run_uv(*args)

    if resolved.returncode:
        return failed_resolution(resolved, relaxed)

    changes = []
    for line in resolved.stderr.splitlines():
        match = re.fullmatch(r'(Update|Add|Remove) (\S+) (v.+)', line)
        if match is None:
            continue
        action, package, versions = match.groups()
        if canonicalize_name(package) == name:
            continue
        old, _, new = re.sub(r'\bv(?=\d)', '', versions).partition(' -> ')
        changes.append(
            {
                'package': package,
                'from': old if action != 'Add' else None,
                'to': (new if action == 'Update' else old) if action != 'Remove' else None,
            }
        )
    return successful_resolution(changes, relaxed)


def locked_project(name):
    """Return the version in uv.lock with the interpreter and environment it applies to."""
    if not Path('uv.lock').is_file():
        raise ValueError('uv.lock is missing. Create a current lockfile before reviewing.')
    python = uv_output('python', 'find', '--no-python-downloads')
    try:
        exported = uv_output(
            'export',
            '--locked',
            '--all-groups',
            '--all-extras',
            '--format',
            'requirements-txt',
            '--no-hashes',
            '--no-header',
            '--no-annotate',
            '--no-emit-project',
        )
    except ValueError as error:
        raise ValueError(
            f'uv could not export the locked dependencies across all groups and extras: {error}'
        ) from error
    environment = probe_environment(python)
    matches = []
    for line in exported.splitlines():
        requirement = parsed_line(line)
        if (
            requirement
            and canonicalize_name(requirement.name) == name
            and (requirement.marker is None or requirement.marker.evaluate(environment))
        ):
            matches.append(requirement)
    versions = {spec.version for requirement in matches for spec in requirement.specifier if spec.operator == '=='}
    if len(versions) != 1 or any(requirement.url for requirement in matches):
        raise ValueError(f'No unique registry version of {name} is locked for this environment.')
    return Version(versions.pop()), python, environment


def without_comment(line):
    return re.sub(r'(^|\s+)#.*', '', line).strip()


def read_pins(path, environment):
    """Map each package in a compiled file to its version, or to its URL."""
    pins = {}
    for line in path.read_text(encoding='utf-8').splitlines():
        # Hash options follow the requirement on continuation lines.
        requirement = parsed_line(without_comment(line).removesuffix('\\').strip())
        if requirement is None or (requirement.marker is not None and not requirement.marker.evaluate(environment)):
            continue
        name = canonicalize_name(requirement.name)
        if requirement.url:
            pins[name] = requirement.url
            continue
        versions = [spec.version for spec in requirement.specifier if spec.operator == '==']
        if len(versions) == 1:
            pins[name] = Version(versions[0])
    return pins


def included_files(path):
    """Return a requirements file and the local files it includes or is constrained by."""
    found = []
    pending = [path]
    while pending:
        current = pending.pop()
        if current in found:
            continue
        found.append(current)
        for line in current.read_text(encoding='utf-8').splitlines():
            match = re.fullmatch(
                r'(?:-r|-c|--requirement|--constraint)(?:\s+|=|(?<=-[rc]))(\S+)',
                without_comment(line),
            )
            if match and '://' not in match[1]:
                pending.append(Path(os.path.normpath(current.parent / match[1])))
    return found


def mirror_project(source, destination, copied):
    """Link a project into a new directory, with real copies of the files to change."""
    for entry in source.iterdir():
        mirrored = destination / entry.name
        if entry in copied:
            shutil.copyfile(entry, mirrored)
        elif any(entry in path.parents for path in copied):
            mirrored.mkdir()
            mirror_project(entry, mirrored, copied)
        elif entry.name not in {'.venv', '.git'}:
            mirrored.symlink_to(entry, target_is_directory=entry.is_dir())


def relax_requirements(path, name, version, explicit):
    """Drop bounds on the package that exclude the version, and return the originals."""
    relaxed = []
    lines = path.read_text(encoding='utf-8').splitlines()
    for index, line in enumerate(lines):
        original = without_comment(line)
        requirement = parsed_line(original)
        if (
            requirement is None
            or canonicalize_name(requirement.name) != name
            or requirement.specifier.contains(version, prereleases=True)
        ):
            continue
        # Pins record the last upgrade. Only an explicit review overrides a range.
        pinned = any(
            spec.operator in {'==', '==='} and not spec.version.endswith('.*') for spec in requirement.specifier
        )
        if explicit or pinned:
            requirement.specifier = SpecifierSet()
            lines[index] = str(requirement)
            relaxed.append(original)
    if relaxed:
        path.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    return relaxed


def requirements_python(locks):
    """Find the interpreter the files were compiled for, ignoring this script's own."""
    versions = set()
    for lock in locks:
        header = re.search(
            r'^# This file is autogenerated by pip-compile with Python (\S+)$',
            lock.read_text(encoding='utf-8'),
            re.MULTILINE,
        )
        if header:
            versions.add(header[1])
    if len(versions) > 1:
        raise ValueError(f'The requirements were compiled for Python {" and ".join(sorted(versions))}.')

    environment = dict(os.environ)
    if Path(environment.get('VIRTUAL_ENV', '')) == Path(sys.prefix):
        del environment['VIRTUAL_ENV']
        environment['PATH'] = os.pathsep.join(
            entry for entry in environment['PATH'].split(os.pathsep) if Path(entry) != Path(sys.executable).parent
        )
    return uv_output(
        'python',
        'find',
        *versions,
        '--no-python-downloads',
        '--python-preference',
        'system',
        env=environment,
    )


class RequirementsProject:
    """Requirements files that are each compiled into a .txt file beside them."""

    def __init__(self, name, inputs):
        self.name = name
        self.root = Path.cwd()
        self.locks = {}
        for value in inputs:
            path = Path(os.path.normpath(self.root / value))
            if path.suffix != '.in' or not path.is_relative_to(self.root):
                raise ValueError(f'{value} must be a .in file inside the current directory.')
            if not path.is_file() or not path.with_suffix('.txt').is_file():
                raise ValueError(f'{value} and its compiled .txt file must both exist.')
            self.locks[path] = path.with_suffix('.txt')

        self.included = {path: included_files(path) for path in self.locks}
        self.files = {file for files in self.included.values() for file in files}
        self.files.update(self.locks.values())
        for file in self.files:
            if not file.is_relative_to(self.root):
                raise ValueError(f'{file} is outside the current directory.')
        self.check_order()

        self.python = requirements_python(self.locks.values())
        self.environment = probe_environment(self.python)
        self.pins = {path: read_pins(lock, self.environment) for path, lock in self.locks.items()}
        self.locked = {path: pins.get(name) for path, pins in self.pins.items()}
        if not any(self.locked.values()):
            raise ValueError(f'{name} is not pinned in any of the requirements files.')
        if any(isinstance(version, str) for version in self.locked.values()):
            raise ValueError(f'{name} is installed from a URL, not from PyPI.')
        self.check_locks()

    def label(self, path):
        return path.relative_to(self.root).as_posix()

    def check_order(self):
        compiled = set()
        for path, lock in self.locks.items():
            for other, other_lock in self.locks.items():
                if other_lock in self.included[path] and other_lock not in compiled:
                    raise ValueError(f'List {self.label(other)} before {self.label(path)}, which uses its output.')
            compiled.add(lock)

    def compile(self, shadow, path, *args):
        source = path.relative_to(self.root)
        resolved = run_uv(
            '--directory',
            str(shadow),
            'pip',
            'compile',
            source.as_posix(),
            '--output-file',
            source.with_suffix('.txt').as_posix(),
            '--python',
            self.python,
            '--no-python-downloads',
            '--no-strip-extras',
            '--quiet',
            '--color',
            'never',
            *args,
        )
        if resolved.returncode:
            return resolved, None
        pins = read_pins(shadow / source.with_suffix('.txt'), self.environment)
        for omitted in PIP_TOOLS_OMITS - self.pins[path].keys():
            pins.pop(omitted, None)
        return resolved, pins

    def check_locks(self):
        with TemporaryDirectory(prefix='package-review-') as directory:
            shadow = Path(directory).resolve()
            mirror_project(self.root, shadow, self.files)
            for path, lock in self.locks.items():
                resolved, pins = self.compile(shadow, path)
                if pins is None:
                    raise ValueError(f'{self.label(path)}: {resolved.stderr.strip()}')
                if pins != self.pins[path]:
                    changed = sorted(
                        package
                        for package in pins.keys() | self.pins[path].keys()
                        if pins.get(package) != self.pins[path].get(package)
                    )
                    raise ValueError(
                        f'{self.label(lock)} differs from what uv resolves for '
                        f'{self.label(path)}: {", ".join(changed)}. Recompile it before reviewing.'
                    )

    def check_candidate(self, version, explicit):
        results = {}
        resolved_pins = {}
        with TemporaryDirectory(prefix='package-review-') as directory:
            shadow = Path(directory).resolve()
            mirror_project(self.root, shadow, self.files)
            # A compiled constraint changes only by compiling its own .in file.
            compiled = {file for file in self.files if file.suffix == '.txt' and file.with_suffix('.in').is_file()}
            relaxed = {
                file: relax_requirements(shadow / file.relative_to(self.root), self.name, version, explicit)
                for file in self.files - compiled
            }
            for path, locked in self.locked.items():
                if locked is None or locked >= version:
                    resolved_pins[self.label(path)] = self.pins[path]
                    results[self.label(path)] = {'status': 'not_used' if locked is None else 'already_satisfied'}
                    continue
                originals = sorted({line for file in self.included[path] for line in relaxed.get(file, [])})
                resolved, pins = self.compile(shadow, path, '--upgrade-package', f'{self.name}=={version}')
                if pins is None:
                    results[self.label(path)] = failed_resolution(resolved, originals)
                    continue
                resolved_pins[self.label(path)] = pins
                before = self.pins[path]
                changes = [
                    {
                        'package': package,
                        'from': str(before[package]) if package in before else None,
                        'to': str(pins[package]) if package in pins else None,
                    }
                    for package in sorted(before.keys() | pins.keys())
                    if package != self.name and before.get(package) != pins.get(package)
                ]
                results[self.label(path)] = successful_resolution(changes, originals)

        # Deltas alone miss versions that stayed pinned in another environment.
        versions = {}
        for label, pins in resolved_pins.items():
            for package, pin in pins.items():
                if isinstance(pin, Version):
                    versions.setdefault(package, {})[label] = pin
        divergent = {
            package: {label: str(pin) for label, pin in files.items()}
            for package, files in versions.items()
            if len(set(files.values())) > 1
        }

        statuses = [result['status'] for result in results.values()]
        compatibility = {
            'status': next(
                status
                for status in (
                    'cannot_install',
                    'unverified',
                    'compatible_with_companion_changes',
                    'compatible',
                )
                if status in statuses
            ),
            'requirements': results,
        }
        if divergent:
            compatibility['divergent_versions'] = divergent
        reasons = [f'{label}: {result["reason"]}' for label, result in results.items() if 'reason' in result]
        if reasons:
            compatibility['reason'] = '\n'.join(reasons)
        return compatibility


def review(name, target=None, requirements=(), ignore_cooldown=False, max_update=None):
    hours = cooldown_hours()
    cooldown = Cooldown(hours) if hours and not ignore_cooldown else None
    explicit = target is not None
    next_compatible = target == 'next-compatible'
    if requirements:
        project = RequirementsProject(name, requirements)
        environment = project.environment
        # Start from the oldest version so that the notes cover every file.
        installed = min(version for version in project.locked.values() if version)
        locked = {
            'locked_versions': {
                project.label(path): str(version) if version else None for path, version in project.locked.items()
            }
        }

        def check(version):
            return project.check_candidate(version, explicit)
    else:
        installed, python, environment = locked_project(name)
        locked = {'locked_version': str(installed)}

        def check(version):
            return check_candidate(name, version, python, explicit)

    report = {
        'package': name,
        **locked,
        'python': environment['python_full_version'],
        'platform': environment['sys_platform'],
        'releases': {},
    }
    published = cooldown.published(name) if cooldown else published_releases(name)
    stable = stable_upgrades(published, installed)
    if isinstance(target, Version):
        if target <= installed or target not in published:
            report['status'] = 'invalid_target'
            report['reason'] = f'{target} must be newer than {installed} and have a non-yanked PyPI file.'
            return report
        candidates = [target]
    elif not stable:
        report['status'] = 'no_next_release' if target == 'bump' else 'no_newer_release'
        return report
    elif next_compatible:
        candidates = stable
        if max_update:
            candidates = [
                version
                for version in stable
                if (version.epoch, version.major) == (installed.epoch, installed.major)
                and (max_update == 'minor' or version.minor == installed.minor)
            ]
            if not candidates:
                report.update(
                    status='no_newer_release', reason=f'No newer stable release within --max-update {max_update}.'
                )
                return report
    else:
        candidates = stable[:1] if target == 'bump' else reversed(stable)

    deferred = None
    for version in candidates:
        reason = cooldown.reason(name, version) if cooldown else None
        compatibility = None
        if not reason:
            compatibility = check(version)
            if compatibility['status'] == 'cannot_install' and (not explicit or next_compatible):
                report.setdefault('skipped', {})[str(version)] = compatibility['reason']
                continue
            if compatibility['status'] == 'unverified' and next_compatible:
                report.update(status='unverified', target_version=str(version), reason=compatibility['reason'])
                return report
            if cooldown and compatibility['status'] == 'compatible_with_companion_changes':
                reason = cooldown.companion_reason(compatibility)
        if not reason:
            break

        # Keep the first deferred release in search order.
        if deferred is None:
            deferred = {'status': 'cooldown', 'target_version': str(version), 'reason': reason}
            if compatibility:
                deferred['compatibility'] = compatibility
        report.setdefault('skipped', {})[str(version)] = reason
    else:
        report.update(deferred or {'status': 'no_compatible_release'})
        return report

    report['target_version'] = str(version)
    relevant = sorted({entry for entry in stable if entry < version} | {version})
    for release, notes in release_notes(name, relevant).items():
        report['releases'][release] = {'changelog': notes}
    report['releases'][str(version)]['compatibility'] = compatibility
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('package', type=lambda name: canonicalize_name(name, validate=True))
    parser.add_argument(
        'target',
        nargs='?',
        type=target_version,
        help="'bump', 'next-compatible', an exact newer version, or omit for the latest compatible release",
    )
    parser.add_argument('--max-update', choices=('patch', 'minor'), help='Version ceiling for next-compatible')
    parser.add_argument(
        '--requirements',
        action='append',
        default=[],
        metavar='FILE.in',
        help='a pip-tools input file compiled to a .txt beside it, instead of uv.lock; '
        'repeat for each file, with a file before any that use its output',
    )
    parser.add_argument(
        '--ignore-cooldown',
        action='store_true',
        help='Bypass the plugin cooldown for this review without changing uv settings.',
    )
    args = parser.parse_args()
    if args.max_update and args.target != 'next-compatible':
        parser.error('--max-update requires next-compatible')
    try:
        report = review(args.package, args.target, args.requirements, args.ignore_cooldown, args.max_update)
    except (ValueError, OSError, HTTPException, subprocess.SubprocessError) as error:
        print(json.dumps({'status': 'unverified', 'reason': str(error)}))
        return 1
    print(json.dumps(report, indent=2))
    return int(report.get('status') in ('invalid_target', 'unverified'))


if __name__ == '__main__':
    sys.exit(main())
