"""Exercise the library CLI against local uv projects."""

import json
from pathlib import Path

import pytest
from python_update_clanker.cli import main


@pytest.fixture
def library(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)

    def run(*args, code=0):
        status = main(['library', *args])
        output = capsys.readouterr().out
        assert status == code, output
        return json.loads(output)

    return run


def test_inspect(library):
    text = """[project]
name = "My_lib"
requires-python = ">=3.10"
dependencies = ["example[x]>=1,!=2,<3; python_version >= '3.10'", "example==0.9; python_version < '3.10'"]
[project.optional-dependencies]
web = ["Django~=5.2"]
[dependency-groups]
test = ["pytest", {include-group="lint"}]
lint = ["ruff"]
"""
    Path('pyproject.toml').write_text(text)
    result = library('inspect')
    assert result['name'] == 'my-lib'
    assert len(result['runtime']) == 2
    assert result['runtime'][0]['extras'] == ['x']
    assert result['runtime'][0]['marker']
    assert result['optional'][0]['specifier'] == '~=5.2'
    assert [r['name'] for r in result['development']] == ['pytest', 'ruff']
    assert Path('pyproject.toml').read_text() == text
    assert not Path('uv.lock').exists()


@pytest.mark.parametrize('bad', ['dynamic=["dependencies"]', 'dependencies=[42]', '[tool.uv.workspace]\nmembers=[]'])
def test_invalid_library(library, bad):
    Path('pyproject.toml').write_text('[project]\nname="demo"\n' + bad)
    assert library('inspect', code=1)['status'] == 'error'


def test_irregular_matrix_and_selected_extra(library, monkeypatch):
    from python_update_clanker import library_project as lib

    monkeypatch.setattr(lib, 'uv_output', lambda *args: args[-1])
    monkeypatch.setattr(lib, 'probe_environment', lambda v: dict(python_version=v, python_full_version=v + '.1'))
    Path('pyproject.toml').write_text("""[project]
name="demo"
requires-python=">=3.10"
dependencies=["old; python_version < '3.12'"]
[project.optional-dependencies]
web=["Django>=5.2,<7"]
""")
    rows = library('matrix', '--extra', 'web', '--environment', '3.10:5.2', '--environment', '3.14:6.0')['environments']
    assert [row['environment'] for row in rows] == ['3.10:5.2', '3.14:6.0']
    assert len(rows[0]['requirements']) == 2
    assert rows[1]['requirements'] == ['Django>=5.2,<7']
    assert 'requires-python' in library('matrix', '--environment', '3.9', code=1)['reason']
    assert 'Django conflicts' in library('matrix', '--extra', 'web', '--environment', '3.14:4.2', code=1)['reason']


def test_installed_python_matrix(library):
    import sys

    minor = f'{sys.version_info.major}.{sys.version_info.minor}'
    Path('pyproject.toml').write_text('[project]\nname="demo"')
    assert library('matrix', '--environment', minor)['environments'][0]['django'] is None
    for extra in [['--environment', minor], ['--extra', 'missing'], ['--environment', '3.11.0:5']]:
        assert library('matrix', '--environment', minor, *extra, code=1)['status'] == 'error'


@pytest.fixture
def local_library(offline_project, capsys):
    import sys

    py = f'{sys.version_info.major}.{sys.version_info.minor}'
    offline_project.wheel('django', '4.2')
    offline_project.wheel('django', '5.2')
    offline_project.wheel('addon', '1.0', 'django<5')
    offline_project.wheel('addon', '2.0', 'django>=4')
    offline_project.wheel('addon', '3.0rc1')
    offline_project.write(
        {
            'pyproject.toml': """[project]
name="demo"
version="1"
requires-python=">=3.10"
dependencies=["Django>=4", "addon>=1,<4"]
[project.optional-dependencies]
web=["beta>=1"]
[dependency-groups]
test=["alpha==1"]
"""
        }
    )

    def run(operation, *args, code=0):
        status = main(['library', operation, '--environment', py + ':4.2', '--environment', py + ':5.2', *args])
        output = capsys.readouterr().out
        assert status == code, output
        return json.loads(output)

    return run


def test_candidates_are_per_row(local_library):
    rows = local_library('candidates', '--extra', 'web')['environments']
    assert rows[0]['versions'] == {'addon': '1.0', 'django': '4.2', 'beta': '1.0'}
    assert rows[1]['versions'] == {'addon': '2.0', 'django': '5.2', 'beta': '1.0'}
    assert not Path('uv.lock').exists()


def test_unsatisfiable_candidate(local_library):
    path = Path('pyproject.toml')
    path.write_text(path.read_text().replace('addon>=1,<4', 'addon<2'))
    assert ':5.2' in local_library('candidates', code=1)['reason']


def test_common_floor_is_resolved_across_rows(local_library):
    result = local_library('minimums')
    assert result['minimums'] == {'django': '4.2', 'addon': '2.0'}
    assert result['initial'][0]['versions']['addon'] == '1.0'
    assert [r['versions']['addon'] for r in result['environments']] == ['2.0', '2.0']
    assert [r['versions']['django'] for r in result['environments']] == ['4.2', '5.2']


def test_recheck_with_diagnosed_floor(local_library):
    result = local_library('minimums', '--floor', 'addon>1')
    assert 'requested bound' in result['reasons']['addon']
    assert result['initial'][0]['versions']['addon'] == '2.0'
    for invalid in ['unknown>=1', 'addon==2', 'addon>=3']:
        assert local_library('minimums', '--floor', invalid, code=1)['status'] == 'error'


