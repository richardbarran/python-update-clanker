"""Public command names and argument validation."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from python_update_clanker.cli import main


@pytest.mark.parametrize('command', ['list', 'review', 'check-companions', 'baseline', 'direct', 'batch'])
def test_command_help(command, capsys):
    with pytest.raises(SystemExit) as result:
        main([command, '--help'])
    assert result.value.code == 0
    assert f'dependency-update {command}' in capsys.readouterr().out


@pytest.mark.parametrize('args', [[], ['unknown'], ['review', 'django', 'bump', '--max-update', 'patch']])
def test_invalid_command(args, capsys):
    with pytest.raises(SystemExit) as result:
        main(args)
    assert result.value.code == 2
    assert 'dependency-update' in capsys.readouterr().err


def test_bootstrap_preserves_arguments_project_and_exit_status(tmp_path, monkeypatch):
    plugin = Path(__file__).resolve().parents[1] / 'plugins/python-update-clanker'
    bootstrap = plugin / 'bin/dependency_update.py'
    fake_uv = tmp_path / 'uv'
    fake_uv.write_text(
        f'#!{sys.executable}\n'
        'from pathlib import Path\n'
        'import sys, json, os\n'
        'print(json.dumps([str(Path.cwd()), os.getenv("UV_CONFIG_FILE"), sys.argv[1:]]))\n'
        'sys.exit(7)\n'
    )
    fake_uv.chmod(0o755)
    monkeypatch.setenv('PATH', str(tmp_path))
    monkeypatch.setenv('UV_CONFIG_FILE', '/app/uv.toml')
    args = ['direct', 'demo', '2', '--review', 'my report.json', '--baseline', 'token']
    result = subprocess.run([sys.executable, bootstrap, *args], cwd=tmp_path, text=True, capture_output=True)
    assert result.returncode == 7, result.stderr
    cwd, config, command = json.loads(result.stdout)
    assert config == '/app/uv.toml'
    assert command[command.index('--config-file') + 1] == os.devnull
    assert Path(cwd) == tmp_path.resolve()
    assert command[0] == 'run'
    assert {'--locked', '--no-build', '--isolated', '--no-python-downloads'} <= set(command)
    assert command[command.index('--project') + 1] == str(plugin)
    assert command[command.index('dependency-update') + 1 :] == args


def test_bootstrap_reports_missing_uv(tmp_path, monkeypatch):
    bootstrap = Path(__file__).resolve().parents[1] / 'plugins/python-update-clanker/bin/dependency_update.py'
    monkeypatch.setenv('PATH', str(tmp_path))
    result = subprocess.run([sys.executable, bootstrap], capture_output=True, text=True)
    assert result.returncode == 1
    assert 'uv on PATH' in result.stderr
