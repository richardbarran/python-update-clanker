import json
from pathlib import Path

import tomlkit

PLUGIN = Path(__file__).resolve().parents[1] / 'plugins' / 'python-update-clanker'


class TestSkillInstructions:
    def test_all_skills_link_to_shared_writing_rules(self, subtests):
        rules = PLUGIN / 'WRITING.md'
        assert rules.is_file()
        skills = list((PLUGIN / 'skills').glob('*/SKILL.md'))
        assert skills
        for skill in skills:
            with subtests.test(skill=skill.parent.name):
                assert '](../../WRITING.md)' in skill.read_text(encoding='utf-8')


def test_runtime_project_matches_plugin_versions():
    project = tomlkit.parse((PLUGIN / 'pyproject.toml').read_text())['project']
    assert (PLUGIN / 'uv.lock').is_file()
    for platform in ['.claude-plugin', '.codex-plugin']:
        manifest = json.loads((PLUGIN / platform / 'plugin.json').read_text())
        assert project['version'] == manifest['version']
