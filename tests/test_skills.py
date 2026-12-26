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


def test_script_entry_points_require_shipped_locks():
    for path in (PLUGIN / 'skills').glob('*/SKILL.md'):
        for line in path.read_text().splitlines():
            if 'uv run ' in line and '--script' in line:
                assert 'uv run --no-config --locked --no-build --script' in line
    scripts = [p for p in (PLUGIN / 'bin').glob('*.py') if p.read_text().startswith('# /// script')]
    assert scripts
    for script in scripts:
        assert script.with_suffix('.py.lock').is_file()
