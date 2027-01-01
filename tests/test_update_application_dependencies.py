"""Exercise the application update CLI using uv and offline wheels."""

import json
import subprocess
import sys
from pathlib import Path

import pytest
from python_update_clanker import update_application_dependencies as cli
from python_update_clanker.cli import main


@pytest.fixture
def invoke(capsys):
    def call(*args, code=0):
        status = main(args)
        result = json.loads(capsys.readouterr().out)
        assert status == code, result
        return result

    return call


@pytest.fixture
def proposal(offline_project, invoke):
    offline_project.lock('alpha==1.0')

    def make(target='1.1', **changes):
        review = dict(
            schema_version='2.0',
            verdict='no_blockers',
            reason='Reviewed',
            package='alpha',
            locked_version='1.0',
            packages={'alpha': target},
            removed_packages=[],
            report='Update alpha',
        )
        review.update(changes)
        path = offline_project.base / 'review.json'
        path.write_text(json.dumps(review))
        return ('direct', 'alpha', target, '--review', str(path), '--baseline', invoke('baseline')['baseline'])

    return make


def test_version_transition_requires_fresh_dependency_approval(proposal, offline_project, invoke):
    previous = proposal()
    approval = invoke(*previous)['approval']
    minor = f'{sys.version_info.major}.{sys.version_info.minor}'
    project = cli.PROJECT.read_text().replace(f'=={minor}.*', f'>={minor}')
    offline_project.write({'pyproject.toml': project})
    subprocess.run(['uv', 'lock'], check=True, capture_output=True)
    after_transition = offline_project.snapshot()

    rejected = invoke(*previous, '--approve', approval, code=1)
    assert 'Stale baseline' in rejected['reason']
    assert offline_project.snapshot() == after_transition

    current = proposal()
    preview = invoke(*current)
    assert preview['approval'] != approval
    assert invoke(*current, '--approve', approval, code=1)['status'] == 'error'
    assert offline_project.snapshot() == after_transition
    assert invoke(*current, '--approve', preview['approval'])['status'] == 'applied'
    assert f'>={minor}' in cli.PROJECT.read_text()
    subprocess.run(['uv', 'lock', '--check'], check=True, capture_output=True)


def test_outdated_lock_stops_baseline_without_writing(offline_project, invoke):
    offline_project.lock('alpha==1.0')
    with (offline_project.base / 'uv.toml').open('a') as config:
        config.write('exclude-newer = "3 days"\n')
    offline_project.write({'notes.txt': 'unrelated work'})
    before = offline_project.snapshot()
    result = invoke('baseline', code=1)
    assert 'needs to be updated' in result['reason']
    assert 'baseline' not in result
    assert offline_project.snapshot() == before

    subprocess.run(['uv', 'lock'], check=True, capture_output=True)
    assert invoke('baseline')['baseline']


def test_preview_then_apply(proposal, offline_project, invoke):
    args = proposal()
    before = offline_project.snapshot()
    result = invoke(*args)
    assert result['status'] == 'preview'
    assert result['auto_eligible']
    assert 'alpha==1.1' in result['diff']
    assert offline_project.snapshot() == before
    assert invoke(*args, '--auto-approve', result['approval'])['status'] == 'applied'
    assert 'alpha==1.1' in cli.PROJECT.read_text()
    subprocess.run(['uv', 'lock', '--check'], check=True, capture_output=True)
    assert 'Stale' in invoke(*args, code=1)['reason']


def test_pin_preserves_markers_extras_and_groups():
    data = b"""[project]
dependencies = ["Alpha[fast] == 1.0 ; python_version >= '3.10'"] # keep
[project.optional-dependencies]
all = ["alpha==1.0"]
[dependency-groups]
tests = ["ALPHA==1.0", "beta==1.0"]
dev = [{include-group = "tests"}]
[tool.uv]
constraint-dependencies = ["alpha>=1.0"]
"""
    expected = (
        data.replace(b' == 1.0', b' == 1.1').replace(b'alpha==1.0', b'alpha==1.1').replace(b'ALPHA==1.0', b'ALPHA==1.1')
    )
    assert cli.change_pin(data, 'alpha', '1.0', '1.1') == expected


