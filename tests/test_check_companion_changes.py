"""Check the companion policy with offline uv locks and review responses."""

import io
import json
import subprocess
import sys
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

import pytest
from jsonschema import Draft202012Validator
from python_update_clanker import check_companion_changes as cli

schema = json.loads((cli.SCHEMAS / 'check-companion-changes.json').read_text())
Draft202012Validator.check_schema(schema)
validator = Draft202012Validator(schema)


class TestCompanionChanges:
    @pytest.fixture(autouse=True)
    def prepare(self, offline_project, monkeypatch):
        self.offline = offline_project
        self.rule = '[tool.python-update-clanker.preapproved-companions]\n'
        self.config = self.rule + 'Psycopg = ["PSYCOPG_binary", "other"]\n'
        self.assessment = dict(
            schema_version='1.1',
            verdict='companion_changes_required',
            reason='Matching binary required.',
            package='psycopg',
            current_version='3.3.9',
            packages={'psycopg': '3.3.10', 'psycopg-binary': '3.3.10'},
            removed_packages=[],
            report='Both packages move from 3.3.9 to 3.3.10.',
        )
        self.before = self.lock('3.3.9')
        self.after = self.lock('3.3.10')
        self.offline.write(
            {
                'pyproject.toml': self.config,
                'uv.lock': self.before,
                'baseline.lock': self.before,
                'scratch.lock': self.after,
            }
        )

    def lock(self, version):
        return f"""version = 1
revision = 5
requires-python = ">=3.10"

[[package]]
name = "psycopg"
version = "{version}"
source = {{ registry = "https://pypi.org/simple" }}
wheels = [{{ url = "https://files.pythonhosted.org/psycopg-{version}.whl" }}]
[package.optional-dependencies]
binary = [{{ name = "psycopg-binary", marker = "implementation_name == 'cpython'" }}]

[[package]]
name = "psycopg-binary"
version = "{version}"
source = {{ registry = "https://pypi.org/simple" }}
wheels = [{{ url = "https://files.pythonhosted.org/binary-{version}.whl" }}]
"""

    def verify(self, eligible=False, package='PSYCOPG'):
        self.offline.write({'review.json': json.dumps(self.assessment)})
        before = self.offline.snapshot()
        args = [
            'check',
            package,
            '--baseline',
            'baseline.lock',
            '--proposed',
            'scratch.lock',
            '--review',
            'review.json',
            '--json',
        ]
        with mock.patch.object(sys, 'argv', args), redirect_stdout(io.StringIO()) as output:
            code = cli.main()
        result = json.loads(output.getvalue())
        validator.validate(result)
        assert self.offline.snapshot() == before
        assert code == (0 if eligible else 1), result
        assert result['eligible'] is eligible
        return result

    @pytest.mark.parametrize('package', ['psycopg', 'psycopg-binary'])
    def test_preapproval_respects_package_limits(self, package):
        self.offline.write(
            {
                'pyproject.toml': self.config + f'[tool.python-update-clanker.allowed-updates]\n{package}="patch"\n',
                'scratch.lock': self.lock('3.4.0'),
            }
        )
        self.assessment['packages'] = {'psycopg': '3.4.0', 'psycopg-binary': '3.4.0'}
        assert 'allowed-updates' in self.verify()['reason']

    def test_range_blocks_companion_approval(self):
        self.offline.write({'pyproject.toml': '[project]\ndependencies = ["alpha>=1"]\n' + self.config})
        assert 'docs/exact-pins.md' in self.verify(False)['reason']

    def test_allowed_subset_and_canonical_names(self):
        result = self.verify(True)
        assert (result['changes']) == (
            [{'package': name, 'from': '3.3.9', 'to': '3.3.10'} for name in self.assessment['packages']]
        )

    def test_invalid_or_missing_config(self, subtests):
        for config in (
            '',
            'invalid',
            'psycopg=[]',
            'psycopg="psycopg-binary"',
            'psycopg=["psycopg"]',
            'psycopg=["other"]',
            'psycopg=["psycopg-binary","psycopg.binary"]',
            'psycopg=["psycopg-binary"]\nPSYCOPG=["other"]',
            'psycopg=["psycopg-binary"]\nother=[123]',
            'psycopg=["psycopg-binary", "*"]',
        ):
            with subtests.test(config=config):
                self.offline.write({'pyproject.toml': self.rule + config})
                self.verify()

    def test_psycopg_tls_finding_cannot_be_overridden(self, subtests):
        # The 3.3.7 SSL directory change warrants review even for an exact pair.
        self.offline.write(
            {'baseline.lock': self.lock('3.3.6'), 'uv.lock': self.lock('3.3.6'), 'scratch.lock': self.lock('3.3.7')}
        )
        self.assessment.update(
            current_version='3.3.6',
            packages={p: '3.3.7' for p in self.assessment['packages']},
            report='The changed SSL directory may break TLS connections.',
            reason='TLS impact unresolved.',
        )
        for verdict in (
            'needs_review',
            'cannot_install',
            'cooldown',
            'technical_error',
            'invalid_target',
            'no_blockers',
        ):
            with subtests.test(verdict=verdict):
                self.assessment['verdict'] = verdict
                self.verify()

    def test_inconsistent_review(self, subtests):
        original = self.assessment
        for changes in (
            dict(current_version=None),
            dict(current_version='3.3.8'),
            dict(package='other'),
            dict(schema_version='1.2'),
            dict(report=''),
            dict(removed_packages=['other']),
            dict(packages={'psycopg': '3.3.10', 'psycopg-binary': '3.3.11'}),
        ):
            with subtests.test(changes=changes):
                self.assessment = original | changes
                self.verify()

    def test_scratch_discrepancies(self, subtests):
        extra = '\n[[package]]\nname="third"\nversion="1"\nsource={ registry="https://pypi.org/simple" }\n'
        for proposed in (
            self.after.replace('cpython', 'pypy'),
            self.after.replace('pypi.org', 'example.org'),
            self.after.replace('files.pythonhosted.org', 'example.org'),
            self.after.replace('3.3.10', '3.3.11', 1),
            self.after + extra,
            self.after.split('[[package]]')[0],
            self.after + self.after[self.after.index('[[package]]') :],
            self.after.replace('>=3.10', '>=3.11'),
            'malformed',
        ):
            with subtests.test(proposed=proposed):
                self.offline.write({'scratch.lock': proposed})
                self.verify()
        self.offline.write({'scratch.lock': self.after, 'uv.lock': self.before + '\n'})
        self.verify()

    def test_mismatched_baseline_or_downgrade(self):
        for old in (self.before.replace('3.3.9', '3.3.8', 1), self.lock('3.3.11')):
            self.offline.write({'baseline.lock': old, 'uv.lock': old})
            self.assessment['current_version'] = '3.3.11' if '3.3.11' in old else '3.3.9'
            self.verify()

    def test_all_changed_companions_must_be_reviewed_and_allowed(self):
        def extra(version):
            return f'\n[[package]]\nname="other"\nversion="{version}"\nsource={{registry="https://pypi.org/simple"}}\n'

        before = self.before + extra('3.3.9')
        after = self.after + extra('3.3.10')
        self.offline.write({'baseline.lock': before, 'uv.lock': before, 'scratch.lock': after})
        self.verify()
        self.assessment['packages']['other'] = '3.3.10'
        self.verify(True)
        self.offline.write({'pyproject.toml': self.rule + 'psycopg=["psycopg-binary"]'})
        self.verify()

    def test_addition_removal_and_mismatched_companion_baseline(self):
        incomplete = self.before.rsplit('[[package]]', 1)[0]
        self.offline.write({'baseline.lock': incomplete, 'uv.lock': incomplete})
        self.verify()
        mismatched = self.before.replace('version = "3.3.9"', 'version = "3.3.8"').replace('3.3.8', '3.3.9', 1)
        self.offline.write({'baseline.lock': mismatched, 'uv.lock': mismatched})
        self.verify()
        self.offline.write({'baseline.lock': self.before, 'uv.lock': self.before, 'scratch.lock': incomplete})
        self.verify()

    def test_real_uv_lockstep(self):
        self.offline.wheel('client', '1.0', 'binary==1.0')
        self.offline.wheel('binary', '1.0')
        self.offline.write(
            {
                'pyproject.toml': '[project]\nname="app"\nversion="1"\nrequires-python=">=3.10"\n'
                'dependencies=["client==1.0"]\n' + self.rule + 'client=["binary"]\n'
            }
        )
        Path('uv.lock').unlink()
        subprocess.run(['uv', 'lock'], check=True, capture_output=True)
        baseline = Path('uv.lock').read_text()
        self.offline.wheel('client', '1.1', 'binary==1.1')
        self.offline.wheel('binary', '1.1')
        original = Path('pyproject.toml').read_text()
        self.offline.write({'pyproject.toml': original.replace('client==1.0', 'client==1.1')})
        subprocess.run(['uv', 'lock', '--upgrade-package', 'client==1.1'], check=True, capture_output=True)
        self.offline.write(
            {
                'pyproject.toml': original,
                'baseline.lock': baseline,
                'scratch.lock': Path('uv.lock').read_text(),
                'uv.lock': baseline,
            }
        )
        self.assessment.update(
            package='client',
            current_version='1.0',
            packages={'client': '1.1', 'binary': '1.1'},
            report='Upgrade client and binary to 1.1.',
        )
        self.verify(True, 'client')
        scratch = Path('scratch.lock').read_text()
        assert 'specifier = "==1.1"' in scratch
        self.offline.write({'scratch.lock': scratch.replace('specifier = "==1.1"', 'specifier = ">=1.1"')})
        self.verify(False, 'client')
