"""Review upgrades with the real uv resolver and an offline directory of wheels."""

import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock
from urllib.error import HTTPError
from zipfile import ZipFile

SCRIPT = Path(__file__).resolve().parents[1] / 'plugins/python-update-clanker/bin/review_package_update.py'
MISSING = [name for name in ('markdown_it', 'packaging', 'tomlkit') if importlib.util.find_spec(name) is None]
if shutil.which('uv') is None:
    MISSING.append('uv')
if not MISSING:
    spec = importlib.util.spec_from_file_location('review_package_update', SCRIPT)
    reviewer = importlib.util.module_from_spec(spec)
    with mock.patch.object(sys, 'path', [str(SCRIPT.parent), *sys.path]):
        spec.loader.exec_module(reviewer)


@unittest.skipIf(MISSING, f'missing {", ".join(MISSING)}; see docs/contributing.md')
class ReviewCase(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
        self.wheels = self.base / 'wheels'
        self.wheels.mkdir()
        self.project = self.base / 'project'
        self.project.mkdir()
        config = self.base / 'uv.toml'
        config.write_text(f'no-index = true\nfind-links = [{json.dumps(str(self.wheels))}]\n')

        environment = {
            'UV_CONFIG_FILE': str(config),
            'UV_CACHE_DIR': str(self.base / 'cache'),
            'UV_PYTHON': sys.executable,
        }
        self.start(mock.patch.dict(os.environ, environment))
        self.uploads = {}
        self.start(mock.patch.object(reviewer, 'published_releases', self.published))
        self.start(
            mock.patch.object(
                reviewer,
                'release_notes',
                lambda name, versions: {str(version): {'status': 'found'} for version in versions},
            )
        )
        directory = os.getcwd()
        self.addCleanup(os.chdir, directory)
        os.chdir(self.project)

        # alpha 2 needs a newer beta, and alpha 3 needs a beta that does not exist.
        self.wheel('alpha', '1.0', 'beta')
        self.wheel('alpha', '1.1', 'beta')
        self.wheel('alpha', '2.0', 'beta>=2')
        self.wheel('alpha', '3.0', 'beta>=9')
        self.wheel('beta', '1.0')
        self.wheel('beta', '2.0')

    def start(self, patcher):
        patcher.start()
        self.addCleanup(patcher.stop)

    def wheel(self, name, version, *requirements, requires_python=None):
        metadata = f'Metadata-Version: 2.1\nName: {name}\nVersion: {version}\n'
        if requires_python:
            metadata += f'Requires-Python: {requires_python}\n'
        metadata += ''.join(f'Requires-Dist: {requirement}\n' for requirement in requirements)
        info = f'{name}-{version}.dist-info'
        with ZipFile(self.wheels / f'{name}-{version}-py3-none-any.whl', 'w') as archive:
            archive.writestr(f'{info}/METADATA', metadata)
            archive.writestr(
                f'{info}/WHEEL',
                'Wheel-Version: 1.0\nGenerator: test\nRoot-Is-Purelib: true\nTag: py3-none-any\n',
            )
            archive.writestr(f'{info}/RECORD', '')

    def published(self, name):
        versions = {}
        for path in self.wheels.glob(f'{name}-*'):
            version = path.name.split('-')[1]
            versions[reviewer.Version(version)] = self.uploads.get((name, version), ['2000-01-01T00:00:00Z'])
        return versions

    def write(self, files):
        for name, text in files.items():
            path = self.project / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)

    def snapshot(self):
        return {path.relative_to(self.project): path.read_bytes() for path in self.project.rglob('*') if path.is_file()}

    def review(self, *args, code=0):
        """Run the CLI and check that it leaves the target project untouched."""
        before = self.snapshot()
        output = io.StringIO()
        with mock.patch.object(sys, 'argv', ['review', *args]), redirect_stdout(output):
            result = reviewer.main()
        self.assertEqual(result, code, output.getvalue())
        self.assertEqual(self.snapshot(), before)
        return json.loads(output.getvalue())


@unittest.skipIf(MISSING, 'see docs/contributing.md')
class CooldownTest(unittest.TestCase):
    def test_earliest_non_yanked_upload_and_boundary(self):
        cooldown = reviewer.Cooldown(24)
        cooldown.now = datetime(2026, 1, 2, tzinfo=timezone.utc)
        files = [
            {'filename': 'alpha-1.0.zip', 'upload-time': '2025-01-01T00:00:00Z', 'yanked': ''},
            {'filename': 'alpha-1.0-py3-none-any.whl', 'upload-time': '2026-01-01T12:00:00Z', 'yanked': False},
            {'filename': 'alpha-1.0.tar.gz', 'upload-time': '2026-01-01T01:00:00+01:00', 'yanked': False},
        ]
        response = io.StringIO(json.dumps({'files': files}))
        with mock.patch.object(reviewer, 'urlopen', return_value=response):
            version = reviewer.Version('1.0')
            self.assertIsNone(cooldown.reason('alpha', version))
            cooldown.now -= timedelta(microseconds=1)
            self.assertIn('24-hour', cooldown.reason('alpha', version))


