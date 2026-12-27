"""Public command names and argument validation."""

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
