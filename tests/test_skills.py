from pathlib import Path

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
