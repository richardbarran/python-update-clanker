"""Review upgrades with the real uv resolver and an offline directory of wheels."""

import io
import json
import subprocess
import sys
from contextlib import redirect_stdout
from unittest import mock
from zipfile import ZipFile

import pytest
from python_update_clanker import review_package_update as reviewer


class OfflineProject:
    def __init__(self, tmp_path, monkeypatch):
        self.base = tmp_path
        self.wheels = self.base / 'wheels'
        self.wheels.mkdir()
        self.project = self.base / 'project'
        self.project.mkdir()
        config = self.base / 'uv.toml'
        config.write_text(f'no-index = true\nfind-links = [{json.dumps(str(self.wheels))}]\n')

        environment = {
            'UV_CONFIG_FILE': str(config),
            'UV_CACHE_DIR': str(self.base / 'cache'),
            'UV_PYTHON': sys.executable,
        }
        for key, value in environment.items():
            monkeypatch.setenv(key, value)
        self.uploads = {}
        monkeypatch.setattr(reviewer, 'published_releases', self.published)
        monkeypatch.setattr(
            reviewer,
            'release_notes',
            lambda name, versions: {str(version): {'status': 'found'} for version in versions},
        )
        monkeypatch.chdir(self.project)

        # alpha 2 needs a newer beta, and alpha 3 needs a beta that does not exist.
        self.wheel('alpha', '1.0', 'beta')
        self.wheel('alpha', '1.1', 'beta')
        self.wheel('alpha', '2.0', 'beta>=2')
        self.wheel('alpha', '3.0', 'beta>=9')
        self.wheel('beta', '1.0')
        self.wheel('beta', '2.0')

    def wheel(self, name, version, *requirements, requires_python=None):
        metadata = f'Metadata-Version: 2.1\nName: {name}\nVersion: {version}\n'
        if requires_python:
            metadata += f'Requires-Python: {requires_python}\n'
        metadata += ''.join(f'Requires-Dist: {requirement}\n' for requirement in requirements)
        info = f'{name}-{version}.dist-info'
        with ZipFile(self.wheels / f'{name}-{version}-py3-none-any.whl', 'w') as archive:
            archive.writestr(f'{info}/METADATA', metadata)
            archive.writestr(
                f'{info}/WHEEL',
                'Wheel-Version: 1.0\nGenerator: test\nRoot-Is-Purelib: true\nTag: py3-none-any\n',
            )
            archive.writestr(f'{info}/RECORD', '')

    def published(self, name):
        versions = {}
        for path in self.wheels.glob(f'{name}-*'):
            version = path.name.split('-')[1]
            versions[reviewer.Version(version)] = self.uploads.get((name, version), ['2000-01-01T00:00:00Z'])
        return versions

    def write(self, files):
        for name, text in files.items():
            path = self.project / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)

    def snapshot(self):
        return {path.relative_to(self.project): path.read_bytes() for path in self.project.rglob('*') if path.is_file()}

    def review(self, *args, code=0):
        """Run the CLI and check that it leaves the target project untouched."""
        before = self.snapshot()
        output = io.StringIO()
        with mock.patch.object(sys, 'argv', ['review', *args]), redirect_stdout(output):
            result = reviewer.main()
        assert result == code, output.getvalue()
        assert self.snapshot() == before
        return json.loads(output.getvalue())

    def lock(self, *dependencies):
        """Lock the project, keeping versions from an earlier lock where they still fit."""
        version = '.'.join(map(str, sys.version_info[:2]))
        self.write(
            {
                'pyproject.toml': (
                    '[project]\nname = "target"\nversion = "0"\n'
                    f'requires-python = "=={version}.*"\ndependencies = {json.dumps(dependencies)}\n'
                )
            }
        )
        subprocess.run(['uv', 'lock'], check=True, capture_output=True)


@pytest.fixture
def offline_project(tmp_path, monkeypatch):
    return OfflineProject(tmp_path, monkeypatch)
