"""Review upgrades with the real uv resolver and an offline directory of wheels."""

from contextlib import redirect_stdout
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest import mock
from zipfile import ZipFile


SCRIPT = (
    Path(__file__).resolve().parents[1]
    / "plugins/python-update-clanker/bin/review_package_update.py"
)
MISSING = [
    name for name in ("markdown_it", "packaging", "tomlkit")
    if importlib.util.find_spec(name) is None
]
if shutil.which("uv") is None:
    MISSING.append("uv")
if not MISSING:
    spec = importlib.util.spec_from_file_location("review_package_update", SCRIPT)
    reviewer = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(reviewer)


@unittest.skipIf(MISSING, f"missing {', '.join(MISSING)}; see docs/contributing.md")
class ReviewCase(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
        self.wheels = self.base / "wheels"
        self.wheels.mkdir()
        self.project = self.base / "project"
        self.project.mkdir()
        config = self.base / "uv.toml"
        config.write_text(f"no-index = true\nfind-links = [{json.dumps(str(self.wheels))}]\n")

        environment = {
            "UV_CONFIG_FILE": str(config),
            "UV_CACHE_DIR": str(self.base / "cache"),
            "UV_PYTHON": sys.executable,
        }
        self.start(mock.patch.dict(os.environ, environment))
        self.start(mock.patch.object(reviewer, "published_releases", self.published))
        self.start(mock.patch.object(
            reviewer, "release_notes",
            lambda name, versions: {str(version): {"status": "found"} for version in versions},
        ))
        directory = os.getcwd()
        self.addCleanup(os.chdir, directory)
        os.chdir(self.project)

        # alpha 2 needs a newer beta, and alpha 3 needs a beta that does not exist.
        self.wheel("alpha", "1.0", "beta")
        self.wheel("alpha", "1.1", "beta")
        self.wheel("alpha", "2.0", "beta>=2")
        self.wheel("alpha", "3.0", "beta>=9")
        self.wheel("beta", "1.0")
        self.wheel("beta", "2.0")

    def start(self, patcher):
        patcher.start()
        self.addCleanup(patcher.stop)

    def wheel(self, name, version, *requirements):
        metadata = f"Metadata-Version: 2.1\nName: {name}\nVersion: {version}\n"
        metadata += "".join(f"Requires-Dist: {requirement}\n" for requirement in requirements)
        info = f"{name}-{version}.dist-info"
        with ZipFile(self.wheels / f"{name}-{version}-py3-none-any.whl", "w") as archive:
            archive.writestr(f"{info}/METADATA", metadata)
            archive.writestr(
                f"{info}/WHEEL",
                "Wheel-Version: 1.0\nGenerator: test\nRoot-Is-Purelib: true\nTag: py3-none-any\n",
            )
            archive.writestr(f"{info}/RECORD", "")

    def published(self, name):
        return {
            reviewer.Version(path.name.split("-")[1]) for path in self.wheels.glob(f"{name}-*")
        }

    def write(self, files):
        for name, text in files.items():
            path = self.project / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)

    def snapshot(self):
        return {
            path.relative_to(self.project): path.read_bytes()
            for path in self.project.rglob("*") if path.is_file()
        }

    def review(self, *args, code=0):
        """Run the CLI and check that it leaves the target project untouched."""
        before = self.snapshot()
        output = io.StringIO()
        with mock.patch.object(sys, "argv", ["review", *args]), redirect_stdout(output):
            result = reviewer.main()
        self.assertEqual(result, code, output.getvalue())
        self.assertEqual(self.snapshot(), before)
        return json.loads(output.getvalue())


class UvProjectReview(ReviewCase):
    def lock(self, *dependencies):
        """Lock the project, keeping versions from an earlier lock where they still fit."""
        version = ".".join(map(str, sys.version_info[:2]))
        self.write({"pyproject.toml": (
            '[project]\nname = "target"\nversion = "0"\n'
            f'requires-python = "=={version}.*"\ndependencies = {json.dumps(dependencies)}\n'
        )})
        subprocess.run(["uv", "lock"], check=True, capture_output=True)

    def test_default_respects_declared_bounds(self):
        self.lock("alpha==1.0", "beta<2")
        report = self.review("alpha")
        self.assertEqual(report["status"], "no_compatible_release")
        self.assertEqual(set(report["skipped"]), {"1.1", "2.0", "3.0"})

    def test_default_skips_releases_that_conflict(self):
        self.lock("alpha==1.0", "beta==1.0")
        self.lock("alpha", "beta==1.0")
        report = self.review("alpha")
        self.assertEqual(report["locked_version"], "1.0")
        self.assertEqual(report["target_version"], "1.1")
        self.assertEqual(set(report["skipped"]), {"2.0", "3.0"})
        self.assertEqual(
            report["releases"]["1.1"]["compatibility"],
            {"status": "compatible", "companion_changes": [], "relaxed_requirements": []},
        )

    def test_next_relaxes_the_requested_pin(self):
        self.lock("alpha==1.0")
        report = self.review("alpha", "next")
        self.assertEqual(report["target_version"], "1.1")
        compatibility = report["releases"]["1.1"]["compatibility"]
        self.assertEqual(compatibility["status"], "compatible")
        self.assertEqual(compatibility["relaxed_requirements"], ["alpha==1.0"])

    def test_exact_target_reports_companion_changes(self):
        self.lock("alpha==1.0", "beta<2")
        self.lock("alpha==1.0", "beta")
        report = self.review("alpha", "2.0")
        self.assertEqual(list(report["releases"]), ["1.1", "2.0"])
        self.assertEqual(
            report["releases"]["2.0"]["compatibility"],
            {
                "status": "compatible_with_companion_changes",
                "companion_changes": [{"package": "beta", "from": "1.0", "to": "2.0"}],
                "relaxed_requirements": ["alpha==1.0"],
            },
        )

    def test_exact_target_that_conflicts_cannot_install(self):
        self.lock("alpha==1.0", "beta==1.0")
        report = self.review("alpha", "2.0")
        compatibility = report["releases"]["2.0"]["compatibility"]
        self.assertEqual(compatibility["status"], "cannot_install")
        self.assertIn("No solution found", compatibility["reason"])

    def test_invalid_target(self):
        self.lock("alpha==1.0")
        self.assertEqual(self.review("alpha", "1.0", code=1)["status"], "invalid_target")
        self.assertEqual(self.review("alpha", "7.0", code=1)["status"], "invalid_target")

    def test_no_newer_release(self):
        self.lock("beta==2.0")
        self.assertEqual(self.review("beta")["status"], "no_newer_release")
        self.assertEqual(self.review("beta", "next")["status"], "no_next_release")

    def test_unusable_lock_is_unverified(self):
        self.assertIn("uv.lock is missing", self.review("alpha", code=1)["reason"])
        self.lock("alpha==1.0")
        self.write({"pyproject.toml": (
            (self.project / "pyproject.toml").read_text().replace("alpha==1.0", "alpha==1.1")
        )})
        self.assertEqual(self.review("alpha", code=1)["status"], "unverified")

    def test_package_absent_from_lock_is_unverified(self):
        self.lock("beta")
        self.assertIn("No unique registry version", self.review("alpha", code=1)["reason"])


if __name__ == "__main__":
    unittest.main()
