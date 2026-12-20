import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RECORDER = Path(__file__).resolve().parents[1] / 'plugins/python-update-clanker/bin/scan_deprecations.py'


class ScanDeprecationsTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def cli(self, mode, *args):
        return subprocess.run(
            [sys.executable, str(RECORDER), mode, '--output-dir', '.scan', *args],
            cwd=self.root,
            capture_output=True,
            text=True,
        )

    def render(self):
        return self.cli(
            'report',
            '--output',
            'report.md',
            '--revision',
            'example-revision',
            '--test-command',
            'python -m unittest discover',
        )

    def test_records_stack_and_groups_repeated_warnings(self):
        (self.root / 'test_sample.py').write_text(
            'import unittest, warnings\n'
            'class Sample(unittest.TestCase):\n'
            '    def test_old_call(self):\n'
            '        for _ in range(3):\n'
            "            warnings.warn('old API', DeprecationWarning)\n",
            encoding='utf-8',
        )
        result = self.cli('record', '--', '-m', 'unittest', 'discover')
        self.assertEqual(result.returncode, 0, result.stderr)
        raw = (self.root / '.scan/warnings.jsonl').read_text(encoding='utf-8')
        occurrences = [json.loads(line) for line in raw.splitlines()]
        self.assertEqual(len(occurrences), 3)
        self.assertEqual(occurrences[0]['site'], ['test_sample.py', 5])
        self.assertEqual(occurrences[0]['test'], 'test_sample.Sample.test_old_call')
        self.assertGreater(len(occurrences[0]['stack']), 1)

        result = self.render()
        self.assertEqual(result.returncode, 0, result.stderr)
        report = (self.root / 'report.md').read_text(encoding='utf-8')
        self.assertTrue(
            report.startswith(
                '# Deprecation report\n\n'
                'Report generated with [python-update-clanker]'
                '(https://github.com/richardbarran/python-update-clanker)\n'
            )
        )
        self.assertIn('Occurrences: 3', report)
        self.assertEqual(report.count('test_sample.py:5'), 1)

    def test_failed_run_keeps_raw_records_and_blocks_report(self):
        (self.root / 'test_sample.py').write_text(
            'import unittest, warnings\n'
            'class Sample(unittest.TestCase):\n'
            '    def test_failure(self):\n'
            "        warnings.warn('pending', PendingDeprecationWarning)\n"
            "        self.fail('failed')\n",
            encoding='utf-8',
        )
        result = self.cli('record', '--', '-m', 'unittest', 'discover')
        self.assertNotEqual(result.returncode, 0)
        raw = (self.root / '.scan/warnings.jsonl').read_text(encoding='utf-8')
        self.assertIn('PendingDeprecationWarning', raw)
        self.assertNotEqual(self.render().returncode, 0)
        self.assertFalse((self.root / 'report.md').exists())
