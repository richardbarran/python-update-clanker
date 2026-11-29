"""Exercise the CLI in real Git checkouts with a local stand-in for pipx."""

import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


BIN = Path(__file__).resolve().parents[1] / "plugins/python-update-clanker/bin"
TOOL = '''import os
from pathlib import Path
import sys

args = sys.argv[1:]
if args == ["--list-fixers"]:
    print("alpha\\nbeta\\ngamma")
    sys.exit()
if os.environ.get("FAIL_FIXER") and args[args.index("--only") + 1] == os.environ["FAIL_FIXER"]:
    sys.exit(7)
fixer = args[args.index("--only") + 1] if "--only" in args else "beta"
for name in args[args.index("--") + 1:]:
    path = Path(name)
    text = path.read_text()
    if fixer == "alpha":
        path.write_text(text.replace("last = 1", "final = 1"))
    elif fixer == "beta":
        path.write_text(text.replace("old = 1", "new = 1"))
    elif fixer == "gamma":
        path.write_text(text.replace("later = 1", "last = 1"))
'''
PIPX = '''import json
import os
from pathlib import Path
import sys

if sys.argv[1] == "install":
    spec = sys.argv[2]
    name = spec.split("==")[0]
    version = spec.split("==")[1] if "==" in spec else "1.2.3"
    executable = Path(os.environ["PIPX_BIN_DIR"]) / name
    executable.parent.mkdir(parents=True)
    executable.write_text({launcher!r})
    executable.chmod(0o755)
    (Path(os.environ["PIPX_HOME"]).parent / "metadata.json").write_text(json.dumps({{
        "venvs": {{name: {{"metadata": {{"main_package": {{"package_version": version}}}}}}}}
    }}))
    with open(os.environ["INSTALL_LOG"], "a") as log:
        log.write(spec + "\\n")
elif sys.argv[1:] == ["list", "--json"]:
    print((Path(os.environ["PIPX_HOME"]).parent / "metadata.json").read_text())
else:
    sys.exit(2)
'''


