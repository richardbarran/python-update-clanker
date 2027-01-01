"""Review dependency updates with the real uv resolver and an offline directory of wheels."""

import importlib.util
import io
import json
import subprocess
import tarfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock
from urllib.error import HTTPError
from zipfile import ZipFile

import pytest
from python_update_clanker import release_notes
from python_update_clanker import review_dependency_update as reviewer
from python_update_clanker.list_candidates import first_upload

DOCUMENTS = Path(__file__).resolve().parents[1] / 'plugins/python-update-clanker/bin/changelog_documents.py'


class TestCooldown:
    def test_earliest_non_yanked_upload_and_boundary(self):
        files = [
            {'filename': 'alpha-1.0.zip', 'upload-time': '2025-01-01T00:00:00Z', 'yanked': ''},
            {'filename': 'alpha-1.0-py3-none-any.whl', 'upload-time': '2026-01-01T12:00:00Z', 'yanked': False},
            {'filename': 'alpha-1.0.tar.gz', 'upload-time': '2026-01-01T01:00:00+01:00', 'yanked': False},
        ]
        response = io.StringIO(json.dumps({'files': files}))
        with mock.patch.object(reviewer, 'urlopen', return_value=response):
            version = reviewer.Version('1.0')
            times = reviewer.published_releases('alpha')[version]
            boundary = datetime(2026, 1, 1, tzinfo=timezone.utc)
            assert first_upload('alpha', version, times, boundary)[1]
            assert first_upload('alpha', version, times, boundary + timedelta(microseconds=1)) == (boundary, None)


def filtered(package):
    return subprocess.CompletedProcess(
        [],
        1,
        stderr=(
            'error: No solution found when resolving dependencies\n'
            f'hint: `{package}` was filtered by `exclude-newer` to only include packages uploaded before 2026-01-01T00:00:00Z.'
        ),
    )


