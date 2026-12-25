"""Exercise both project formats with offline package data."""

import io
import json
import sys
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

import list_candidates as cli
import pytest
import review_package_update as helper
from jsonschema import Draft202012Validator
from packaging.version import Version

schema = json.loads((Path(helper.__file__).parents[1] / 'schemas/list-candidates.json').read_text())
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
        with mock.patch.object(sys, 'argv', ['list_candidates.py', *args]), redirect_stdout(io.StringIO()) as output:
            assert cli.main() == code
        if '--json' not in args:
            return output.getvalue()
        report = json.loads(output.getvalue())
        validator.validate(report)
        return report['results']

    def test_range_stops_listing_before_export(self):
        self.offline.write({'pyproject.toml': '[project]\ndependencies = ["alpha==1", "beta>=1"]'})
        with mock.patch.object(cli, 'uv_output') as uv, redirect_stderr(io.StringIO()) as errors:
            with pytest.raises(SystemExit) as failure:
                self.run_cli('--uv', '--json', '--cooldown-hours', '1')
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
        assert '| alpha | 1.0 | 1.0.1 | patch |' in self.run_cli()

    def test_cooldown(self):
        self.offline.write(
            {
                'requirements.in': 'alpha>=1',
                'requirements.txt': 'alpha==1.0',
                'pyproject.toml': '[tool.python-update-clanker]\ncooldown-hours=24',
            }
        )
        self.releases[Version('2')] = [datetime.now(timezone.utc).isoformat()]
        (row,) = self.run_cli('--json', '--mode', 'latest')
        assert (row['target'], row['update_type'], row['within_constraints']) == ('1.1', 'minor', True)
        assert self.run_cli('--json', '--mode', 'latest', '--cooldown-hours', '999999')[0]['status'] == 'cooldown'
        self.releases[Version('1.0.1')] = [None]
        assert self.run_cli('--json', code=1)[0]['status'] == 'technical_error'

    def test_conflicting_direct_bounds(self):
        self.offline.write({'prod.in': 'alpha<2', 'prod.txt': 'alpha==1', 'dev.in': 'alpha>=2', 'dev.txt': 'alpha==2'})
        (row,) = self.run_cli('--json', code=1)
        assert row['status'] == 'conflict'
        assert row['sources'] == ['dev.txt', 'prod.txt']
        self.lookup.assert_not_called()

    def test_different_transitive_locks(self):
        self.offline.write(
            {
                'prod.in': 'alpha',
                'prod.txt': 'alpha==1\ngamma==1',
                'dev.in': 'beta\n-c limits.txt',
                'limits.txt': 'alpha<1.1',
                'dev.txt': 'alpha==1.1\nbeta==2',
                'test.in': 'beta',
                'test.txt': 'alpha==1\nbeta==2',
            }
        )
        rows = self.run_cli('--json')
        assert [(r['package'], r['current_version']) for r in rows] == [('alpha', '1'), ('beta', '2')]
        assert rows[0]['sources'] == ['prod.txt']
        assert rows[1]['sources'] == ['dev.txt', 'test.txt']
        assert rows[1]['status'] == 'up_to_date'
        assert self.lookup.call_count == 2

    def test_distinct_direct_pins_with_compatible_declarations(self):
        self.offline.write(
            {'prod.in': 'alpha>=1', 'prod.txt': 'alpha==1', 'dev.in': 'alpha<2', 'dev.txt': 'alpha==1.1'}
        )
        rows = self.run_cli('--json')
        assert [(r['current_version'], r['sources']) for r in rows] == [('1.1', ['dev.txt']), ('1', ['prod.txt'])]
        self.lookup.assert_called_once_with('alpha')

    def test_included_compiled_file_only_adds_direct_packages(self):
        self.offline.write(
            {
                'base.in': 'alpha',
                'base.txt': 'alpha==1\nbeta==2',
                'dev.in': '-r base.txt',
                'dev.txt': 'alpha==1\nbeta==2',
            }
        )
        (row,) = self.run_cli('--json', '--requirements', 'dev.in')
        assert row['package'] == 'alpha'
        assert not row['within_constraints']
        self.lookup.assert_called_once_with('alpha')

    def test_includes_constraints_and_errors(self):
        self.offline.write(
            {
                'prod.in': '-r base.in\n-c limits.txt\nbeta @ https://example.com/a.whl\ngamma',
                'base.in': 'alpha; python_version > "2"\nother; python_version < "2"',
                'limits.txt': 'alpha<2\nextra==1',
                'prod.txt': 'alpha==1\nextra==1\ngamma==1',
            }
        )
        self.lookup.side_effect = [self.releases, OSError('timed out')]
        rows = self.run_cli('--requirements', 'prod.in', '--json', '--mode', 'latest', code=1)
        assert [r['status'] for r in rows] == ['candidate', 'unsupported', 'technical_error']
        assert not rows[0]['within_constraints']
        assert 'timed out' in rows[2]['reason']

    def test_fully_transitive_and_editable(self):
        self.offline.write(
            {'requirements.in': '-e git+https://example.com/a.git#egg=alpha', 'requirements.txt': 'beta==1.0'}
        )
        (row,) = self.run_cli('--json')
        assert row['status'] == 'unsupported'
        self.lookup.assert_not_called()

    def test_ambiguous_inputs(self):
        self.offline.write({'uv.lock': '', 'prod.in': 'alpha', 'prod.txt': 'alpha==1'})
        with pytest.raises(SystemExit) as caught, redirect_stderr(io.StringIO()):
            self.run_cli('--json')
        assert caught.value.code == 2
