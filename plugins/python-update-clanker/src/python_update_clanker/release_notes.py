"""Find release notes in linked documents, GitHub releases and source archives."""

from __future__ import annotations

import json
import os
import re
import subprocess
import tarfile
import zlib
from datetime import datetime, timezone
from http.client import HTTPException
from io import BytesIO
from pathlib import PurePosixPath
from typing import IO
from urllib.error import HTTPError
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen
from zipfile import BadZipFile, ZipFile

from markdown_it import MarkdownIt
from packaging.version import InvalidVersion, Version

from python_update_clanker import PLUGIN_ROOT
from python_update_clanker.uv_commands import uv_output

Note = dict[str, str]
Notes = dict[str, Note]

CHANGELOG_FILE = re.compile(
    r'(?:changes|change[-_]?log|history|news|release[-_]?notes)(?:[-_.][\w.-]+)?', re.IGNORECASE
)
CHANGELOG_SUFFIXES = {'', '.markdown', '.md', '.rst', '.txt'}
MAX_SDIST_BYTES = 100 * 1024 * 1024
MAX_CHANGELOG_BYTES = 5 * 1024 * 1024
MAX_TOTAL_CHANGELOG_BYTES = 10 * 1024 * 1024


def extract_notes(content: str, name: str, versions: list[Version]) -> Notes:
    """Match release headings and extract their text within one document."""
    # Markdown tokens exclude version-like body text, block quotes, and code fences.
    tokens = MarkdownIt().parse(content)
    headings = [
        (
            token.tag,
            token.map[0],
            token.map[1],
            ''.join(
                child.content for child in (tokens[index + 1].children or []) if child.type in {'text', 'code_inline'}
            ),
        )
        for index, token in enumerate(tokens)
        if token.type == 'heading_open' and token.level == 0 and token.map is not None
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


def github_repository(name: str) -> str | None:
    """Return the unique GitHub repository identified by PyPI metadata."""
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


def github_rate_limit_reason(error: HTTPError) -> str | None:
    """Explain a GitHub rate limit when the response identifies one."""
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


def github_release_notes(repository: str, version: str) -> Note:
    """Look up the release under common version tag spellings."""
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


def sdist_changelogs(archive: bytes, filename: str) -> dict[str, str]:
    """Read changelogs at the root or in a docs directory, without extracting the archive."""

    def is_changelog(path: str) -> bool:
        parsed = PurePosixPath(path)
        directories = parsed.parts[1:-1]  # The first part is the NAME-VERSION directory.
        return (
            CHANGELOG_FILE.fullmatch(parsed.name) is not None
            and parsed.suffix.lower() in CHANGELOG_SUFFIXES
            and (not directories or directories in {('doc',), ('docs',)})
        )

    contents = {}
    remaining = MAX_TOTAL_CHANGELOG_BYTES

    def read_changelog(path: str, size: int, stream: IO[bytes]) -> None:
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
        with tarfile.open(fileobj=BytesIO(archive)) as tar:
            for entry in tar:
                if entry.isfile() and is_changelog(entry.name):
                    extracted = tar.extractfile(entry)
                    if extracted is None:
                        raise ValueError(f'Cannot read {entry.name}')
                    with extracted:
                        read_changelog(entry.name, entry.size, extracted)
    return {path: contents[path] for path in sorted(contents, key=lambda path: (path.count('/'), path))}


def sdist_release_notes(name: str, target: Version, versions: list[Version]) -> Notes:
    """Search a bounded source archive for the requested versions."""
    """Look for every version in the changelogs that the target's source archive ships."""

    def missing(reason: str) -> Notes:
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


def better_notes(current: Note, new: Note) -> Note:
    """Keep the stronger evidence and combine failure reasons."""
    """Prefer the more useful entry, and keep both reasons when neither source had notes."""
    ranks = ['missing', 'lookup_failed', 'suspect', 'found']
    best = max(current, new, key=lambda entry: ranks.index(entry['status']))
    if best['status'] in {'missing', 'lookup_failed'}:
        return best | {'reason': f'{current["reason"]} {new["reason"]}'}
    return best


def linked_notes(documents: list[dict[str, str]], name: str, versions: list[Version]) -> Notes:
    """Assess linked documents independently to preserve their boundaries."""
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
            if entry['status'] == 'found' and valid_url and url:
                entry['url'] = url
            if current['status'] == entry['status'] == 'found':
                if current['text'] != entry['text']:
                    notes[version] = {'status': 'suspect', 'reason': 'Conflicting linked changelog entries.'}
                    continue
                if 'url' in current:
                    continue
            notes[version] = entry
    return notes


def release_notes(name: str, versions: list[Version]) -> Notes:
    """Collect release evidence with GitHub and archive fallbacks."""
    # Keep credentials away from upstream changelog URLs, including redirects.
    env = os.environ.copy()
    env.pop('CHANGELOGS_GITHUB_API_TOKEN', None)
    env.pop('UV_CONFIG_FILE', None)  # Only the consuming project's uv commands need this.
    # changelogs uses imp, which was removed in Python 3.12.
    try:
        result = json.loads(
            uv_output(
                'run',
                '--isolated',
                '--no-config',
                '--locked',
                '--no-build',
                '--project',
                str(PLUGIN_ROOT),
                '--only-group',
                'changelog',
                '--python',
                '>=3.10,<3.12',
                str(PLUGIN_ROOT / 'bin/changelog_documents.py'),
                name,
                env=env,
            )
        )
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        notes = {str(version): {'status': 'lookup_failed', 'reason': str(error)} for version in versions}
    else:
        notes = linked_notes(result.get('documents', []), name, versions)

    def pending() -> list[Version]:
        return [version for version in versions if notes[str(version)]['status'] != 'found']

    def merge(entries: Notes) -> None:
        for version, entry in entries.items():
            notes[version] = better_notes(notes[version], entry)

    def merge_failure(source: str, error: Exception) -> None:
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
