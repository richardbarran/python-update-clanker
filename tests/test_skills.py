import json
import re
import subprocess
import sys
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


def test_coordinator_links_to_packaged_instructions():
    skills = PLUGIN / 'skills'
    coordinator = skills / 'maintain-project'
    instructions = (coordinator / 'SKILL.md').read_text(encoding='utf-8')
    links = re.findall(r'\[([\w-]+)\]\(([^)]+/SKILL.md)\)', instructions)
    assert {name for name, _ in links} == {
        'change-supported-versions',
        'run-pyupgrade',
        'run-django-upgrade',
        'scan-deprecations',
        'fix-deprecations',
        'update-application-dependencies',
        'review-dependency-update',
        'update-library-dependencies',
    }
    for name, relative_path in links:
        target = (coordinator / relative_path).resolve()
        assert target == skills / name / 'SKILL.md'
        assert f'name: {name}' in target.read_text(encoding='utf-8').splitlines()


def test_version_change_entry_points():
    skills = PLUGIN / 'skills'
    planner = skills / 'change-supported-versions' / 'SKILL.md'
    metadata, body = planner.read_text(encoding='utf-8').split('---')[1:3]
    assert 'disable-model-invocation: true' in metadata.splitlines()
    assert 'read-only' in body
    instructions = (skills / 'maintain-project/SKILL.md').read_text(encoding='utf-8')
    scope, remaining = instructions.split('## Routine application maintenance')
    maintenance, upgrade = remaining.split('## Application upgrade')
    link = '../change-supported-versions/SKILL.md'
    assert link in scope
    assert link not in maintenance
    planning, execution = upgrade.split('**Apply one stage.**')
    assert link in planning
    assert link in execution
    assert 'manual approval' in execution
    assert '](references/apply.md)' in body


def test_upgrade_stage_order():
    instructions = (PLUGIN / 'skills/maintain-project/SKILL.md').read_text(encoding='utf-8')
    upgrade = instructions.split('## Application upgrade')[1].split('### Compatibility blockers')[0]
    steps = re.split(r'^\d+\. ', upgrade, flags=re.MULTILINE)[1:]
    assert [re.findall(r'\[([\w-]+)\]\([^)]*/SKILL.md\)', step) for step in steps] == [
        ['change-supported-versions'],
        ['change-supported-versions'],
        [],
        ['update-application-dependencies'],
        ['run-pyupgrade', 'run-django-upgrade'],
        ['scan-deprecations', 'fix-deprecations'],
        [],
    ]
    assert '../change-supported-versions/references/apply.md' in steps[2]
    assert 'return to step 2' in steps[-1]


def test_version_change_verification_commands(offline_project, monkeypatch):
    procedure = (PLUGIN / 'skills/change-supported-versions/references/apply.md').read_text(encoding='utf-8')
    commands = [
        ['uv', 'lock', '--check'],
        ['uv', 'sync', '--locked'],
        ['uv', 'run', '--no-sync', 'python', '--version'],
    ]
    assert '\n'.join(' '.join(command) for command in commands) in procedure
    environment = offline_project.base / 'custom-env'
    monkeypatch.setenv('UV_PROJECT_ENVIRONMENT', str(environment))
    monkeypatch.setenv('UV_OFFLINE', '1')
    monkeypatch.delenv('VIRTUAL_ENV', raising=False)
    offline_project.lock('alpha==1.0')
    before = offline_project.snapshot()
    for command in commands:
        result = subprocess.run(command, check=True, capture_output=True, text=True)
    assert result.stdout.startswith(f'Python {sys.version_info.major}.{sys.version_info.minor}.')
    assert (environment / 'pyvenv.cfg').is_file()
    assert offline_project.snapshot() == before


def test_coordinator_maintenance_order():
    instructions = (PLUGIN / 'skills/maintain-project/SKILL.md').read_text(encoding='utf-8')
    maintenance = instructions.split('## Routine application maintenance')[1].split('### Update boundary')[0]
    assert re.findall(r'\[([\w-]+)\]\([^)]*/SKILL.md\)', maintenance) == [
        'run-pyupgrade',
        'run-django-upgrade',
        'scan-deprecations',
        'fix-deprecations',
        'update-application-dependencies',
    ]
    assert 'If dependencies changed, repeat step 2' in maintenance


def test_runtime_project_matches_plugin_versions():
    project = tomlkit.parse((PLUGIN / 'pyproject.toml').read_text())['project']
    assert (PLUGIN / 'uv.lock').is_file()
    for platform in ['.claude-plugin', '.codex-plugin']:
        manifest = json.loads((PLUGIN / platform / 'plugin.json').read_text())
        assert project['version'] == manifest['version']


def test_dependency_skills_use_the_packaged_launcher():
    assert (PLUGIN / 'bin/dependency_update.py').is_file()
    for skill, commands in [
        ('update-application-dependencies', ['baseline', 'list', 'direct', 'batch']),
        (
            'update-library-dependencies',
            [f'library {step}' for step in ('inspect', 'matrix', 'candidates', 'minimums', 'propose', 'verify')],
        ),
        ('review-dependency-update', ['review', 'check-companions']),
    ]:
        instructions = (PLUGIN / 'skills' / skill / 'SKILL.md').read_text()
        for command in commands:
            assert f'python3 "$plugin/bin/dependency_update.py" {command}' in instructions