class UpgradeCLI(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name)
        self.repo = self.base / "repo"
        self.repo.mkdir()
        self.git("init", "-q")
        self.git("config", "user.email", "test@example.com")
        self.git("config", "user.name", "Test")
        for name, text in {
            "application/with space.py": "old = 1\n",
            "application/later.py": "later = 1\n",
            "application/migrations/0001.py": "old = 1\n",
            "outside.py": "old = 1\n",
        }.items():
            path = self.repo / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        self.commit()
        tools = self.base / "tools"
        tools.mkdir()
        launcher = f"#!{sys.executable}\n" + TOOL
        pipx = tools / "pipx"
        pipx.write_text(f"#!{sys.executable}\n" + PIPX.format(launcher=launcher))
        pipx.chmod(0o755)
        self.log = self.base / "installs.log"
        self.env = dict(os.environ, PATH=f"{tools}{os.pathsep}{os.environ['PATH']}",
                        INSTALL_LOG=str(self.log))

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.repo, stderr=subprocess.PIPE)

    def commit(self):
        self.git("add", ".")
        self.git("commit", "-qm", "Fixture")

    def run_cli(self, *args, tool="django_upgrade.py", cwd=None):
        return subprocess.run([sys.executable, str(BIN / tool), *args],
                              cwd=cwd or self.repo, env=self.env,
                              capture_output=True, text=True)

    def test_sequence_stops_at_first_change_and_resumes(self):
        result = self.run_cli("4.2", "--each-fixer", "--include", ":(top)application")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("alpha: no changes", result.stdout)
        self.assertIn("beta: files changed", result.stdout)
        self.assertNotIn("gamma:", result.stdout)
        self.assertIn("--start-after beta --tool-version 1.2.3", result.stdout)
        self.assertEqual(self.log.read_text().splitlines(), ["django-upgrade"])
        self.assertEqual((self.repo / "application/with space.py").read_text(), "new = 1\n")
        self.assertEqual((self.repo / "application/later.py").read_text(), "later = 1\n")
        self.assertEqual((self.repo / "application/migrations/0001.py").read_text(), "old = 1\n")
        self.assertEqual((self.repo / "outside.py").read_text(), "old = 1\n")

        blocked = self.run_cli("4.2", "--each-fixer")
        self.assertNotEqual(blocked.returncode, 0)
        self.assertEqual(len(self.log.read_text().splitlines()), 1)
        self.commit()
        resumed = self.run_cli("4.2", "--each-fixer", "--start-after", "beta",
                               "--tool-version", "1.2.3", "--include", ":(top)application")
        self.assertEqual(resumed.returncode, 0, resumed.stderr)
        self.assertNotIn("alpha:", resumed.stdout)
        self.assertIn("gamma: files changed", resumed.stdout)
        self.commit()
        wrapped = self.run_cli("4.2", "--each-fixer", "--start-after", "gamma",
                               "--tool-version", "1.2.3", "--include", ":(top)application")
        self.assertEqual(wrapped.returncode, 0, wrapped.stderr)
        self.assertIn("alpha: files changed", wrapped.stdout)
        self.assertEqual((self.repo / "application/later.py").read_text(), "final = 1\n")
        self.assertEqual(self.log.read_text().splitlines(), ["django-upgrade", "django-upgrade==1.2.3", "django-upgrade==1.2.3"])

    def test_list_fixers_works_outside_a_checkout(self):
        (self.repo / "outside.py").write_text("edited = 1\n")
        result = self.run_cli("--list-fixers", cwd=self.base)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines(), ["alpha", "beta", "gamma"])
        self.assertEqual((self.repo / "outside.py").read_text(), "edited = 1\n")
        inside = self.run_cli("--list-fixers")
        self.assertEqual(inside.returncode, 0, inside.stderr)
        self.assertEqual(inside.stdout, result.stdout)

    def test_only_and_noop_sequence(self):
        result = self.run_cli("4.2", "--only", "alpha")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(self.git("status", "--porcelain"))
        for name in ("application/with space.py", "application/later.py"):
            (self.repo / name).write_text("unchanged = 1\n")
        self.commit()
        result = self.run_cli("4.2", "--each-fixer", "--include", ":(top)application")
        self.assertEqual(result.returncode, 0, result.stderr)
        for fixer in ("alpha", "beta", "gamma"):
            self.assertIn(f"{fixer}: no changes", result.stdout)
        self.assertIn("A full pass completed", result.stdout)
        self.assertFalse(self.git("status", "--porcelain"))
        result = self.run_cli("4.2", "--each-fixer", "--include", ":(top)application",
                              "--start-after", "gamma", "--tool-version", "1.2.3")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("A full pass completed", result.stdout)

    def test_rejects_selected_files_git_can_hide(self):
        path = "application/with space.py"
        for flag in ("assume-unchanged", "skip-worktree"):
            with self.subTest(flag=flag):
                self.git("update-index", f"--{flag}", "--", path)
                result = self.run_cli("4.2", "--each-fixer")
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("Git may hide changes", result.stderr)
                self.assertFalse(self.log.exists())
                self.assertEqual((self.repo / path).read_text(), "old = 1\n")
                self.git("update-index", f"--no-{flag}", "--", path)

    def test_failure_stops_sequence(self):
        self.env["FAIL_FIXER"] = "beta"
        result = self.run_cli("4.2", "--each-fixer")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("status 7", result.stderr)
        self.assertNotIn("gamma:", result.stdout)
        self.assertFalse(self.git("status", "--porcelain"))

    def test_preview_from_subdirectory_uses_explicit_scope_without_installing(self):
        result = self.run_cli("4.2", "--list-files", "--include", ":(top)application",
                              cwd=self.repo / "application")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(set(json.loads(result.stdout)),
                         {"application/later.py", "application/with space.py"})
        self.assertFalse(self.log.exists())

    def test_unknown_fixers_and_invalid_modes_do_not_modify_files(self):
        for args in [
            ("4.2", "--only", "unknown"),
            ("4.2", "--only", ""),
            ("4.2", "--only", "beta", "--tool-option=--only=gamma"),
            ("4.2", "--each-fixer", "--start-after", "", "--tool-version", "1.2.3"),
            ("4.2", "--each-fixer", "--start-after", "unknown", "--tool-version", "1.2.3"),
            ("4.2", "--start-after", "beta"),
            ("4.2", "--each-fixer", "--start-after", "beta"),
            ("4.2", "--each-fixer", "--only", "beta"),
            ("4.2", "--list-fixers"),
            ("--list-fixers", "--list-files"),
            ("4.2", "--each-fixer", "--tool-option=--check"),
        ]:
            with self.subTest(args=args):
                result = self.run_cli(*args)
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(self.git("status", "--porcelain"))

    def test_default_run_and_pyupgrade_still_work(self):
        result = self.run_cli("4.2")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.repo / "outside.py").read_text(), "new = 1\n")
        self.commit()
        result = self.run_cli("3.10", tool="pyupgrade.py")
        self.assertEqual(result.returncode, 0, result.stderr)
        result = self.run_cli("3.10", "--each-fixer", tool="pyupgrade.py")
        self.assertNotEqual(result.returncode, 0)


if __name__ == "__main__":
    unittest.main()