class TestUvProjectReview:
    @pytest.fixture(autouse=True)
    def prepare(self, offline_project):
        self.offline = offline_project

    def test_legacy_cooldown_requires_migration(self):
        self.offline.lock('alpha==1.0')
        with Path('pyproject.toml').open('a') as project:
            project.write('[tool.python-update-clanker]\ncooldown-hours=72\n')
        report = self.offline.review('alpha', code=1)
        assert report['status'] == 'unverified'
        assert 'exclude-newer' in report['reason']

    def test_removed_override(self):
        with pytest.raises(SystemExit) as caught:
            self.offline.review('alpha', '--ignore-cooldown')
        assert caught.value.code == 2

    @pytest.mark.parametrize('target', ['next', '1.1', 'next-compatible', None])
    def test_native_filter_defers_target_without_notes(self, target):
        self.offline.lock('alpha==1.0')
        with (
            mock.patch.object(reviewer, 'run_uv', return_value=filtered('alpha')),
            mock.patch.object(reviewer, 'release_notes') as notes,
        ):
            report = self.offline.review('alpha', *([target] if target else []))
        assert report['status'] == 'cooldown'
        assert report['target_version'] == ('3.0' if target is None else '1.1')
        assert 'exclude-newer' in report['reason']
        assert not report['releases']
        notes.assert_not_called()

    def test_native_companion_filter_and_fallback(self):
        self.offline.lock('alpha==1.0')
        run = reviewer.run_uv

        def check(*args, **kwargs):
            if 'alpha==2.0' in args:
                return filtered('beta')
            return run(*args, **kwargs)

        with mock.patch.object(reviewer, 'run_uv', check):
            report = self.offline.review('alpha')
            assert report['target_version'] == '1.1'
            assert 'beta' in report['skipped']['2.0']
            assert self.offline.review('alpha', '2.0')['status'] == 'cooldown'

    def test_ordinary_conflict_mentioning_settings_is_not_a_cooldown(self):
        result = subprocess.CompletedProcess([], 1, stderr='No solution found. Check exclude-newer.')
        assert reviewer.failed_resolution(result, [])['status'] == 'cannot_install'

    def test_non_exact_declarations_stop_review_before_resolution(self):
        self.offline.write(
            {
                'pyproject.toml': """[project]
dependencies = ["alpha==1.0", "beta<2"]
[project.optional-dependencies]
docs = ["sphinx~=7.0"]
[dependency-groups]
tests = ["pytest==8.*", "mock", {include-group = "lint"}]
lint = ["ruff>=0.1,<1"]
[tool.uv]
dev-dependencies = ["tool===1"]
"""
            }
        )
        with mock.patch.object(reviewer, 'locked_environment') as resolve:
            report = self.offline.review('alpha', '2.0', code=1)
        resolve.assert_not_called()
        assert report['status'] == 'unverified'
        for text in ('beta<2', 'sphinx', 'pytest', 'mock', 'ruff', 'tool===1', 'docs/exact-pins.md'):
            assert text in report['reason']
        assert 'alpha' not in report['reason']

    def test_default_preserves_uv_constraints(self):
        self.offline.lock('alpha==1.0')
        with Path('pyproject.toml').open('a') as project:
            project.write('[tool.uv]\nconstraint-dependencies = ["alpha<2"]\n')
        subprocess.run(['uv', 'lock'], check=True, capture_output=True)
        assert self.offline.review('alpha')['target_version'] == '1.1'

    @pytest.mark.parametrize('selection', [(), ('latest-compatible',)])
    def test_latest_compatible_skips_releases_that_conflict(self, selection):
        self.offline.lock('alpha==1.0', 'beta==1.0')
        report = self.offline.review('alpha', *selection)
        assert report['locked_version'] == '1.0'
        assert report['target_version'] == '1.1'
        assert set(report['skipped']) == {'2.0', '3.0'}
        assert (report['releases']['1.1']['compatibility']) == (
            {'status': 'compatible', 'companion_changes': [], 'relaxed_requirements': ['alpha==1.0']}
        )

    def test_next_relaxes_the_requested_pin(self):
        self.offline.lock('alpha==1.0')
        report = self.offline.review('alpha', 'next')
        assert report['target_version'] == '1.1'
        compatibility = report['releases']['1.1']['compatibility']
        assert compatibility['status'] == 'compatible'
        assert compatibility['relaxed_requirements'] == ['alpha==1.0']

    @pytest.mark.parametrize('ceiling', ['patch', 'minor'])
    def test_next_compatible_skips_conflicts_and_reviews_intervening_releases(self, ceiling):
        self.offline.lock('alpha==1.0', 'beta==1.0')
        self.offline.wheel('alpha', '1.0.1', 'beta>=2')
        self.offline.wheel('alpha', '1.0.2', 'beta', requires_python='>=99')
        self.offline.wheel('alpha', '1.0.3', 'beta')
        report = self.offline.review('alpha', 'next-compatible', '--max-update', ceiling)
        assert report['target_version'] == '1.0.3'
        assert list(report['skipped']) == ['1.0.1', '1.0.2']
        assert list(report['releases']) == ['1.0.1', '1.0.2', '1.0.3']

    @pytest.mark.parametrize(('configured', 'requested'), [('patch', 'minor'), ('minor', 'patch')])
    def test_stricter_limit_wins(self, configured, requested):
        self.offline.lock('alpha==1.0')
        with Path('pyproject.toml').open('a') as project:
            project.write(f'[tool.python-update-clanker.allowed-updates]\nalpha="{configured}"\n')
        report = self.offline.review('Alpha', 'next-compatible', '--max-update', requested)
        assert report['status'] == 'no_newer_release'
        assert 'patch' in report['reason']

    def test_project_limit_applies_to_every_review_mode(self):
        self.offline.lock('alpha==1.0')
        with Path('pyproject.toml').open('a') as project:
            project.write('[tool.python-update-clanker.allowed-updates]\nalpha="minor"\n')
        assert self.offline.review('alpha')['target_version'] == '1.1'
        assert self.offline.review('alpha', 'next-compatible')['target_version'] == '1.1'
        assert self.offline.review('alpha', '1.1')['target_version'] == '1.1'
        with mock.patch.object(reviewer, 'check_candidate') as check:
            report = self.offline.review('alpha', '2.0', code=1)
            assert report['status'] == 'invalid_target'
            assert 'minor' in report['reason']
            check.assert_not_called()
        self.offline.lock('alpha==1.1')
        with Path('pyproject.toml').open('a') as project:
            project.write('[tool.python-update-clanker.allowed-updates]\nalpha="minor"\n')
        assert self.offline.review('alpha', 'next')['status'] == 'no_next_release'

    def test_next_compatible_respects_the_version_ceiling(self):
        self.offline.lock('alpha==1.0')
        report = self.offline.review('alpha', 'next-compatible', '--max-update', 'patch')
        assert report['status'] == 'no_newer_release'
        assert self.offline.review('alpha', 'next-compatible', '--max-update', 'minor')['target_version'] == '1.1'
        self.offline.lock('alpha==1.1')
        report = self.offline.review('alpha', 'next-compatible', '--max-update', 'minor')
        assert report['status'] == 'no_newer_release'
        assert self.offline.review('alpha', 'next-compatible')['target_version'] == '2.0'

    def test_next_compatible_all_patch_releases_conflict(self):
        self.offline.lock('alpha==1.0', 'beta==1.0')
        self.offline.wheel('alpha', '1.0.1', 'beta>=2')
        report = self.offline.review('alpha', 'next-compatible', '--max-update', 'patch')
        assert report['status'] == 'no_compatible_release'
        assert list(report['skipped']) == ['1.0.1']

    def test_next_compatible_skips_filtered_candidate(self):
        self.offline.lock('alpha==1.0')
        with mock.patch.object(
            reviewer,
            'run_uv',
            side_effect=[filtered('alpha'), subprocess.CompletedProcess([], 0, stderr='Update alpha v1.0 -> v2.0')],
        ):
            report = self.offline.review('alpha', 'next-compatible')
        assert report['target_version'] == '2.0'
        assert 'exclude-newer' in report['skipped']['1.1']
        assert list(report['releases']) == ['1.1', '2.0']

    def test_all_modes_find_non_default_groups_and_extras(self, subtests):
        for section in ('dependency-groups', 'project.optional-dependencies'):
            self.offline.lock()
            path = Path('pyproject.toml')
            with path.open('a') as project:
                project.write(f'\n[{section}]\nproduction = ["alpha==1.0"]\n')
            subprocess.run(['uv', 'lock'], check=True, capture_output=True)
            for args in [('next',), ('1.1',), ('next-compatible',), ()]:
                with subtests.test(section=section, args=args):
                    report = self.offline.review('alpha', *args)
                    assert report['locked_version'] == '1.0'
                    expected = '1.1' if args else '2.0'
                    assert report['target_version'] == expected
                    relaxed = report['releases'][expected]['compatibility']['relaxed_requirements']
                    assert relaxed == ['alpha==1.0']

    def test_conflicting_extras_report_export_error(self):
        self.offline.lock()
        with Path('pyproject.toml').open('a') as project:
            project.write(
                '\n[project.optional-dependencies]\na = ["alpha==1.0"]\nb = ["alpha==1.1"]\n'
                '[tool.uv]\nconflicts = [[{extra="a"}, {extra="b"}]]\n'
            )
        subprocess.run(['uv', 'lock'], check=True, capture_output=True)
        report = self.offline.review('alpha', code=1)
        assert report['status'] == 'unverified'
        assert 'conflict' in report['reason'].lower()

    def test_next_compatible_surfaces_unverified_resolution(self):
        self.offline.lock('alpha==1.0')
        with mock.patch.object(
            reviewer, 'check_candidate', return_value={'status': 'unverified', 'reason': 'resolver unavailable'}
        ) as check:
            report = self.offline.review('alpha', 'next-compatible', code=1)
        assert report['status'] == 'unverified'
        assert report['target_version'] == '1.1'
        assert report['reason'] == 'resolver unavailable'
        check.assert_called_once()

    def test_exact_target_reports_companion_changes(self):
        self.offline.lock('alpha==1.0', 'beta<2')
        self.offline.lock('alpha==1.0')
        report = self.offline.review('alpha', '2.0')
        assert list(report['releases']) == ['1.1', '2.0']
        assert (report['releases']['2.0']['compatibility']) == (
            {
                'status': 'compatible_with_companion_changes',
                'companion_changes': [{'package': 'beta', 'from': '1.0', 'to': '2.0'}],
                'relaxed_requirements': ['alpha==1.0'],
            }
        )

    def test_exact_target_that_conflicts_cannot_install(self):
        self.offline.lock('alpha==1.0', 'beta==1.0')
        report = self.offline.review('alpha', '2.0')
        compatibility = report['releases']['2.0']['compatibility']
        assert compatibility['status'] == 'cannot_install'
        assert 'No solution found' in compatibility['reason']

    def test_invalid_target(self):
        self.offline.lock('alpha==1.0')
        assert self.offline.review('alpha', '1.0', code=1)['status'] == 'invalid_target'
        assert self.offline.review('alpha', '7.0', code=1)['status'] == 'invalid_target'

    def test_no_newer_release(self):
        self.offline.lock('beta==2.0')
        assert self.offline.review('beta')['status'] == 'no_newer_release'
        assert self.offline.review('beta', 'next')['status'] == 'no_next_release'

    def test_unusable_lock_is_unverified(self):
        self.offline.write({'pyproject.toml': '[project]\ndependencies = ["alpha==1.0"]'})
        assert 'uv.lock is missing' in self.offline.review('alpha', code=1)['reason']
        self.offline.lock('alpha==1.0')
        self.offline.write(
            {
                'pyproject.toml': (
                    (self.offline.project / 'pyproject.toml').read_text().replace('alpha==1.0', 'alpha==1.1')
                )
            }
        )
        assert self.offline.review('alpha', code=1)['status'] == 'unverified'

    def test_package_absent_from_lock_is_unverified(self):
        self.offline.lock('beta==1.0')
        assert 'No unique registry version' in self.offline.review('alpha', code=1)['reason']


