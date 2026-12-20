"""Check the published response contract against the skill and its examples."""

import importlib.util
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / 'plugins/python-update-clanker'


@unittest.skipUnless(importlib.util.find_spec('jsonschema'), 'see docs/contributing.md')
class ReviewSchema(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from jsonschema import Draft202012Validator

        path = PLUGIN / 'schemas/review-package-update.json'
        schema = json.loads(path.read_text(encoding='utf-8'))
        Draft202012Validator.check_schema(schema)
        cls.validator = Draft202012Validator(schema)
        doc = (ROOT / 'docs/review-package-update.md').read_text(encoding='utf-8')
        cls.examples = [json.loads(block) for block in re.findall(r'```json\n(.*?)\n```', doc, re.S)]

    def test_examples_cover_all_verdicts(self):
        skill = (PLUGIN / 'skills/review-package-update/SKILL.md').read_text(encoding='utf-8')
        self.assertIn('--json', skill)
        self.assertIn('../../schemas/review-package-update.json', skill)
        verdicts = self.validator.schema['properties']['verdict']['enum']
        self.assertCountEqual([example['verdict'] for example in self.examples], verdicts)
        for example in self.examples:
            with self.subTest(verdict=example['verdict']):
                self.validator.validate(example)
                self.assertIn(example['verdict'], skill)
                self.assertTrue(example['packages'].keys().isdisjoint(example['removed_packages']))
                if example['packages']:
                    self.assertIn(example['package'], example['packages'])

    def test_invalid_responses(self):
        valid = next(item for item in self.examples if item['verdict'] == 'no_blockers')
        for field in valid:
            with self.subTest(missing=field):
                self.assertFalse(self.validator.is_valid({k: v for k, v in valid.items() if k != field}))
        for change in (
            {'schema_version': '2.0'},
            {'extra': True},
            {'reason': '  '},
            {'verdict': 'unknown'},
            {'report': ''},
            {'current_version': 1},
            {'packages': {}},
            {'packages': {'alpha': 2}},
            {'removed_packages': ['beta']},
            {'verdict': 'companion_changes_required'},
        ):
            with self.subTest(change=change):
                self.assertFalse(self.validator.is_valid({**valid, **change}))
