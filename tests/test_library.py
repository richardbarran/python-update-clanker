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
