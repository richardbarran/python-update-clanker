"""Exercise uv candidate discovery with offline package data."""

import io
import json
import subprocess
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

import pytest
from jsonschema import Draft202012Validator
from packaging.version import Version
from python_update_clanker import list_candidates as cli
from python_update_clanker import review_dependency_update as helper
from python_update_clanker.cli import main

schema = json.loads(
    (Path(__file__).resolve().parents[1] / 'plugins/python-update-clanker' / 'schemas/list-candidates.json').read_text()
)
Draft202012Validator.check_schema(schema)
validator = Draft202012Validator(schema, format_checker=Draft202012Validator.FORMAT_CHECKER)


class TestCandidates:
    @pytest.fixture(autouse=True)
    def prepare(self, offline_project, monkeypatch):
        self.offline = offline_project
        self.releases = {Version(v): ['2020-01-01T00:00:00Z'] for v in ['1.0.1', '1.1', '2', '3rc1', '4+local']}
        self.lookup = mock.Mock(return_value=self.releases)
        monkeypatch.setattr(helper, 'published_releases', self.lookup)

    def run_cli(self, *args, code=0):
        with redirect_stdout(io.StringIO()) as output:
            assert main(['list', *args]) == code
        if '--json' not in args:
            return output.getvalue()
        report = json.loads(output.getvalue())
        validator.validate(report)
        return report['results']

    def test_range_stops_listing_before_export(self):
        self.offline.write({'pyproject.toml': '[project]\ndependencies = ["alpha==1", "beta>=1"]'})
        with mock.patch.object(cli, 'locked_environment') as uv, redirect_stderr(io.StringIO()) as errors:
            with pytest.raises(SystemExit) as failure:
                self.run_cli('--uv', '--json')
        assert failure.value.code == 2
        assert 'beta>=1' in errors.getvalue()
        assert 'docs/exact-pins.md' in errors.getvalue()
        uv.assert_not_called()
        self.lookup.assert_not_called()

    def test_uv(self):
        self.offline.lock('alpha==1.0')
        lock = Path('uv.lock').read_bytes()
        (row,) = self.run_cli('--json')
        assert (row['package'], row['target'], row['update_type']) == ('alpha', '1.0.1', 'patch')
        assert not row['within_constraints']
        assert self.run_cli('--mode', 'latest', '--json')[0]['update_type'] == 'major'
        assert Path('uv.lock').read_bytes() == lock
        report = self.run_cli()
        assert '| Dependency | Locked version | Target version | Update type |' in report
        assert '| alpha | 1.0 | 1.0.1 | patch |' in report

    def configure(self, settings):
        with (self.offline.base / 'uv.toml').open('a') as config:
            config.write(settings + '\n')
        subprocess.run(['uv', 'lock'], check=True, capture_output=True)

    def test_native_cooldown(self):
        self.offline.lock('alpha==1.0')
        self.configure('exclude-newer = "1 day"')
        self.releases[Version('2')] = [datetime.now(timezone.utc).isoformat()]
        (row,) = self.run_cli('--json', '--mode', 'latest')
        assert row['target'] == '1.1'
        assert row['exclude_newer']
        self.releases = {version: self.releases[Version('2')] for version in self.releases}
        self.lookup.return_value = self.releases
        assert self.run_cli('--json', '--mode', 'latest')[0]['status'] == 'cooldown'
        self.releases[Version('1.0.1')] = [None]
        assert self.run_cli('--json', code=1)[0]['status'] == 'technical_error'

    @pytest.mark.parametrize(
        ('override', 'status'),
        [('false', 'candidate'), ('"1 hour"', 'candidate'), ('"1999-12-31T23:59:59Z"', 'cooldown')],
    )
    def test_package_cutoff(self, override, status):
        self.offline.lock('alpha==1.0')
        self.configure(f'exclude-newer="1998-01-01T00:00:00Z"\nexclude-newer-package={{Alpha={override}}}')
        (row,) = self.run_cli('--json')
        assert row['status'] == status
        assert (row['exclude_newer'] is None) == (override == 'false')

    def test_absolute_cutoff(self):
        self.offline.lock('alpha==1.0')
        self.configure('exclude-newer="2000-01-01T02:00:00+02:00"')
        (row,) = self.run_cli('--json')
        assert row['exclude_newer'] == '2000-01-01T00:00:00+00:00'
        assert row['status'] == 'cooldown'

    def test_uv_settings_warning_stops_discovery_and_review(self, monkeypatch):
        self.offline.lock('alpha==1.0')
        monkeypatch.delenv('UV_CONFIG_FILE')
        with Path('pyproject.toml').open('a') as project:
            project.write('[tool.uv]\nexclude-newer="broken"\n')
        with redirect_stderr(io.StringIO()) as errors, pytest.raises(SystemExit) as caught:
            self.run_cli('--json')
        assert caught.value.code == 2
        assert 'settings' in errors.getvalue()
        assert 'settings' in self.offline.review('alpha', code=1)['reason']
        self.lookup.assert_not_called()

    def test_removed_override(self):
        with pytest.raises(SystemExit) as caught:
            self.run_cli('--cooldown-hours', '72')
        assert caught.value.code == 2

    def test_stale_cutoff(self):
        self.offline.lock('alpha==1.0')
        with (self.offline.base / 'uv.toml').open('a') as config:
            config.write('exclude-newer="3 days"\n')
        with pytest.raises(SystemExit) as caught:
            self.run_cli('--json')
        assert caught.value.code == 2
        self.lookup.assert_not_called()

    def test_uv_ignores_legacy_requirements(self):
        self.offline.lock('alpha==1.0')
        self.offline.write({'prod.in': 'beta', 'prod.txt': 'beta==1.0'})
        (row,) = self.run_cli('--json')
        assert row['package'] == 'alpha'
        assert row['sources'] == ['uv.lock']

    def test_legacy_selector_rejected(self):
        with pytest.raises(SystemExit) as caught:
            self.run_cli('--requirements', 'prod.in')
        assert caught.value.code == 2
        self.lookup.assert_not_called()

    def test_conflicting_constraint_and_inactive_marker(self):
        inputs = [('alpha==1.0', False), ('alpha>=2', True), ("beta==1.0; python_version < '2'", False)]
        self.offline.lock('alpha==1.0')
        with mock.patch.object(cli, 'direct_inputs', return_value=inputs):
            (row,) = self.run_cli('--json', code=1)
        assert row['status'] == 'conflict'
        self.lookup.assert_not_called()

    @pytest.mark.parametrize('metadata', [False, True])
    def test_requirements_only_project_gets_migration_guidance(self, metadata):
        self.offline.write({'requirements.in': 'alpha', 'requirements.txt': 'alpha==1.0'})
        if metadata:
            self.offline.write({'pyproject.toml': '[tool.ruff]'})
        with redirect_stderr(io.StringIO()) as errors, pytest.raises(SystemExit) as caught:
            self.run_cli('--json')
        assert caught.value.code == 2
        assert 'legacy-pip-tools.md' in errors.getvalue()
        assert 'legacy-pip-tools.md' in self.offline.review('alpha', code=1)['reason']
        self.lookup.assert_not_called()

    @pytest.mark.parametrize(('limit', 'target'), [('patch', '1.0.1'), ('minor', '1.1'), (None, '2')])
    def test_latest_obeys_update_policy(self, limit, target):
        self.offline.lock('alpha==1.0')
        rule = f'alpha="{limit}"' if limit else 'beta="patch"'
        with Path('pyproject.toml').open('a') as project:
            project.write(f'[tool.python-update-clanker.allowed-updates]\n{rule}\n')
        (row,) = self.run_cli('--mode', 'latest', '--json')
        assert row['target'] == target

    @pytest.mark.parametrize('mode', ['next', 'latest'])
    def test_no_allowed_upgrade(self, mode):
        self.offline.lock('alpha==1.0')
        with Path('pyproject.toml').open('a') as project:
            project.write('[tool.python-update-clanker.allowed-updates]\nalpha="patch"\n')
        del self.releases[Version('1.0.1')]
        (row,) = self.run_cli('--mode', mode, '--json')
        assert row['status'] == 'up_to_date'
        assert 'patch' in row['reason']

    @pytest.mark.parametrize(
        'rule',
        [
            'Beta="patch"',
            'my_pkg="minor"',
            '"foo.bar"="patch"',
            'foo--bar="minor"',
            'beta="major"',
            'beta=false',
            'beta=["minor"]',
        ],
    )
    def test_invalid_policy_stops_before_discovery(self, rule):
        self.offline.lock('alpha==1.0')
        with Path('pyproject.toml').open('a') as project:
            project.write(f'[tool.python-update-clanker.allowed-updates]\n{rule}\n')
        with redirect_stderr(io.StringIO()) as errors, pytest.raises(SystemExit) as caught:
            self.run_cli('--json')
        assert caught.value.code == 2
        assert 'allowed-updates' in errors.getvalue()
        assert 'allowed-updates' in self.offline.review('alpha', code=1)['reason']
        self.lookup.assert_not_called()
