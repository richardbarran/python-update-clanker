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
