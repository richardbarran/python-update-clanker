"""Check the published response contract against the skill and its examples."""

import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / 'plugins/python-update-clanker'


class TestReviewSchema:
    @pytest.fixture(autouse=True)
    def prepare(self):
        from jsonschema import Draft202012Validator

        path = PLUGIN / 'schemas/review-dependency-update.json'
        schema = json.loads(path.read_text(encoding='utf-8'))
        Draft202012Validator.check_schema(schema)
        self.validator = Draft202012Validator(schema)
        doc = (ROOT / 'docs/review-dependency-update.md').read_text(encoding='utf-8')
        self.examples = [json.loads(block) for block in re.findall(r'```json\n(.*?)\n```', doc, re.S)]

    def test_examples_cover_all_verdicts(self, subtests):
        skill = (PLUGIN / 'skills/review-dependency-update/SKILL.md').read_text(encoding='utf-8')
        assert '--json' in skill
        assert '../../schemas/review-dependency-update.json' in skill
        verdicts = self.validator.schema['properties']['verdict']['enum']
        assert sorted([example['verdict'] for example in self.examples]) == sorted(verdicts)
        for example in self.examples:
            with subtests.test(verdict=example['verdict']):
                self.validator.validate(example)
                assert example['verdict'] in skill
                assert example['packages'].keys().isdisjoint(example['removed_packages'])
                if example['packages']:
                    assert example['package'] in example['packages']

    def test_invalid_responses(self, subtests):
        valid = next(item for item in self.examples if item['verdict'] == 'no_blockers')
        for field in valid:
            with subtests.test(missing=field):
                assert not self.validator.is_valid({k: v for (k, v) in valid.items() if k != field})
        for change in (
            {'schema_version': '1.1'},
            {'extra': True},
            {'reason': '  '},
            {'verdict': 'unknown'},
            {'report': ''},
            {'locked_version': 1},
            {'packages': {}},
            {'packages': {'alpha': 2}},
            {'removed_packages': ['beta']},
            {'verdict': 'companion_changes_required'},
        ):
            with subtests.test(change=change):
                assert not self.validator.is_valid({**valid, **change})