class TestReleaseNotes:
    CHANGES = (
        'CHANGES\n=======\n\n'
        'CHANGES  1.2   12/05/2026\n---------------------------\n    * second\n\n'
        'CHANGES  1.1   27/04/2026\n---------------------------\n    * first\n'
    )

    def notes(self, *versions, linked='', sources=None, info=None, files=None, responses=None, suffix='.tar.gz'):
        """Look up alpha's notes with every network response replaced."""
        filename = f'alpha-{versions[-1]}{suffix}'
        archive = self.archive(files, suffix) if isinstance(files, dict) else files
        pages = {
            'https://pypi.org/pypi/alpha/json': json.dumps({'info': info or {}}).encode(),
            f'https://pypi.org/pypi/alpha/{versions[-1]}/json': json.dumps(
                {
                    'urls': []
                    if (archive is None)
                    else [
                        {
                            'packagetype': 'sdist',
                            'filename': filename,
                            'size': len(archive),
                            'url': 'https://files.example/sdist',
                        }
                    ]
                }
            ).encode(),
            'https://files.example/sdist': archive,
            **(responses or {}),
        }
        self.requested = []

        def urlopen(request, timeout):
            url = getattr(request, 'full_url', request)
            self.requested.append(url)
            if url not in pages:
                raise HTTPError(url, 404, 'Not Found', None, None)
            if isinstance(pages[url], Exception):
                raise pages[url]
            return io.BytesIO(pages[url])

        documents = [{'url': url, 'content': text} for url, text in (sources or {}).items()]
        if linked:
            documents.append({'content': linked})
        content = {'documents': documents}
        with (
            mock.patch.object(release_notes, 'urlopen', urlopen),
            mock.patch.object(release_notes, 'uv_output', return_value=json.dumps(content)),
        ):
            return release_notes.release_notes('alpha', [release_notes.Version(v) for v in versions])

    def archive(self, files, suffix):
        buffer = io.BytesIO()
        if suffix == '.zip':
            with ZipFile(buffer, 'w') as archive:
                for name, text in files.items():
                    archive.writestr(name, text)
        else:
            with tarfile.open(fileobj=buffer, mode='w:gz') as archive:
                for name, text in files.items():
                    member = tarfile.TarInfo(name)
                    member.size = len(text.encode())
                    archive.addfile(member, io.BytesIO(text.encode()))
        return buffer.getvalue()

    def test_heading_formats(self, subtests):
        for heading in (
            '1.2',
            'v1.2',
            'alpha 1.2',
            'Version 1.2 (2026-05-12)',
            '1.2 - 2026-05-12',
            'CHANGES  1.2   12/05/2026',
            'Changelog 1.2',
            'Changes in alpha 1.2',
            'Changes for version 1.2',
            '1.2 (2026/05/12)',
            '1.2: 5/12/2026',
        ):
            with subtests.test(heading=heading):
                notes = release_notes.extract_notes(f'# {heading}\n\nfixed\n', 'alpha', [release_notes.Version('1.2')])
                assert notes['1.2']['status'] == 'found'
        for heading in ('Changes', 'Changes since 1.2', 'beta 1.2', '1.2 12/05'):
            with subtests.test(heading=heading):
                notes = release_notes.extract_notes(f'# {heading}\n\nfixed\n', 'alpha', [release_notes.Version('1.2')])
                assert notes['1.2']['status'] == 'missing'

    def test_linked_changelog_cites_the_document_containing_the_exact_entry(self):
        stale = '.. _changes_1-1:\n\n1.1\n---\n\n* Older entry.\n'
        current = '.. _changes_1-2:\n\n1.2\n---\n\n    * Current entry.\n'
        link = 'https://example.org/raw/changes.rst'
        notes = self.notes(
            '1.2',
            sources={'https://example.org/latest/changes.html': stale, link: current},
        )
        assert notes['1.2'] == {'status': 'found', 'text': '    * Current entry.', 'url': link}

    def test_linked_document_boundaries(self):
        pages = {
            'https://example.org/current': '# 1.2\nFixed the issue.\n',
            'https://example.org/older': 'Historical releases\n\n# 1.1\nOlder entry.\n',
        }
        notes = self.notes('1.1', '1.2', sources=pages)
        assert notes['1.2']['text'] == 'Fixed the issue.'
        assert notes['1.2']['url'] == 'https://example.org/current'
        assert notes['1.1']['url'] == 'https://example.org/older'

    def test_raw_indentation_and_consecutive_rst_targets(self):
        linked = '1.2\n---\n\n    * Fixed.  \n\n.. _older:\n\n.. _changes_1-1:\n\n\n1.1\n---\nOlder.'
        entry = self.notes('1.2', linked=linked)['1.2']
        assert entry == {'status': 'found', 'text': '    * Fixed.  '}

    def test_coverage_7172_keeps_issue_link_and_excludes_next_release_anchor(self):
        # Reduced from coveragepy/coveragepy at tag 7.17.2, CHANGES.rst.
        reference = '.. _issue 2356: https://github.com/coveragepy/coveragepy/issues/2356'
        body = f'- Fixed two regressions. See issue 2356.\n\n{reference}'
        content = (
            '.. _changes_7-17-2:\n\nVersion 7.17.2 — 2026-11-04\n---------------------------\n\n'
            f'{body}\n\n\n'
            '.. _changes_7-17-1:\n\nVersion 7.17.1 — 2026-11-03\n---------------------------\n\n- Older fix.\n'
        )
        notes = release_notes.extract_notes(content, 'coverage', [release_notes.Version('7.17.2')])
        assert notes['7.17.2'] == {'status': 'found', 'text': body}

    def test_rst_link_ending_in_colon_is_not_an_anchor(self):
        reference = '.. _example: https://example.org/path:'
        entry = self.notes('1.2', linked=f'# 1.2\n\n{reference}\n\n.. _older:\n\n# 1.1\nOlder.')
        assert entry['1.2']['text'] == reference

    def test_identical_and_conflicting_documents(self):
        pages = {'https://example.org/a': '# 1.2\nFixed.', 'https://example.org/b': '# 1.2\nFixed.'}
        assert self.notes('1.2', sources=pages)['1.2']['url'] == 'https://example.org/a'
        pages['https://example.org/b'] = '# 1.2\nDifferent.'
        assert self.notes('1.2', sources=pages)['1.2']['status'] == 'suspect'
        notes = self.notes('1.2', sources=pages, files={'alpha-1.2/NEWS': self.CHANGES})
        assert notes['1.2']['file'] == 'alpha-1.2/NEWS'

    def test_unusable_source_urls(self, subtests):
        for url in ('file:///changes', 'https://', 'https://[broken', 'https://user:password@example.org/'):
            with subtests.test(url=url):
                entry = self.notes('1.2', sources={url: '# 1.2\nFixed.'})['1.2']
                assert entry == {'status': 'found', 'text': 'Fixed.'}

    def test_document_callback_records_redirects_and_cleans_up(self):
        spec = importlib.util.spec_from_file_location('documents', DOCUMENTS)
        documents = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(documents)
        session = mock.Mock(hooks={'response': []})

        def get_content(session, urls):
            (url,) = urls
            response = mock.Mock(status_code=200, url=url + '/final', headers={})
            for callback in session.hooks['response']:
                callback(response)
            return url

        urls = ['https://example.org/a', 'https://example.org/b']
        assert (documents.fetch_documents(session, urls, get_content)) == (
            [{'url': url + '/final', 'content': url} for url in urls]
        )
        assert session.hooks['response'] == []
        with pytest.raises(OSError, match='offline'):
            documents.fetch_documents(session, urls, mock.Mock(side_effect=OSError('offline')))
        assert session.hooks['response'] == []

    def test_source_archive_supplies_notes(self, subtests):
        for suffix in ('.tar.gz', '.zip'):
            with subtests.test(suffix=suffix):
                notes = self.notes('1.1', '1.2', files={'alpha-1.2/CHANGES.md': self.CHANGES}, suffix=suffix)
                assert [entry['status'] for entry in notes.values()] == ['found'] * 2
                assert '* first' in notes['1.1']['text']
                assert '* first' not in notes['1.2']['text']
                assert notes['1.1']['file'] == 'alpha-1.2/CHANGES.md'
                assert notes['1.1']['url'] == 'https://pypi.org/project/alpha/1.2/#files'

    def test_source_archive_ignores_unrelated_files(self):
        notes = self.notes(
            '1.2',
            files={
                'alpha-1.2/src/alpha/CHANGES.md': self.CHANGES,
                'alpha-1.2/history.py': self.CHANGES,
                'alpha-1.2/newsletter.md': self.CHANGES,
            },
        )
        assert notes['1.2']['status'] == 'missing'
        assert 'has no changelog file' in notes['1.2']['reason']

    def test_source_archive_prefers_the_root_changelog(self):
        notes = self.notes(
            '1.1',
            '1.2',
            files={
                'alpha-1.2/docs/changelog.rst': '1.1\n---\n\ndocs\n\n1.2\n---\n\ndocs\n',
                'alpha-1.2/NEWS': '1.2\n---\n\nroot\n',
            },
        )
        assert notes['1.1']['file'] == 'alpha-1.2/docs/changelog.rst'
        assert notes['1.2']['file'] == 'alpha-1.2/NEWS'

    def test_source_archive_is_the_last_resort(self):
        notes = self.notes('1.2', linked='# 1.2\n\nlinked\n')
        assert 'linked' in notes['1.2']['text']
        assert self.requested == []

        release = {'body': 'from GitHub', 'html_url': 'https://github.com/a/alpha/releases/v1.2'}
        notes = self.notes(
            '1.2',
            info={'project_urls': {'Source': 'https://github.com/a/alpha'}},
            responses={
                'https://api.github.com/repos/a/alpha/releases/tags/v1.2': json.dumps(release).encode(),
            },
        )
        assert notes['1.2']['text'] == 'from GitHub'
        assert 'https://pypi.org/pypi/alpha/1.2/json' not in self.requested

    def test_missing_notes_explain_each_lookup(self):
        reason = self.notes('1.2')['1.2']['reason']
        assert "No changelog was found through the project's links." in reason
        assert 'does not link to a single GitHub repository' in reason
        assert 'no source archive for 1.2' in reason

        reason = self.notes(
            '1.3',
            linked='# 1.2\n',
            files={'alpha-1.3/CHANGES.md': self.CHANGES},
            info={'home_page': 'https://github.com/a/alpha'},
        )['1.3']['reason']
        assert 'No heading matches this version in the linked changelog.' in reason
        assert 'GitHub has no release' in reason
        assert 'No heading matches this version in alpha-1.3/CHANGES.md' in reason

    def test_failed_lookups_are_reported(self):
        entry = self.notes('1.2', files=b'not an archive')['1.2']
        assert entry['status'] == 'lookup_failed'
        assert 'Source archive fallback' in entry['reason']

        # A failed GitHub lookup does not stop the source archive from supplying the notes.
        broken = {'https://pypi.org/pypi/alpha/json': OSError('timed out')}
        entry = self.notes('1.2', responses=broken)['1.2']
        assert entry['status'] == 'lookup_failed'
        assert 'GitHub fallback: timed out' in entry['reason']
        entry = self.notes('1.2', responses=broken, files={'alpha-1.2/CHANGES.md': self.CHANGES})['1.2']
        assert entry['status'] == 'found'

    def github_error_notes(self, code, headers, body=b'', files=None):
        url = 'https://api.github.com/repos/a/alpha/releases/tags/v1.2'
        error = HTTPError(url, code, 'Forbidden' if code == 403 else 'Too Many Requests', headers, io.BytesIO(body))
        info = {'home_page': 'https://github.com/a/alpha'}
        return self.notes('1.2', info=info, responses={url: error}, files=files)['1.2']

    def test_github_rate_limits(self, subtests):
        exhausted = {'X-RateLimit-Remaining': '0', 'X-RateLimit-Reset': '1893456000'}
        for code, headers, body, retry in (
            (403, exhausted, b'', 'Retry at 2030-01-01 00:00:00 UTC.'),
            (403, {'retry-after': '90'}, b'', 'Retry after 90 seconds.'),
            (403, {'X-RateLimit-Remaining': '42'}, b'{"message":"You have exceeded a secondary rate limit."}', None),
            (429, {}, b'', None),
            (429, {'X-RateLimit-Remaining': '0', 'X-RateLimit-Reset': 'invalid'}, b'', None),
        ):
            with subtests.test(code=code, headers=headers):
                entry = self.github_error_notes(code, headers, body)
                assert entry['status'] == 'lookup_failed'
                assert 'GitHub API rate limit exceeded.' in entry['reason']
                if retry:
                    assert retry in entry['reason']
                else:
                    assert 'Retry' not in entry['reason']

    def test_github_permission_error(self):
        for body in (b'{"message":"Resource not accessible"}', b'Forbidden'):
            entry = self.github_error_notes(403, {}, body)
            assert entry['status'] == 'lookup_failed'
            assert 'HTTP Error 403: Forbidden' in entry['reason']
            assert 'rate limit' not in entry['reason']

    def test_archive_supplies_notes_after_github_rate_limit(self):
        entry = self.github_error_notes(429, {}, files={'alpha-1.2/CHANGES.md': self.CHANGES})
        assert entry['status'] == 'found'
        assert entry['file'] == 'alpha-1.2/CHANGES.md'

    def test_download_exceeds_reported_size(self):
        with mock.patch.object(release_notes, 'MAX_SDIST_BYTES', 10):
            notes = self.notes(
                '1.2',
                files=b'small',
                responses={
                    'https://files.example/sdist': b'x' * 11,
                },
            )
        assert 'too large' in notes['1.2']['reason']

    def test_changelog_size_limits(self, subtests):
        size = len(self.CHANGES.encode())
        for suffix in ('.tar.gz', '.zip'):
            for count, individual, total, expected in (
                (1, size - 1, size * 2, 'lookup_failed'),
                (2, size, size * 2 - 1, 'lookup_failed'),
                (2, size, size * 2, 'found'),
            ):
                with (
                    subtests.test(suffix=suffix, individual=individual, total=total),
                    mock.patch.object(release_notes, 'MAX_CHANGELOG_BYTES', individual),
                    mock.patch.object(release_notes, 'MAX_TOTAL_CHANGELOG_BYTES', total),
                ):
                    files = {'alpha-1.2/CHANGES.md': self.CHANGES}
                    if count == 2:
                        files['alpha-1.2/docs/NEWS'] = self.CHANGES
                    entry = self.notes('1.2', files=files, suffix=suffix)['1.2']
                    assert entry['status'] == expected
                    if expected == 'lookup_failed':
                        assert 'changelog size limit' in entry['reason']

    def test_oversized_source_archive_is_not_downloaded(self):
        with mock.patch.object(release_notes, 'MAX_SDIST_BYTES', 1):
            notes = self.notes('1.2', files={'alpha-1.2/CHANGES.md': self.CHANGES})
        assert 'too large' in notes['1.2']['reason']
        assert 'https://files.example/sdist' not in self.requested


def test_changelog_process_does_not_inherit_token(monkeypatch):
    monkeypatch.setenv('CHANGELOGS_GITHUB_API_TOKEN', 'sentinel')
    monkeypatch.setenv('UV_CONFIG_FILE', '/app/uv.toml')
    monkeypatch.setenv('UV_CACHE_DIR', '/local/cache')
    with mock.patch.object(release_notes, 'uv_output', return_value='{}') as run:
        release_notes.release_notes('alpha', [])
    assert {'--locked', '--no-build', '--project', '--only-group', 'changelog', '>=3.10,<3.12'} <= set(
        run.call_args.args
    )
    env = run.call_args.kwargs['env']
    assert 'CHANGELOGS_GITHUB_API_TOKEN' not in env
    assert 'UV_CONFIG_FILE' not in env
    assert env['UV_CACHE_DIR'] == '/local/cache'
    assert release_notes.os.environ['CHANGELOGS_GITHUB_API_TOKEN'] == 'sentinel'