@pytest.mark.parametrize('which', ['pyproject.toml', 'uv.lock', 'review.json'])
def test_stale_approval_does_not_overwrite_edits(which, proposal, offline_project, invoke):
    args = proposal()
    token = invoke(*args)['approval']
    path = offline_project.base / which if which == 'review.json' else Path(which)
    path.write_text(path.read_text() + '\n')
    before = offline_project.snapshot()
    invoke(*args, '--approve', token, code=1)
    assert offline_project.snapshot() == before


@pytest.mark.parametrize('failure', ['write', 'validation'])
def test_rollback_restores_only_this_turn(proposal, offline_project, invoke, monkeypatch, failure):
    args = proposal()
    token = invoke(*args)['approval']
    before = offline_project.snapshot()
    replace = cli.replace_file
    uv = cli.uv_output

    def write(path, data):
        if path == cli.LOCK and failure == 'write':
            raise OSError('simulated write failure')
        replace(path, data)

    def validate(*args):
        if failure == 'validation' and 'alpha==1.1' in cli.PROJECT.read_text():
            raise ValueError('simulated validation failure')
        return uv(*args)

    monkeypatch.setattr(cli, 'replace_file', write)
    monkeypatch.setattr(cli, 'uv_output', validate)
    assert 'simulated' in invoke(*args, '--approve', token, code=1)['reason']
    assert offline_project.snapshot() == before


def test_unexpected_companion_requires_manual_approval(proposal, offline_project, invoke):
    offline_project.lock('alpha==1.0', 'beta==1.0')
    offline_project.lock('alpha==1.0')
    args = proposal('2.0')
    before = offline_project.snapshot()
    result = invoke(*args)
    assert not result['auto_eligible']
    assert 'beta' in result['diff']
    assert any('differ' in issue for issue in result['findings'])
    invoke(*args, '--auto-approve', result['approval'], code=1)
    assert offline_project.snapshot() == before
    assert invoke(*args, '--approve', result['approval'])['status'] == 'applied'


@pytest.mark.parametrize(
    'changes',
    [
        {'verdict': 'cooldown'},
        {'verdict': 'technical_error'},
        {'report': ''},
        {'package': 'beta'},
        {'locked_version': '0.9'},
        {'packages': {'alpha': '1.2'}},
    ],
)
def test_bad_proposals_never_write(changes, proposal, offline_project, invoke):
    args = proposal(**changes)
    before = offline_project.snapshot()
    assert invoke(*args, code=1)['status'] == 'error'
    assert offline_project.snapshot() == before


def test_needs_review_cannot_auto_apply(proposal, invoke):
    args = proposal(verdict='needs_review')
    result = invoke(*args)
    assert not result['auto_eligible']
    invoke(*args, '--auto-approve', result['approval'], code=1)


def test_update_limit_rechecked(proposal, invoke):
    with cli.PROJECT.open('a') as project:
        project.write('[tool.python-update-clanker.allowed-updates]\nalpha="patch"\n')
    assert 'policy' in invoke(*proposal(), code=1)['reason']


def test_batch_requires_approval_and_only_changes_lock(offline_project, invoke):
    offline_project.lock('alpha==1.0', 'beta==1.0')
    offline_project.lock('alpha==1.0')
    args = ('batch', '--baseline', invoke('baseline')['baseline'])
    before = offline_project.snapshot()
    preview = invoke(*args)
    assert preview['status'] == 'preview'
    assert not preview['auto_eligible']
    assert 'beta' in preview['diff']
    assert offline_project.snapshot() == before
    invoke(*args, '--approve', 'incorrect', code=1)
    assert offline_project.snapshot() == before
    assert invoke(*args, '--approve', preview['approval'])['status'] == 'applied'
    assert cli.PROJECT.read_bytes() == before[cli.PROJECT]
    _, packages = cli.read_lock(cli.LOCK.read_bytes())
    assert packages['alpha']['version'] == '1.0'
    assert packages['beta']['version'] == '2.0'


