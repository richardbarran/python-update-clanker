from pathlib import Path
import unittest


PLUGIN = Path(__file__).resolve().parents[1] / "plugins" / "python-update-clanker"


class SkillInstructions(unittest.TestCase):
    def test_all_skills_link_to_shared_writing_rules(self):
        rules = PLUGIN / "WRITING.md"
        self.assertTrue(rules.is_file())
        skills = list((PLUGIN / "skills").glob("*/SKILL.md"))
        self.assertTrue(skills)
        for skill in skills:
            with self.subTest(skill=skill.parent.name):
                self.assertIn("](../../WRITING.md)", skill.read_text(encoding="utf-8"))
