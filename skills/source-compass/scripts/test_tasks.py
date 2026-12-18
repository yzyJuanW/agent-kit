"""Exercise the public CLI in disposable Git repositories, never the caller's repo."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path


class TaskTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        # Inherited Git overrides must never direct sample writes to another index.
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
        self.root = Path(tmp.name).resolve()
        self.git("init", "-q", "-b", "main")
        (self.root / ".gitignore").write_text("build/\n")
        self.source = self.root / "caller.py"
        self.source.write_text("x = 1\n")
        self.git("add", ".")
        self.git("commit", "-qm", "sample")

    def git(self, *args):
        return subprocess.check_output(
            ["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid", *args],
            cwd=self.root, env=self.env, text=True).strip()

    def task(self, *args, error=None):
        result = subprocess.run(
            [sys.executable, str(Path(__file__).with_name("tasks.py")), *args],
            cwd=self.root, env=self.env, text=True, capture_output=True)
        if error:
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(error, result.stderr)
            return {}
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_isolation_and_local_exclude(self):
        exclude = self.root / ".git/info/exclude"
        exclude.write_text("# keep")
        first = self.task("new", "read-flow")
        self.assertEqual(first["task"], "read-flow-" + date.today().isoformat())
        progress = Path(first["path"]) / "progress.md"
        progress.write_text("# 支线\nStatus: paused\n")
        for suffix in ("-02", "-03"):
            self.assertEqual(self.task("new", "read-flow")["task"], first["task"] + suffix)
        self.assertEqual(progress.read_text(), "# 支线\nStatus: paused\n")
        self.assertEqual(exclude.read_text(), "# keep\n/.source-compass/\n")
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.assertEqual((self.root / ".gitignore").read_text(), "build/\n")

    def test_identity_and_storage_boundaries(self):
        self.task("new", "中文", error="ASCII")
        first = self.task("new", "read")
        old = "read-2000-01-01"
        # Construct a historical task rather than changing the machine clock.
        Path(first["path"]).rename(self.root / ".source-compass" / old)
        self.task("check", old, error="no snapshot")
        snapshot = self.root / ".source-compass" / old / "snapshot.json"
        snapshot.write_text("{")
        self.task("snapshot", old, self.source.name, error="invalid snapshot")
        self.assertEqual(snapshot.read_text(), "{")
        snapshot.unlink()
        self.task("snapshot", old, self.source.name)
        self.task("snapshot", old, "../outside", error="repository-relative")
        self.assertEqual(self.task("check", old)["unchanged"], [self.source.name])
        moved = self.root / "moved"
        moved.mkdir()
        for name in (".git", ".source-compass", self.source.name):
            (self.root / name).rename(moved / name)
        self.root = moved
        self.task("check", old, error="repository root differs")
        self.git("add", "-f", ".source-compass")
        self.task("new", "another", error="tracked")

    def test_resume_and_refresh_only_reviewed_sources(self):
        task = self.task("new", "read")["task"]
        helper = self.root / "helper.py"
        helper.write_text("return_value = 2\n")  # deliberately untracked
        saved = self.task("snapshot", task, self.source.name, helper.name)
        self.assertEqual(saved["repository"], {
            "root": str(self.root), "branch": "main", "head": self.git("rev-parse", "HEAD")})

        def assert_reusable():
            check = self.task("check", task)
            self.assertEqual(check["unchanged"], [self.source.name, helper.name])
            self.assertEqual(check["saved_repository"], saved["repository"])
            self.assertEqual(check["repository"]["head"], self.git("rev-parse", "HEAD"))
            self.assertEqual(check["repository"]["branch"], self.git("branch", "--show-current"))

        assert_reusable()
        os.utime(helper, (100, 100))
        assert_reusable()
        self.git("checkout", "-qb", "other")
        assert_reusable()
        self.git("commit", "--allow-empty", "-qm", "unrelated")
        assert_reusable()

        helper.write_text("return_value = 3\n")
        os.utime(helper, (100, 100))
        self.assertEqual(self.task("check", task)["changed"], [helper.name])
        self.source.rename(self.root / "moved.py")
        self.assertEqual(self.task("check", task)["missing"], ["caller.py"])
        self.task("snapshot", task, "moved.py", "--remove", "caller.py")
        check = self.task("check", task)
        self.assertEqual(check["missing"], [])
        self.assertEqual(check["unchanged"], ["moved.py"])
        self.assertEqual(check["changed"], [helper.name])
        helper.unlink()
        self.assertEqual(self.task("check", task)["missing"], [helper.name])
        self.task("snapshot", task, "--remove", helper.name)
        self.assertEqual(self.task("check", task)["missing"], [])


if __name__ == "__main__":
    unittest.main()
