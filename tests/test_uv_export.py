"""Structured lock discovery for the consuming interpreter."""

import subprocess
from pathlib import Path

import pytest
from packaging.version import Version
from python_update_clanker.uv_export import LockedEnvironment, active_packages, locked_environment

HEADER = 'lock-version = "1.0"\ncreated-by = "uv"\n'


def entry(version, marker, index='https://pypi.org/simple'):
    return f"""
[[packages]]
name = "alpha"
version = "{version}"
marker = "{marker}"
index = "{index}"
wheels = [{{ url = "{index}/alpha-{version}-py3-none-any.whl", hashes = {{ sha256 = "abc" }} }}]
"""


@pytest.mark.parametrize(('python', 'expected'), [('3.10', '1'), ('3.14', '2')])
def test_selects_target_interpreter_markers(python, expected):
    exported = HEADER + entry('1', "python_version < '3.12'") + entry('2', "python_version >= '3.12'")
    markers = {'python_version': python}
    lock = LockedEnvironment('python', markers, active_packages(exported, markers))
    assert lock.registry_version('alpha') == Version(expected)
    assert lock.registry_version('missing') is None


def test_rejects_multiple_active_sources_even_at_same_version():
    marker = "python_version >= '3.10'"
    exported = HEADER + entry('1', marker) + entry('1', marker, 'https://other.invalid/simple')
    lock = LockedEnvironment('python', {}, active_packages(exported, {}))
    with pytest.raises(ValueError, match='Conflicting active pins'):
        lock.registry_version('alpha')


@pytest.mark.parametrize('bad_export', ['[[', HEADER + '[[packages]]\nname="alpha"', 'lock-version="99"'])
def test_invalid_export_is_a_technical_error(bad_export):
    with pytest.raises(ValueError, match='Invalid pylock'):
        active_packages(bad_export, {})


@pytest.mark.parametrize(
    'source',
    [
        'directory = { path = "../local", editable = true }',
        'archive = { url = "https://example.org/alpha.zip", hashes = { sha256 = "abc" } }',
        'vcs = { type = "git", url = "https://example.org/alpha.git", commit-id = "abc" }',
    ],
)
def test_non_registry_sources_are_not_index_pins(source):
    exported = HEADER + '[[packages]]\nname="alpha"\nversion="1"\n' + source
    lock = LockedEnvironment('python', {}, active_packages(exported, {}))
    assert lock.registry_version('alpha') is None


def test_local_wheel_with_pinned_declaration_is_unsupported(offline_project):
    offline_project.lock('alpha==1.0')
    with Path('pyproject.toml').open('a') as project:
        project.write('\n[tool.uv.sources]\nalpha = {path="../wheels/alpha-1.0-py3-none-any.whl"}\n')
    subprocess.run(['uv', 'lock'], check=True, capture_output=True)
    assert locked_environment(offline=True).registry_version('alpha') is None
    report = offline_project.review('alpha', code=1)
    assert 'No unique registry version' in report['reason']