def test_batch_excludes_all_direct_groups(offline_project, invoke):
    offline_project.lock('alpha==1.0')
    with cli.PROJECT.open('a') as project:
        project.write('[dependency-groups]\ndev=["beta==1.0"]\n')
    subprocess.run(['uv', 'lock'], check=True, capture_output=True)
    assert invoke('batch', '--baseline', invoke('baseline')['baseline'])['status'] == 'unchanged'


def test_batch_rejects_marker_changes():
    data = b"""[[package]]
name="alpha"
version="1"
source={registry="https://example.org/simple"}
resolution-markers=["python_version > '3.10'"]
"""
    with pytest.raises(ValueError, match='resolution markers'):
        cli.check_direct_pins(data, data.replace(b'3.10', b'3.11'), {'alpha'})


def test_separate_companion_opt_in(offline_project, proposal, invoke):
    offline_project.wheel('client', '1.0', 'binary==1.0')
    offline_project.wheel('client', '1.1', 'binary==1.1')
    offline_project.wheel('binary', '1.0')
    offline_project.wheel('binary', '1.1')
    offline_project.lock('client==1.0')
    with cli.PROJECT.open('a') as project:
        project.write('[tool.python-update-clanker.preapproved-companions]\nclient=["binary"]\n')
    params = proposal(
        package='client', packages={'client': '1.1', 'binary': '1.1'}, verdict='companion_changes_required'
    )
    args = ('direct', 'client', *params[2:])
    assert not invoke(*args)['auto_eligible']
    result = invoke(*args, '--allow-companions')
    assert result['auto_eligible'], result
    invoke(*args, '--allow-companions', '--auto-approve', result['approval'])


def test_changed_resolution_invalidates_approval(proposal, offline_project, invoke, monkeypatch):
    args = proposal()
    preview = invoke(*args)
    before = offline_project.snapshot()
    resolve = cli.resolve

    def different_output(root, files, updated, updates):
        after = resolve(root, files, updated, updates)
        after[cli.LOCK] += b'\n# regenerated\n'
        return after

    monkeypatch.setattr(cli, 'resolve', different_output)
    assert 'proposal changed' in invoke(*args, '--approve', preview['approval'], code=1)['reason']
    assert offline_project.snapshot() == before


def test_rollback_preserves_concurrent_edits(proposal, invoke, monkeypatch):
    args = proposal()
    preview = invoke(*args)
    previous = cli.LOCK.read_bytes()
    uv = cli.uv_output

    def concurrent_edit(*args):
        if 'alpha==1.1' in cli.PROJECT.read_text():
            with cli.PROJECT.open('a') as project:
                project.write('# concurrent edit\n')
            raise ValueError('validation failed')
        return uv(*args)

    monkeypatch.setattr(cli, 'uv_output', concurrent_edit)
    result = invoke(*args, '--approve', preview['approval'], code=1)
    assert 'Could not safely restore pyproject.toml' in result['reason']
    assert cli.PROJECT.read_text().endswith('# concurrent edit\n')
    assert cli.LOCK.read_bytes() == previous


def test_addition_and_removal_require_approval(proposal, offline_project, invoke):
    offline_project.wheel('gamma', '1.0')
    offline_project.wheel('alpha', '4.0', 'gamma')
    args = proposal(
        '4.0',
        verdict='companion_changes_required',
        packages={'alpha': '4.0', 'gamma': '1.0'},
        removed_packages=['beta'],
    )
    result = invoke(*args, '--allow-companions')
    assert not result['auto_eligible']
    assert not any('differ from the review' in item for item in result['findings'])
    invoke(*args, '--approve', result['approval'])
    _, packages = cli.read_lock(cli.LOCK.read_bytes())
    assert 'gamma' in packages
    assert 'beta' not in packages
