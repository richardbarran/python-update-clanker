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


class RequirementsReview(ReviewCase):
    def compatibility(self, report):
        return report["releases"][report["target_version"]]["compatibility"]

    def test_next_relaxes_a_pin_in_an_included_file(self):
        self.write({
            "requirements/prod.in": "Alpha[fast]==1.0  # keep in step\n",
            "requirements/prod.txt": "alpha[fast]==1.0  # via -r prod.in\nbeta==1.0\n",
            "requirements/local.in": "-r prod.in\n",
            "requirements/local.txt": f"alpha[fast]==1.0 \\\n    --hash=sha256:{'0' * 64}\nbeta==1.0\n",
        })
        report = self.review("alpha", "next", "--requirements", "requirements/local.in")
        self.assertEqual(report["locked_versions"], {"requirements/local.in": "1.0"})
        self.assertEqual(report["target_version"], "1.1")
        self.assertEqual(self.compatibility(report), {
            "status": "compatible",
            "requirements": {"requirements/local.in": {
                "status": "compatible",
                "companion_changes": [],
                "relaxed_requirements": ["Alpha[fast]==1.0"],
            }},
        })

    def test_default_relaxes_pins_and_reports_companion_changes(self):
        self.write({"base.in": "alpha==1.0\n", "base.txt": "alpha==1.0\nbeta==1.0\n"})
        report = self.review("alpha", "--requirements", "base.in")
        self.assertEqual(set(report["skipped"]), {"3.0"})
        self.assertEqual(report["target_version"], "2.0")
        result = self.compatibility(report)["requirements"]["base.in"]
        self.assertEqual(result["status"], "compatible_with_companion_changes")
        self.assertEqual(
            result["companion_changes"], [{"package": "beta", "from": "1.0", "to": "2.0"}]
        )

    def test_only_explicit_reviews_relax_a_range(self):
        self.write({"base.in": "alpha<2\n", "base.txt": "alpha==1.0\nbeta==1.0\n"})
        report = self.review("alpha", "--requirements", "base.in")
        self.assertEqual(report["target_version"], "1.1")
        report = self.review("alpha", "2.0", "--requirements", "base.in")
        result = self.compatibility(report)["requirements"]["base.in"]
        self.assertEqual(result["relaxed_requirements"], ["alpha<2"])

    def test_transitive_package(self):
        self.write({"base.in": "alpha==1.0\n", "base.txt": "alpha==1.0\nbeta==1.0\n"})
        report = self.review("beta", "--requirements", "base.in")
        self.assertEqual(report["target_version"], "2.0")
        self.assertEqual(self.compatibility(report)["status"], "compatible")

    def test_each_file_is_resolved_separately(self):
        self.write({
            "prod.in": "alpha==1.0\n", "prod.txt": "alpha==1.0\nbeta==1.0\n",
            "dev.in": "alpha==1.1\nbeta==1.0\n", "dev.txt": "alpha==1.1\nbeta==1.0\n",
            "docs.in": "beta\n", "docs.txt": "beta==1.0\n",
        })
        files = [
            argument for name in ("prod.in", "dev.in", "docs.in")
            for argument in ("--requirements", name)
        ]
        report = self.review("alpha", "2.0", *files)
        self.assertEqual(
            report["locked_versions"], {"prod.in": "1.0", "dev.in": "1.1", "docs.in": None}
        )
        self.assertEqual(list(report["releases"]), ["1.1", "2.0"])
        compatibility = self.compatibility(report)
        self.assertEqual(compatibility["status"], "cannot_install")
        self.assertTrue(compatibility["reason"].startswith("dev.in: "))
        self.assertEqual(
            {name: result["status"] for name, result in compatibility["requirements"].items()},
            {
                "prod.in": "compatible_with_companion_changes",
                "dev.in": "cannot_install",
                "docs.in": "not_used",
            },
        )

        # The newest release that works everywhere is the one dev already has.
        report = self.review("alpha", *files)
        self.assertEqual(report["target_version"], "1.1")
        results = self.compatibility(report)["requirements"]
        self.assertEqual(results["prod.in"]["status"], "compatible")
        self.assertEqual(results["dev.in"], {"status": "already_satisfied"})

    def test_file_constrained_by_another_compiled_file(self):
        self.write({
            "prod.in": "alpha==1.0\n", "prod.txt": "alpha==1.0\nbeta==1.0\n",
            "dev.in": "-c prod.txt\nalpha\n", "dev.txt": "alpha==1.0\nbeta==1.0\n",
        })
        report = self.review(
            "alpha", "2.0", "--requirements", "prod.in", "--requirements", "dev.in"
        )
        self.assertEqual(
            self.compatibility(report)["status"], "compatible_with_companion_changes"
        )
        report = self.review(
            "alpha", "2.0", "--requirements", "dev.in", "--requirements", "prod.in", code=1
        )
        self.assertIn("List prod.in before dev.in", report["reason"])
        report = self.review("alpha", "2.0", "--requirements", "dev.in")
        self.assertEqual(self.compatibility(report)["status"], "cannot_install")

    def test_stale_output_is_unverified(self):
        self.write({"base.in": "alpha==1.1\n", "base.txt": "alpha==1.0\nbeta==1.0\n"})
        report = self.review("alpha", "--requirements", "base.in", code=1)
        self.assertEqual(report["status"], "unverified")
        self.assertIn("base.txt differs", report["reason"])
        self.assertIn("alpha", report["reason"])

    def test_packages_that_pip_tools_omits(self):
        self.wheel("setuptools", "80.0")
        self.wheel("gamma", "1.0", "setuptools")
        self.wheel("gamma", "1.1", "setuptools")
        self.write({"base.in": "gamma==1.0\n", "base.txt": "gamma==1.0\n"})
        report = self.review("gamma", "--requirements", "base.in")
        self.assertEqual(self.compatibility(report)["status"], "compatible")

    def test_interpreter_comes_from_the_compiled_header(self):
        header = "# This file is autogenerated by pip-compile with Python {}\n"
        current = ".".join(map(str, sys.version_info[:2]))
        pins = "alpha==1.0\nbeta==1.0\n"
        self.write({"base.in": "alpha==1.0\n", "base.txt": header.format(current) + pins})
        report = self.review("alpha", "next", "--requirements", "base.in")
        self.assertTrue(report["python"].startswith(f"{current}."))
        self.write({"base.txt": header.format("3.99") + pins})
        report = self.review("alpha", "next", "--requirements", "base.in", code=1)
        self.assertIn("3.99", report["reason"])

    def test_unusable_inputs_are_unverified(self):
        self.write({
            "base.in": "alpha==1.0\n", "base.txt": "alpha==1.0\nbeta==1.0\n",
            "lone.in": "alpha\n",
            "git.in": "", "git.txt": "alpha @ git+https://example.com/alpha@abc\n",
        })
        for package, name, reason in (
            ("alpha", "base.txt", "must be a .in file"),
            ("alpha", "../base.in", "inside the current directory"),
            ("alpha", "lone.in", "must both exist"),
            ("alpha", "git.in", "installed from a URL"),
            ("missing", "base.in", "not pinned"),
        ):
            with self.subTest(package=package, name=name):
                report = self.review(package, "--requirements", name, code=1)
                self.assertIn(reason, report["reason"])


if __name__ == "__main__":
    unittest.main()