class UvProjectReview(ReviewCase):
    def lock(self, *dependencies):
        """Lock the project, keeping versions from an earlier lock where they still fit."""
        version = '.'.join(map(str, sys.version_info[:2]))
        self.write(
            {
                'pyproject.toml': (
                    '[project]\nname = "target"\nversion = "0"\n'
                    f'requires-python = "=={version}.*"\ndependencies = {json.dumps(dependencies)}\n'
                )
            }
        )
        subprocess.run(['uv', 'lock'], check=True, capture_output=True)

    def configure_cooldown(self, value='72'):
        with Path('pyproject.toml').open('a') as project:
            project.write(f'\n[tool.python-update-clanker]\ncooldown-hours = {value}\n')

    def test_invalid_cooldown(self):
        for value in ('0', '-1', '1.5', '"72"', 'true'):
            with self.subTest(value=value):
                self.write({'pyproject.toml': ''})
                self.configure_cooldown(value)
                report = self.review('alpha', code=1)
                self.assertEqual(report['status'], 'unverified')
                self.assertIn('cooldown-hours must be a positive integer', report['reason'])

    def test_target_cooldown_and_override(self):
        self.lock('alpha==1.0')
        self.uploads['alpha', '1.1'] = [datetime.now(timezone.utc).isoformat()]
        self.assertIn('1.1', self.review('alpha', 'bump')['releases'])
        self.configure_cooldown()
        for target in ('bump', '1.1'):
            report = self.review('alpha', target)
            self.assertEqual(report['status'], 'cooldown')
            self.assertEqual(report['target_version'], '1.1')
            self.assertIn('72-hour', report['reason'])
            self.assertFalse(report['releases'])
            self.assertIn('1.1', self.review('alpha', target, '--ignore-cooldown')['releases'])
        # A recently published intermediate version still needs changelog review.
        self.assertEqual(list(self.review('alpha', '2.0')['releases']), ['1.1', '2.0'])

    def test_automatic_cooldown_fallback(self):
        self.lock('alpha==1.0', 'beta==1.0')
        self.lock('alpha==1.0')
        self.configure_cooldown()
        recent = datetime.now(timezone.utc).isoformat()
        self.uploads['alpha', '2.0'] = [recent]
        self.assertEqual(self.review('alpha')['target_version'], '1.1')
        self.uploads['alpha', '1.1'] = [recent]
        self.assertEqual(self.review('alpha')['status'], 'cooldown')
        self.uploads.clear()
        self.uploads['beta', '2.0'] = [recent]
        self.assertEqual(self.review('alpha')['target_version'], '1.1')
        report = self.review('alpha', '2.0')
        self.assertEqual(report['status'], 'cooldown')
        self.assertIn('beta 2.0', report['reason'])
        self.assertEqual(report['compatibility']['companion_changes'][0]['to'], '2.0')
        self.assertIn('2.0', self.review('alpha', '2.0', '--ignore-cooldown')['releases'])

    def test_recent_addition_and_removal(self):
        self.lock('alpha==1.0')
        self.wheel('alpha', '4.0', 'gamma')
        self.wheel('gamma', '1.0')
        self.uploads['beta', '1.0'] = [None]
        self.configure_cooldown()
        # Removing beta needs no upload time.
        self.assertIn('4.0', self.review('alpha', '4.0')['releases'])
        self.uploads['gamma', '1.0'] = [datetime.now(timezone.utc).isoformat()]
        report = self.review('alpha', '4.0')
        self.assertEqual(report['status'], 'cooldown')
        self.assertIn('gamma 1.0', report['reason'])

    def test_missing_upload_time(self):
        self.lock('alpha==1.0')
        self.configure_cooldown()
        self.uploads['alpha', '1.1'] = [None]
        report = self.review('alpha', 'bump', code=1)
        self.assertEqual(report['status'], 'unverified')
        self.assertIn('upload time', report['reason'])

    def test_non_exact_declarations_stop_review_before_resolution(self):
        self.write(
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
        with mock.patch.object(reviewer, 'locked_project') as resolve:
            report = self.review('alpha', '2.0', '--ignore-cooldown', code=1)
        resolve.assert_not_called()
        self.assertEqual(report['status'], 'unverified')
        for text in ('beta<2', 'sphinx', 'pytest', 'mock', 'ruff', 'tool===1', 'docs/exact-pins.md'):
            self.assertIn(text, report['reason'])
        self.assertNotIn('alpha', report['reason'])

    def test_default_preserves_uv_constraints(self):
        self.lock('alpha==1.0')
        with Path('pyproject.toml').open('a') as project:
            project.write('[tool.uv]\nconstraint-dependencies = ["alpha<2"]\n')
        subprocess.run(['uv', 'lock'], check=True, capture_output=True)
        self.assertEqual(self.review('alpha')['target_version'], '1.1')

    def test_default_skips_releases_that_conflict(self):
        self.lock('alpha==1.0', 'beta==1.0')
        report = self.review('alpha')
        self.assertEqual(report['locked_version'], '1.0')
        self.assertEqual(report['target_version'], '1.1')
        self.assertEqual(set(report['skipped']), {'2.0', '3.0'})
        self.assertEqual(
            report['releases']['1.1']['compatibility'],
            {'status': 'compatible', 'companion_changes': [], 'relaxed_requirements': ['alpha==1.0']},
        )

    def test_bump_relaxes_the_requested_pin(self):
        self.lock('alpha==1.0')
        report = self.review('alpha', 'bump')
        self.assertEqual(report['target_version'], '1.1')
        compatibility = report['releases']['1.1']['compatibility']
        self.assertEqual(compatibility['status'], 'compatible')
        self.assertEqual(compatibility['relaxed_requirements'], ['alpha==1.0'])

    def test_next_compatible_skips_conflicts_and_reviews_intervening_releases(self):
        self.lock('alpha==1.0', 'beta==1.0')
        self.wheel('alpha', '1.0.1', 'beta>=2')
        self.wheel('alpha', '1.0.2', 'beta', requires_python='>=99')
        self.wheel('alpha', '1.0.3', 'beta')
        for ceiling in ('patch', 'minor'):
            with self.subTest(ceiling=ceiling):
                report = self.review('alpha', 'next-compatible', '--max-update', ceiling)
                self.assertEqual(report['target_version'], '1.0.3')
                self.assertEqual(list(report['skipped']), ['1.0.1', '1.0.2'])
                self.assertEqual(list(report['releases']), ['1.0.1', '1.0.2', '1.0.3'])

    def test_next_compatible_respects_the_version_ceiling(self):
        self.lock('alpha==1.0')
        report = self.review('alpha', 'next-compatible', '--max-update', 'patch')
        self.assertEqual(report['status'], 'no_newer_release')
        self.assertEqual(self.review('alpha', 'next-compatible', '--max-update', 'minor')['target_version'], '1.1')
        self.lock('alpha==1.1')
        report = self.review('alpha', 'next-compatible', '--max-update', 'minor')
        self.assertEqual(report['status'], 'no_newer_release')
        self.assertEqual(self.review('alpha', 'next-compatible')['target_version'], '2.0')

    def test_next_compatible_all_patch_releases_conflict(self):
        self.lock('alpha==1.0', 'beta==1.0')
        self.wheel('alpha', '1.0.1', 'beta>=2')
        report = self.review('alpha', 'next-compatible', '--max-update', 'patch')
        self.assertEqual(report['status'], 'no_compatible_release')
        self.assertEqual(list(report['skipped']), ['1.0.1'])

    def test_next_compatible_target_cooldown(self):
        self.lock('alpha==1.0')
        self.configure_cooldown()
        recent = datetime.now(timezone.utc).isoformat()
        self.uploads['alpha', '1.1'] = [recent]
        report = self.review('alpha', 'next-compatible')
        self.assertEqual(report['target_version'], '2.0')
        self.assertIn('cooldown', report['skipped']['1.1'])
        self.uploads['alpha', '2.0'] = [recent]
        report = self.review('alpha', 'next-compatible')
        self.assertEqual(report['status'], 'cooldown')
        self.assertEqual(report['target_version'], '1.1')
        self.assertFalse(report['releases'])
        self.assertEqual(self.review('alpha', 'next-compatible', '--ignore-cooldown')['target_version'], '1.1')

    def test_next_compatible_companion_cooldown(self):
        self.lock('alpha==1.0', 'beta==1.0')
        self.lock('alpha==1.0')
        self.wheel('alpha', '1.0.1', 'beta>=2')
        self.configure_cooldown()
        self.uploads['beta', '2.0'] = [datetime.now(timezone.utc).isoformat()]
        report = self.review('alpha', 'next-compatible')
        self.assertEqual(report['target_version'], '1.1')
        self.assertIn('beta 2.0', report['skipped']['1.0.1'])
        report = self.review('alpha', 'next-compatible', '--max-update', 'patch')
        self.assertEqual(report['status'], 'cooldown')
        self.assertEqual(report['target_version'], '1.0.1')
        self.assertIn('beta 2.0', report['reason'])

    def test_all_modes_find_non_default_groups_and_extras(self):
        for section in ('dependency-groups', 'project.optional-dependencies'):
            self.lock()
            path = Path('pyproject.toml')
            with path.open('a') as project:
                project.write(f'\n[{section}]\nproduction = ["alpha==1.0"]\n')
            subprocess.run(['uv', 'lock'], check=True, capture_output=True)
            for args in [('bump',), ('1.1',), ('next-compatible',), ()]:
                with self.subTest(section=section, args=args):
                    report = self.review('alpha', *args)
                    self.assertEqual(report['locked_version'], '1.0')
                    expected = '1.1' if args else '2.0'
                    self.assertEqual(report['target_version'], expected)
                    relaxed = report['releases'][expected]['compatibility']['relaxed_requirements']
                    self.assertEqual(relaxed, ['alpha==1.0'])

    def test_conflicting_extras_report_export_error(self):
        self.lock()
        with Path('pyproject.toml').open('a') as project:
            project.write(
                '\n[project.optional-dependencies]\na = ["alpha==1.0"]\nb = ["alpha==1.1"]\n'
                '[tool.uv]\nconflicts = [[{extra="a"}, {extra="b"}]]\n'
            )
        subprocess.run(['uv', 'lock'], check=True, capture_output=True)
        report = self.review('alpha', code=1)
        self.assertEqual(report['status'], 'unverified')
        self.assertIn('conflict', report['reason'].lower())

    def test_next_compatible_surfaces_unverified_resolution(self):
        self.lock('alpha==1.0')
        with mock.patch.object(
            reviewer, 'check_candidate', return_value={'status': 'unverified', 'reason': 'resolver unavailable'}
        ) as check:
            report = self.review('alpha', 'next-compatible', code=1)
        self.assertEqual(report['status'], 'unverified')
        self.assertEqual(report['target_version'], '1.1')
        self.assertEqual(report['reason'], 'resolver unavailable')
        check.assert_called_once()

    def test_exact_target_reports_companion_changes(self):
        self.lock('alpha==1.0', 'beta<2')
        self.lock('alpha==1.0')
        report = self.review('alpha', '2.0')
        self.assertEqual(list(report['releases']), ['1.1', '2.0'])
        self.assertEqual(
            report['releases']['2.0']['compatibility'],
            {
                'status': 'compatible_with_companion_changes',
                'companion_changes': [{'package': 'beta', 'from': '1.0', 'to': '2.0'}],
                'relaxed_requirements': ['alpha==1.0'],
            },
        )

    def test_exact_target_that_conflicts_cannot_install(self):
        self.lock('alpha==1.0', 'beta==1.0')
        report = self.review('alpha', '2.0')
        compatibility = report['releases']['2.0']['compatibility']
        self.assertEqual(compatibility['status'], 'cannot_install')
        self.assertIn('No solution found', compatibility['reason'])

    def test_invalid_target(self):
        self.lock('alpha==1.0')
        self.assertEqual(self.review('alpha', '1.0', code=1)['status'], 'invalid_target')
        self.assertEqual(self.review('alpha', '7.0', code=1)['status'], 'invalid_target')

    def test_no_newer_release(self):
        self.lock('beta==2.0')
        self.assertEqual(self.review('beta')['status'], 'no_newer_release')
        self.assertEqual(self.review('beta', 'bump')['status'], 'no_next_release')

    def test_unusable_lock_is_unverified(self):
        self.write({'pyproject.toml': '[project]\ndependencies = ["alpha==1.0"]'})
        self.assertIn('uv.lock is missing', self.review('alpha', code=1)['reason'])
        self.lock('alpha==1.0')
        self.write(
            {'pyproject.toml': ((self.project / 'pyproject.toml').read_text().replace('alpha==1.0', 'alpha==1.1'))}
        )
        self.assertEqual(self.review('alpha', code=1)['status'], 'unverified')

    def test_package_absent_from_lock_is_unverified(self):
        self.lock('beta==1.0')
        self.assertIn('No unique registry version', self.review('alpha', code=1)['reason'])


class RequirementsReview(ReviewCase):
    def compatibility(self, report):
        return report['releases'][report['target_version']]['compatibility']

    def test_next_compatible_skips_conflicting_patch_in_requirements(self):
        self.write({'prod.in': 'alpha==1.0\nbeta==1.0\n', 'prod.txt': 'alpha==1.0\nbeta==1.0\n'})
        self.wheel('alpha', '1.0.1', 'beta>=2')
        self.wheel('alpha', '1.0.2', 'beta')
        report = self.review('alpha', 'next-compatible', '--max-update', 'patch', '--requirements', 'prod.in')
        self.assertEqual(report['target_version'], '1.0.2')
        self.assertEqual(list(report['skipped']), ['1.0.1'])

    def test_companion_cooldown_in_requirements(self):
        self.write(
            {
                'pyproject.toml': '[tool.python-update-clanker]\ncooldown-hours = 24\n',
                'prod.in': 'alpha==1.0\n',
                'prod.txt': 'alpha==1.0\nbeta==1.0\n',
                'dev.in': 'alpha==2.0\n',
                'dev.txt': 'alpha==2.0\nbeta==2.0\n',
            }
        )
        self.uploads['beta', '2.0'] = [datetime.now(timezone.utc).isoformat()]
        args = ('alpha', '2.0', '--requirements', 'dev.in', '--requirements', 'prod.in')
        report = self.review(*args)
        self.assertEqual(report['status'], 'cooldown')
        self.assertIn('beta 2.0', report['reason'])
        self.assertIn('2.0', self.review(*args, '--ignore-cooldown')['releases'])

    def test_bump_relaxes_a_pin_in_an_included_file(self):
        self.write(
            {
                'requirements/prod.in': 'Alpha[fast]==1.0  # keep in step\n',
                'requirements/prod.txt': 'alpha[fast]==1.0  # via -r prod.in\nbeta==1.0\n',
                'requirements/local.in': '-r prod.in\n',
                'requirements/local.txt': f'alpha[fast]==1.0 \\\n    --hash=sha256:{"0" * 64}\nbeta==1.0\n',
            }
        )
        report = self.review('alpha', 'bump', '--requirements', 'requirements/local.in')
        self.assertEqual(report['locked_versions'], {'requirements/local.in': '1.0'})
        self.assertEqual(report['target_version'], '1.1')
        self.assertEqual(
            self.compatibility(report),
            {
                'status': 'compatible',
                'requirements': {
                    'requirements/local.in': {
                        'status': 'compatible',
                        'companion_changes': [],
                        'relaxed_requirements': ['Alpha[fast]==1.0'],
                    }
                },
            },
        )

    def test_default_relaxes_pins_and_reports_companion_changes(self):
        self.write({'base.in': 'alpha==1.0\n', 'base.txt': 'alpha==1.0\nbeta==1.0\n'})
        report = self.review('alpha', '--requirements', 'base.in')
        self.assertEqual(set(report['skipped']), {'3.0'})
        self.assertEqual(report['target_version'], '2.0')
        result = self.compatibility(report)['requirements']['base.in']
        self.assertEqual(result['status'], 'compatible_with_companion_changes')
        self.assertEqual(result['companion_changes'], [{'package': 'beta', 'from': '1.0', 'to': '2.0'}])

    def test_only_explicit_reviews_relax_a_range(self):
        self.write({'base.in': 'alpha<2\n', 'base.txt': 'alpha==1.0\nbeta==1.0\n'})
        report = self.review('alpha', '--requirements', 'base.in')
        self.assertEqual(report['target_version'], '1.1')
        report = self.review('alpha', '2.0', '--requirements', 'base.in')
        result = self.compatibility(report)['requirements']['base.in']
        self.assertEqual(result['relaxed_requirements'], ['alpha<2'])

    def test_transitive_package(self):
        self.write({'base.in': 'alpha==1.0\n', 'base.txt': 'alpha==1.0\nbeta==1.0\n'})
        report = self.review('beta', '--requirements', 'base.in')
        self.assertEqual(report['target_version'], '2.0')
        self.assertEqual(self.compatibility(report)['status'], 'compatible')

    def test_each_file_is_resolved_separately(self):
        self.write(
            {
                'prod.in': 'alpha==1.0\n',
                'prod.txt': 'alpha==1.0\nbeta==1.0\n',
                'dev.in': 'alpha==1.1\nbeta==1.0\n',
                'dev.txt': 'alpha==1.1\nbeta==1.0\n',
                'docs.in': 'beta\n',
                'docs.txt': 'beta==1.0\n',
            }
        )
        files = [argument for name in ('prod.in', 'dev.in', 'docs.in') for argument in ('--requirements', name)]
        report = self.review('alpha', '2.0', *files)
        self.assertEqual(report['locked_versions'], {'prod.in': '1.0', 'dev.in': '1.1', 'docs.in': None})
        self.assertEqual(list(report['releases']), ['1.1', '2.0'])
        compatibility = self.compatibility(report)
        self.assertEqual(compatibility['status'], 'cannot_install')
        self.assertTrue(compatibility['reason'].startswith('dev.in: '))
        self.assertEqual(
            {name: result['status'] for name, result in compatibility['requirements'].items()},
            {
                'prod.in': 'compatible_with_companion_changes',
                'dev.in': 'cannot_install',
                'docs.in': 'not_used',
            },
        )

        # The newest release that works everywhere is the one dev already has.
        report = self.review('alpha', *files)
        self.assertEqual(report['target_version'], '1.1')
        results = self.compatibility(report)['requirements']
        self.assertEqual(results['prod.in']['status'], 'compatible')
        self.assertEqual(results['dev.in'], {'status': 'already_satisfied'})

    def test_divergence_includes_unchanged_transitive_pins(self):
        self.write(
            {
                'prod.in': 'alpha==1.0\n',
                'prod.txt': 'alpha==1.0\nbeta==1.0\n',
                'dev.in': 'alpha==1.1\n',
                'dev.txt': 'alpha==1.1\nbeta==2.0\n',
            }
        )
        files = ('--requirements', 'prod.in', '--requirements', 'dev.in')
        result = self.compatibility(self.review('alpha', '1.1', *files))
        self.assertEqual(result['divergent_versions'], {'beta': {'prod.in': '1.0', 'dev.in': '2.0'}})
        result = self.compatibility(self.review('alpha', '2.0', *files))
        self.assertNotIn('divergent_versions', result)

    def test_file_above_target_keeps_its_version(self):
        self.write(
            {
                'prod.in': 'alpha==1.0\n',
                'prod.txt': 'alpha==1.0\nbeta==2.0\n',
                'dev.in': 'alpha==2.0\n',
                'dev.txt': 'alpha==2.0\nbeta==2.0\n',
            }
        )
        result = self.compatibility(
            self.review('alpha', '1.1', '--requirements', 'prod.in', '--requirements', 'dev.in')
        )
        self.assertEqual(result['divergent_versions'], {'alpha': {'prod.in': '1.1', 'dev.in': '2.0'}})

    def test_file_constrained_by_another_compiled_file(self):
        self.write(
            {
                'prod.in': 'alpha==1.0\n',
                'prod.txt': 'alpha==1.0\nbeta==1.0\n',
                'dev.in': '-c prod.txt\nalpha\n',
                'dev.txt': 'alpha==1.0\nbeta==1.0\n',
            }
        )
        report = self.review('alpha', '2.0', '--requirements', 'prod.in', '--requirements', 'dev.in')
        self.assertEqual(self.compatibility(report)['status'], 'compatible_with_companion_changes')
        report = self.review('alpha', '2.0', '--requirements', 'dev.in', '--requirements', 'prod.in', code=1)
        self.assertIn('List prod.in before dev.in', report['reason'])
        report = self.review('alpha', '2.0', '--requirements', 'dev.in')
        self.assertEqual(self.compatibility(report)['status'], 'cannot_install')

    def test_stale_output_is_unverified(self):
        self.write({'base.in': 'alpha==1.1\n', 'base.txt': 'alpha==1.0\nbeta==1.0\n'})
        report = self.review('alpha', '--requirements', 'base.in', code=1)
        self.assertEqual(report['status'], 'unverified')
        self.assertIn('base.txt differs', report['reason'])
        self.assertIn('alpha', report['reason'])

    def test_packages_that_pip_tools_omits(self):
        self.wheel('setuptools', '80.0')
        self.wheel('gamma', '1.0', 'setuptools')
        self.wheel('gamma', '1.1', 'setuptools')
        self.write({'base.in': 'gamma==1.0\n', 'base.txt': 'gamma==1.0\n'})
        report = self.review('gamma', '--requirements', 'base.in')
        self.assertEqual(self.compatibility(report)['status'], 'compatible')

    def test_interpreter_comes_from_the_compiled_header(self):
        header = '# This file is autogenerated by pip-compile with Python {}\n'
        current = '.'.join(map(str, sys.version_info[:2]))
        pins = 'alpha==1.0\nbeta==1.0\n'
        self.write({'base.in': 'alpha==1.0\n', 'base.txt': header.format(current) + pins})
        report = self.review('alpha', 'bump', '--requirements', 'base.in')
        self.assertTrue(report['python'].startswith(f'{current}.'))
        self.write({'base.txt': header.format('3.99') + pins})
        report = self.review('alpha', 'bump', '--requirements', 'base.in', code=1)
        self.assertIn('3.99', report['reason'])

    def test_unusable_inputs_are_unverified(self):
        self.write(
            {
                'base.in': 'alpha==1.0\n',
                'base.txt': 'alpha==1.0\nbeta==1.0\n',
                'lone.in': 'alpha\n',
                'git.in': '',
                'git.txt': 'alpha @ git+https://example.com/alpha@abc\n',
            }
        )
        for package, name, reason in (
            ('alpha', 'base.txt', 'must be a .in file'),
            ('alpha', '../base.in', 'inside the current directory'),
            ('alpha', 'lone.in', 'must both exist'),
            ('alpha', 'git.in', 'installed from a URL'),
            ('missing', 'base.in', 'not pinned'),
        ):
            with self.subTest(package=package, name=name):
                report = self.review(package, '--requirements', name, code=1)
                self.assertIn(reason, report['reason'])


@unittest.skipIf(MISSING, f'missing {", ".join(MISSING)}; see docs/contributing.md')
class ReleaseNotesTest(unittest.TestCase):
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
            mock.patch.object(reviewer, 'urlopen', urlopen),
            mock.patch.object(reviewer, 'uv_output', lambda *args: json.dumps(content)),
        ):
            return reviewer.release_notes('alpha', [reviewer.Version(v) for v in versions])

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

    def test_heading_formats(self):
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
            with self.subTest(heading=heading):
                notes = reviewer.extract_notes(f'# {heading}\n\nfixed\n', 'alpha', [reviewer.Version('1.2')])
                self.assertEqual(notes['1.2']['status'], 'found')
        for heading in ('Changes', 'Changes since 1.2', 'beta 1.2', '1.2 12/05'):
            with self.subTest(heading=heading):
                notes = reviewer.extract_notes(f'# {heading}\n\nfixed\n', 'alpha', [reviewer.Version('1.2')])
                self.assertEqual(notes['1.2']['status'], 'missing')

    def test_linked_changelog_cites_the_document_containing_the_exact_entry(self):
        stale = '.. _changes_1-1:\n\n1.1\n---\n\n* Older entry.\n'
        current = '.. _changes_1-2:\n\n1.2\n---\n\n    * Current entry.\n'
        link = 'https://example.org/raw/changes.rst'
        notes = self.notes(
            '1.2',
            sources={'https://example.org/latest/changes.html': stale, link: current},
        )
        self.assertEqual(notes['1.2'], {'status': 'found', 'text': '    * Current entry.', 'url': link})

    def test_linked_document_boundaries(self):
        pages = {
            'https://example.org/current': '# 1.2\nFixed the issue.\n',
            'https://example.org/older': 'Historical releases\n\n# 1.1\nOlder entry.\n',
        }
        notes = self.notes('1.1', '1.2', sources=pages)
        self.assertEqual(notes['1.2']['text'], 'Fixed the issue.')
        self.assertEqual(notes['1.2']['url'], 'https://example.org/current')
        self.assertEqual(notes['1.1']['url'], 'https://example.org/older')

    def test_raw_indentation_and_consecutive_rst_targets(self):
        linked = '1.2\n---\n\n    * Fixed.  \n\n.. _older:\n\n.. _changes_1-1:\n\n\n1.1\n---\nOlder.'
        entry = self.notes('1.2', linked=linked)['1.2']
        self.assertEqual(entry, {'status': 'found', 'text': '    * Fixed.  '})

    def test_coverage_7172_keeps_issue_link_and_excludes_next_release_anchor(self):
        # Reduced from coveragepy/coveragepy at tag 7.17.2, CHANGES.rst.
        reference = '.. _issue 2356: https://github.com/coveragepy/coveragepy/issues/2356'
        body = f'- Fixed two regressions. See issue 2356.\n\n{reference}'
        content = (
            '.. _changes_7-17-2:\n\nVersion 7.17.2 — 2026-11-04\n---------------------------\n\n'
            f'{body}\n\n\n'
            '.. _changes_7-17-1:\n\nVersion 7.17.1 — 2026-11-03\n---------------------------\n\n- Older fix.\n'
        )
        notes = reviewer.extract_notes(content, 'coverage', [reviewer.Version('7.17.2')])
        self.assertEqual(notes['7.17.2'], {'status': 'found', 'text': body})

    def test_rst_link_ending_in_colon_is_not_an_anchor(self):
        reference = '.. _example: https://example.org/path:'
        entry = self.notes('1.2', linked=f'# 1.2\n\n{reference}\n\n.. _older:\n\n# 1.1\nOlder.')
        self.assertEqual(entry['1.2']['text'], reference)

    def test_identical_and_conflicting_documents(self):
        pages = {'https://example.org/a': '# 1.2\nFixed.', 'https://example.org/b': '# 1.2\nFixed.'}
        self.assertEqual(self.notes('1.2', sources=pages)['1.2']['url'], 'https://example.org/a')
        pages['https://example.org/b'] = '# 1.2\nDifferent.'
        self.assertEqual(self.notes('1.2', sources=pages)['1.2']['status'], 'suspect')
        notes = self.notes('1.2', sources=pages, files={'alpha-1.2/NEWS': self.CHANGES})
        self.assertEqual(notes['1.2']['file'], 'alpha-1.2/NEWS')

    def test_unusable_source_urls(self):
        for url in ('file:///changes', 'https://', 'https://[broken', 'https://user:password@example.org/'):
            with self.subTest(url=url):
                entry = self.notes('1.2', sources={url: '# 1.2\nFixed.'})['1.2']
                self.assertEqual(entry, {'status': 'found', 'text': 'Fixed.'})

    def test_document_callback_records_redirects_and_cleans_up(self):
        spec = importlib.util.spec_from_file_location('documents', SCRIPT.with_name('changelog_documents.py'))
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
        self.assertEqual(
            documents.fetch_documents(session, urls, get_content),
            [{'url': url + '/final', 'content': url} for url in urls],
        )
        self.assertEqual(session.hooks['response'], [])
        with self.assertRaises(OSError):
            documents.fetch_documents(session, urls, mock.Mock(side_effect=OSError()))
        self.assertEqual(session.hooks['response'], [])

    def test_source_archive_supplies_notes(self):
        for suffix in ('.tar.gz', '.zip'):
            with self.subTest(suffix=suffix):
                notes = self.notes('1.1', '1.2', files={'alpha-1.2/CHANGES.md': self.CHANGES}, suffix=suffix)
                self.assertEqual([entry['status'] for entry in notes.values()], ['found'] * 2)
                self.assertIn('* first', notes['1.1']['text'])
                self.assertNotIn('* first', notes['1.2']['text'])
                self.assertEqual(notes['1.1']['file'], 'alpha-1.2/CHANGES.md')
                self.assertEqual(notes['1.1']['url'], 'https://pypi.org/project/alpha/1.2/#files')

    def test_source_archive_ignores_unrelated_files(self):
        notes = self.notes(
            '1.2',
            files={
                'alpha-1.2/src/alpha/CHANGES.md': self.CHANGES,
                'alpha-1.2/history.py': self.CHANGES,
                'alpha-1.2/newsletter.md': self.CHANGES,
            },
        )
        self.assertEqual(notes['1.2']['status'], 'missing')
        self.assertIn('has no changelog file', notes['1.2']['reason'])

    def test_source_archive_prefers_the_root_changelog(self):
        notes = self.notes(
            '1.1',
            '1.2',
            files={
                'alpha-1.2/docs/changelog.rst': '1.1\n---\n\ndocs\n\n1.2\n---\n\ndocs\n',
                'alpha-1.2/NEWS': '1.2\n---\n\nroot\n',
            },
        )
        self.assertEqual(notes['1.1']['file'], 'alpha-1.2/docs/changelog.rst')
        self.assertEqual(notes['1.2']['file'], 'alpha-1.2/NEWS')

    def test_source_archive_is_the_last_resort(self):
        notes = self.notes('1.2', linked='# 1.2\n\nlinked\n')
        self.assertIn('linked', notes['1.2']['text'])
        self.assertEqual(self.requested, [])

        release = {'body': 'from GitHub', 'html_url': 'https://github.com/a/alpha/releases/v1.2'}
        notes = self.notes(
            '1.2',
            info={'project_urls': {'Source': 'https://github.com/a/alpha'}},
            responses={
                'https://api.github.com/repos/a/alpha/releases/tags/v1.2': json.dumps(release).encode(),
            },
        )
        self.assertEqual(notes['1.2']['text'], 'from GitHub')
        self.assertNotIn('https://pypi.org/pypi/alpha/1.2/json', self.requested)

    def test_missing_notes_explain_each_lookup(self):
        reason = self.notes('1.2')['1.2']['reason']
        self.assertIn("No changelog was found through the project's links.", reason)
        self.assertIn('does not link to a single GitHub repository', reason)
        self.assertIn('no source archive for 1.2', reason)

        reason = self.notes(
            '1.3',
            linked='# 1.2\n',
            files={'alpha-1.3/CHANGES.md': self.CHANGES},
            info={'home_page': 'https://github.com/a/alpha'},
        )['1.3']['reason']
        self.assertIn('No heading matches this version in the linked changelog.', reason)
        self.assertIn('GitHub has no release', reason)
        self.assertIn('No heading matches this version in alpha-1.3/CHANGES.md', reason)

    def test_failed_lookups_are_reported(self):
        entry = self.notes('1.2', files=b'not an archive')['1.2']
        self.assertEqual(entry['status'], 'lookup_failed')
        self.assertIn('Source archive fallback', entry['reason'])

        # A failed GitHub lookup does not stop the source archive from supplying the notes.
        broken = {'https://pypi.org/pypi/alpha/json': OSError('timed out')}
        entry = self.notes('1.2', responses=broken)['1.2']
        self.assertEqual(entry['status'], 'lookup_failed')
        self.assertIn('GitHub fallback: timed out', entry['reason'])
        entry = self.notes('1.2', responses=broken, files={'alpha-1.2/CHANGES.md': self.CHANGES})['1.2']
        self.assertEqual(entry['status'], 'found')

    def github_error_notes(self, code, headers, body=b'', files=None):
        url = 'https://api.github.com/repos/a/alpha/releases/tags/v1.2'
        error = HTTPError(url, code, 'Forbidden' if code == 403 else 'Too Many Requests', headers, io.BytesIO(body))
        info = {'home_page': 'https://github.com/a/alpha'}
        return self.notes('1.2', info=info, responses={url: error}, files=files)['1.2']

    def test_github_rate_limits(self):
        exhausted = {'X-RateLimit-Remaining': '0', 'X-RateLimit-Reset': '1893456000'}
        for code, headers, body, retry in (
            (403, exhausted, b'', 'Retry at 2030-01-01 00:00:00 UTC.'),
            (403, {'retry-after': '90'}, b'', 'Retry after 90 seconds.'),
            (403, {'X-RateLimit-Remaining': '42'}, b'{"message":"You have exceeded a secondary rate limit."}', None),
            (429, {}, b'', None),
            (429, {'X-RateLimit-Remaining': '0', 'X-RateLimit-Reset': 'invalid'}, b'', None),
        ):
            with self.subTest(code=code, headers=headers):
                entry = self.github_error_notes(code, headers, body)
                self.assertEqual(entry['status'], 'lookup_failed')
                self.assertIn('GitHub API rate limit exceeded.', entry['reason'])
                if retry:
                    self.assertIn(retry, entry['reason'])
                else:
                    self.assertNotIn('Retry', entry['reason'])

    def test_github_permission_error(self):
        for body in (b'{"message":"Resource not accessible"}', b'Forbidden'):
            entry = self.github_error_notes(403, {}, body)
            self.assertEqual(entry['status'], 'lookup_failed')
            self.assertIn('HTTP Error 403: Forbidden', entry['reason'])
            self.assertNotIn('rate limit', entry['reason'])

    def test_archive_supplies_notes_after_github_rate_limit(self):
        entry = self.github_error_notes(429, {}, files={'alpha-1.2/CHANGES.md': self.CHANGES})
        self.assertEqual(entry['status'], 'found')
        self.assertEqual(entry['file'], 'alpha-1.2/CHANGES.md')

    def test_download_exceeds_reported_size(self):
        with mock.patch.object(reviewer, 'MAX_SDIST_BYTES', 10):
            notes = self.notes(
                '1.2',
                files=b'small',
                responses={
                    'https://files.example/sdist': b'x' * 11,
                },
            )
        self.assertIn('too large', notes['1.2']['reason'])

    def test_changelog_size_limits(self):
        size = len(self.CHANGES.encode())
        for suffix in ('.tar.gz', '.zip'):
            for count, individual, total, expected in (
                (1, size - 1, size * 2, 'lookup_failed'),
                (2, size, size * 2 - 1, 'lookup_failed'),
                (2, size, size * 2, 'found'),
            ):
                with (
                    self.subTest(suffix=suffix, individual=individual, total=total),
                    mock.patch.object(reviewer, 'MAX_CHANGELOG_BYTES', individual),
                    mock.patch.object(reviewer, 'MAX_TOTAL_CHANGELOG_BYTES', total),
                ):
                    files = {'alpha-1.2/CHANGES.md': self.CHANGES}
                    if count == 2:
                        files['alpha-1.2/docs/NEWS'] = self.CHANGES
                    entry = self.notes('1.2', files=files, suffix=suffix)['1.2']
                    self.assertEqual(entry['status'], expected)
                    if expected == 'lookup_failed':
                        self.assertIn('changelog size limit', entry['reason'])

    def test_oversized_source_archive_is_not_downloaded(self):
        with mock.patch.object(reviewer, 'MAX_SDIST_BYTES', 1):
            notes = self.notes('1.2', files={'alpha-1.2/CHANGES.md': self.CHANGES})
        self.assertIn('too large', notes['1.2']['reason'])
        self.assertNotIn('https://files.example/sdist', self.requested)


if __name__ == '__main__':
    unittest.main()