def test_incompatible_common_floor(offline_project, local_library):
    offline_project.wheel('addon', '2.1', 'django>=5')
    path = Path('pyproject.toml')
    path.write_text(path.read_text().replace('addon>=1,<4', 'addon>=1,!=2.0,<4'))
    assert 'conditional requirements' in local_library('minimums', code=1)['reason']


def test_review_and_apply(local_library, monkeypatch):
    from packaging.version import Version
    from python_update_clanker import library_changes

    monkeypatch.setattr(library_changes, 'published_releases', lambda name: {Version('1.5'): []})
    monkeypatch.setattr(library_changes, 'release_notes', lambda name, versions: {str(v): 'notes' for v in versions})
    path = Path('pyproject.toml')
    before = path.read_bytes()
    result = local_library('propose', '--notes')
    assert result['status'] == 'preview'
    assert result['release_notes']['addon'] == {'1.5': 'notes', '2.0': 'notes'}
    assert path.read_bytes() == before
    assert 'addon>=2.0,<4' in result['diff']
    assert local_library('propose', '--approve', result['approval'])['status'] == 'applied'
    assert 'addon>=2.0,<4' in path.read_text()
    assert not Path('uv.lock').exists()
    assert local_library('propose')['status'] == 'unchanged'


def test_reject_stale_approval(local_library):
    token = local_library('propose')['approval']
    path = Path('pyproject.toml')
    current = path.read_bytes() + b'# unrelated\n'
    path.write_bytes(current)
    assert 'changed' in local_library('propose', '--approve', token, code=1)['reason']
    assert path.read_bytes() == current


def test_preview_preserves_lock_until_approved(local_library):
    import subprocess

    subprocess.run(['uv', 'lock'], check=True)
    before = Path('uv.lock').read_bytes()
    result = local_library('propose')
    assert Path('uv.lock').read_bytes() == before
    assert 'uv.lock' in result['diff']
    assert local_library('propose', '--approve', result['approval'])['status'] == 'applied'
    subprocess.run(['uv', 'lock', '--check'], check=True)


def test_preserve_other_bounds_and_marker():
    from packaging.requirements import Requirement
    from packaging.version import Version
    from python_update_clanker.library_changes import raise_bound
    from python_update_clanker.library_project import Declaration

    text = "My.Lib[x]~=1.1,!=1.4 ; python_version >= '3.10'"
    edited = raise_bound(Declaration('test', 0, text, Requirement(text)), Version('1.3'))
    assert edited == "My.Lib[x]>=1.3,!=1.4,~=1.1 ; python_version >= '3.10'"


def test_verify_both_boundaries(local_library):
    proposal = local_library('propose')
    local_library('propose', '--approve', proposal['approval'])
    command = "from importlib.metadata import version;print(version('alpha'));assert version('addon')=='2.0'"
    result = local_library('verify', '--group', 'test', '--', '-c', command)
    assert [r['mode'] for r in result['checks']] == ['minimum', 'latest'] * 2
    assert all(r['output_tail'].strip() == '1.0' for r in result['checks'])
    assert [r['installed']['django'] for r in result['checks']] == ['4.2', '4.2', '5.2', '5.2']
    assert not Path('.venv').exists()


def test_runtime_failure_and_unverified_floor(local_library):
    result = local_library('verify', '--', '-c', 'raise SystemExit(7)', code=1)
    assert result['status'] == 'incomplete'
    for row in result['checks']:
        if row['mode'] == 'minimum' and row['environment'].endswith(':5.2'):
            assert row['status'] == 'error'
            assert 'advertised minimum' in row['reason']
        else:
            assert row['status'] == 'failed'
            assert row['exit_code'] == 7


def test_verify_needs_explicit_command(local_library):
    assert 'test arguments' in local_library('verify', code=1)['reason']


def test_plain_library_can_fail_only_at_lower_bound(offline_project, capsys):
    import sys

    Path('pyproject.toml').write_text('[project]\nname="demo"\nversion="1"\ndependencies=["beta>=1"]')
    minor = f'{sys.version_info.major}.{sys.version_info.minor}'
    cmd = "from importlib.metadata import version;assert version('beta')=='2.0'"
    assert main(['library', 'verify', '--environment', minor, '--', '-c', cmd]) == 1
    low, high = json.loads(capsys.readouterr().out)['checks']
    assert (low['installed'], low['status']) == ({'beta': '1.0'}, 'failed')
    assert (high['installed'], high['status']) == ({'beta': '2.0'}, 'passed')


def test_conditional_django_minimum(tmp_path, monkeypatch):
    from packaging.version import Version
    from python_update_clanker.library_changes import changes
    from python_update_clanker.library_project import Environment, inspect_library
    from python_update_clanker.library_resolver import Plan, Resolution

    monkeypatch.chdir(tmp_path)
    source = b"""[project]
name="demo"
dependencies=[
    "Django>=4; python_version < '3.12'",
    "Django>=5; python_version >= '3.12'",
]
"""
    Path('pyproject.toml').write_bytes(source)
    early, late = inspect_library().entries
    rows = [
        Resolution(Environment('3.10:4.2', '', '4.2', {}, [early]), {'django': Version('4.2')}, ''),
        Resolution(Environment('3.12:5.2', '', '5.2', {}, [late]), {'django': Version('5.2')}, ''),
    ]
    plan = Plan(rows, rows, {'django': Version('4.2')}, {'django': '3.10:4.2'})
    _, edits = changes(source, plan)
    assert [edit['target'] for edit in edits] == ['4.2', '5.2']
    assert '3.12:5.2' in edits[1]['reason']
