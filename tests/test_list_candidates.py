"""Exercise both project formats with offline package data."""

import importlib.util
import io
import json
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

import test_review_package_update as review

HAS_SCHEMA = importlib.util.find_spec('jsonschema') is not None
if not review.MISSING and HAS_SCHEMA:
    with mock.patch.object(sys, 'path', [str(review.SCRIPT.parent), *sys.path]):
        import list_candidates as cli
        import review_package_update as helper
    from jsonschema import Draft202012Validator
    from packaging.version import Version

    schema = json.loads((review.SCRIPT.parents[1] / 'schemas/list-candidates.json').read_text())
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema, format_checker=Draft202012Validator.FORMAT_CHECKER)


@unittest.skipUnless(HAS_SCHEMA, 'see docs/contributing.md')
class Candidates(review.ReviewCase):
    def setUp(self):
        super().setUp()
        self.releases = {Version(v): ['2020-01-01T00:00:00Z'] for v in ['1.0.1', '1.1', '2', '3rc1', '4+local']}
        self.lookup = mock.Mock(return_value=self.releases)
        self.start(mock.patch.object(helper, 'published_releases', self.lookup))

    def run_cli(self, *args, code=0):
        with mock.patch.object(sys, 'argv', ['list_candidates.py', *args]), redirect_stdout(io.StringIO()) as output:
            self.assertEqual(cli.main(), code)
        if '--json' not in args:
            return output.getvalue()
        report = json.loads(output.getvalue())
        validator.validate(report)
        return report['results']

    def test_range_stops_listing_before_export(self):
        self.write({'pyproject.toml': '[project]\ndependencies = ["alpha==1", "beta>=1"]'})
        with mock.patch.object(cli, 'uv_output') as uv, redirect_stderr(io.StringIO()) as errors:
            with self.assertRaises(SystemExit) as failure:
                self.run_cli('--uv', '--json', '--cooldown-hours', '1')
        self.assertEqual(failure.exception.code, 2)
        self.assertIn('beta>=1', errors.getvalue())
        self.assertIn('docs/exact-pins.md', errors.getvalue())
        uv.assert_not_called()
        self.lookup.assert_not_called()

    def test_uv(self):
        review.UvProjectReview.lock(self, 'alpha==1.0')
        lock = Path('uv.lock').read_bytes()
        (row,) = self.run_cli('--json')
        self.assertEqual((row['package'], row['target'], row['update_type']), ('alpha', '1.0.1', 'patch'))
        self.assertFalse(row['within_constraints'])
        self.assertEqual(self.run_cli('--mode', 'latest', '--json')[0]['update_type'], 'major')
        self.assertEqual(Path('uv.lock').read_bytes(), lock)
        self.assertIn('| alpha | 1.0 | 1.0.1 | patch |', self.run_cli())

    def test_cooldown(self):
        self.write(
            {
                'requirements.in': 'alpha>=1',
                'requirements.txt': 'alpha==1.0',
                'pyproject.toml': '[tool.python-update-clanker]\ncooldown-hours=24',
            }
        )
        self.releases[Version('2')] = [datetime.now(timezone.utc).isoformat()]
        (row,) = self.run_cli('--json', '--mode', 'latest')
        self.assertEqual((row['target'], row['update_type'], row['within_constraints']), ('1.1', 'minor', True))
        self.assertEqual(
            self.run_cli('--json', '--mode', 'latest', '--cooldown-hours', '999999')[0]['status'], 'cooldown'
        )
        self.releases[Version('1.0.1')] = [None]
        self.assertEqual(self.run_cli('--json', code=1)[0]['status'], 'technical_error')

    def test_conflicting_direct_bounds(self):
        self.write({'prod.in': 'alpha<2', 'prod.txt': 'alpha==1', 'dev.in': 'alpha>=2', 'dev.txt': 'alpha==2'})
        (row,) = self.run_cli('--json', code=1)
        self.assertEqual(row['status'], 'conflict')
        self.assertEqual(row['sources'], ['dev.txt', 'prod.txt'])
        self.lookup.assert_not_called()

    def test_different_transitive_locks(self):
        self.write(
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
        self.assertEqual([(r['package'], r['current_version']) for r in rows], [('alpha', '1'), ('beta', '2')])
        self.assertEqual(rows[0]['sources'], ['prod.txt'])
        self.assertEqual(rows[1]['sources'], ['dev.txt', 'test.txt'])
        self.assertEqual(rows[1]['status'], 'up_to_date')
        self.assertEqual(self.lookup.call_count, 2)

    def test_distinct_direct_pins_with_compatible_declarations(self):
        self.write({'prod.in': 'alpha>=1', 'prod.txt': 'alpha==1', 'dev.in': 'alpha<2', 'dev.txt': 'alpha==1.1'})
        rows = self.run_cli('--json')
        self.assertEqual(
            [(r['current_version'], r['sources']) for r in rows], [('1.1', ['dev.txt']), ('1', ['prod.txt'])]
        )
        self.lookup.assert_called_once_with('alpha')

    def test_included_compiled_file_only_adds_direct_packages(self):
        self.write(
            {
                'base.in': 'alpha',
                'base.txt': 'alpha==1\nbeta==2',
                'dev.in': '-r base.txt',
                'dev.txt': 'alpha==1\nbeta==2',
            }
        )
        (row,) = self.run_cli('--json', '--requirements', 'dev.in')
        self.assertEqual(row['package'], 'alpha')
        self.assertFalse(row['within_constraints'])
        self.lookup.assert_called_once_with('alpha')

    def test_includes_constraints_and_errors(self):
        self.write(
            {
                'prod.in': '-r base.in\n-c limits.txt\nbeta @ https://example.com/a.whl\ngamma',
                'base.in': 'alpha; python_version > "2"\nother; python_version < "2"',
                'limits.txt': 'alpha<2\nextra==1',
                'prod.txt': 'alpha==1\nextra==1\ngamma==1',
            }
        )
        self.lookup.side_effect = [self.releases, OSError('timed out')]
        rows = self.run_cli('--requirements', 'prod.in', '--json', '--mode', 'latest', code=1)
        self.assertEqual([r['status'] for r in rows], ['candidate', 'unsupported', 'technical_error'])
        self.assertFalse(rows[0]['within_constraints'])
        self.assertIn('timed out', rows[2]['reason'])

    def test_fully_transitive_and_editable(self):
        self.write({'requirements.in': '-e git+https://example.com/a.git#egg=alpha', 'requirements.txt': 'beta==1.0'})
        (row,) = self.run_cli('--json')
        self.assertEqual(row['status'], 'unsupported')
        self.lookup.assert_not_called()

    def test_ambiguous_inputs(self):
        self.write({'uv.lock': '', 'prod.in': 'alpha', 'prod.txt': 'alpha==1'})
        with self.assertRaises(SystemExit) as caught, redirect_stderr(io.StringIO()):
            self.run_cli('--json')
        self.assertEqual(caught.exception.code, 2)
