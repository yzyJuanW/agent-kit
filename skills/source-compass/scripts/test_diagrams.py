"""CLI tests use only synthetic sources and disposable local Git repositories."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class DiagramTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="")
        self.git("init", "-q", "-b", "main")
        self.git("remote", "add", "origin", "https://user:token@example.invalid/org/test.git")
        self.source = self.root / "caller.py"
        self.source.write_bytes(b"A\n")
        self.git("add", "caller.py")
        self.git("commit", "-qm", "sample")
        task = self.cli("tasks", "new", "flow")
        self.task = task["task"]
        self.path = Path(task["path"])
        (self.path / "progress.md").write_text("Status: paused\n")
        self.cli("tasks", "snapshot", self.task, "caller.py")

    def git(self, *args):
        return subprocess.check_output(
            ["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid", *args],
            cwd=self.root, env=self.env, text=True).strip()

    def cli(self, script, *args, error=None, progress=None):
        result = subprocess.run(
            [sys.executable, "-B", str(Path(__file__).with_name(script + ".py")), *args],
            cwd=self.root, env=self.env, capture_output=True, text=True, input=progress)
        if error:
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(error, result.stderr)
            return {}
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def prepare(self, *args, error=None):
        return self.cli("diagrams", "prepare", self.task, "sequence-call", "caller.py", *args, error=error)

    def test_pinned_diagram_never_samples_main_checkout(self):
        with tempfile.TemporaryDirectory(dir='/tmp') as parent:
            commit = self.git('rev-parse', 'HEAD')
            task = self.cli('tasks', 'pin', 'fixed', commit, parent, '--confirm')
            self.task = task['task']
            self.cli('tasks', 'save', self.task, task['revision'], 'caller.py', progress='N1')
            self.source.write_bytes(b'new main checkout\n')
            self.git('add', 'caller.py')
            self.git('commit', '-qm', 'advance main')
            info = self.prepare()
            self.assertEqual(info['repo_root'], task['source_root'])
            self.assertEqual(info['head'], commit)
            self.assertEqual(info['files']['caller.py']['sha256'], __import__('hashlib').sha256(b'A\n').hexdigest())
            self.cli('diagrams', 'verify', self.task, Path(info['directory']).name)
            revision = self.cli('tasks', 'resume', self.task)['revision']
            plan = self.cli('tasks', 'plan', self.task, revision, 'release')
            self.cli('tasks', 'release', self.task, revision, plan['token'], '--confirm')
            self.cli('diagrams', 'verify', self.task, Path(info['directory']).name, error='released')
            history = self.cli('diagrams', 'verify', self.task, Path(info['directory']).name, '--historical')
            self.assertTrue(history['historical_verified'])
            self.assertEqual(history['current_source'], 'not-checked')

    def test_local_evidence_is_a_narrow_lifecycle_asset_exception(self):
        with tempfile.TemporaryDirectory(dir='/tmp') as parent:
            task = self.cli('tasks', 'pin', 'local', 'HEAD', parent, '--confirm', '--personal')
            self.task = task['task']
            folder = Path(task['path'])
            saved = self.cli('tasks', 'save', self.task, task['revision'], progress='S1 next S2')
            source = Path(task['source_root']) / 'caller.py'
            source.write_text('B\n')
            info = self.prepare('--allow-snapshot')
            saved = self.cli('tasks', 'capture', self.task, saved['revision'], '--confirm', '--disk', 'caller.py')
            args = ('tasks', 'plan', self.task, saved['revision'], 'release')
            plan = self.cli(*args)
            self.assertTrue(any('/evidence/.git/' in path for path in plan['records']))
            unknown = folder / 'unrelated'
            unknown.mkdir()
            self.git('-C', str(unknown), 'init', '-q')
            self.cli(*args, error='unknown nested directory')
            unknown.rename(Path(parent) / 'unrelated')
            evidence = Path(info['repo_root'])
            (evidence / '.git').rename(evidence / 'saved-admin')
            (evidence / '.git').write_text('gitdir: ' + str(self.root / '.git') + '\n')
            self.cli(*args, error='unknown nested directory')
            (evidence / '.git').unlink()
            (evidence / 'saved-admin').rename(evidence / '.git')
            config = evidence / '.git/config'
            config.rename(config.with_name('saved-config'))
            config.symlink_to(self.root / '.git/config')
            self.cli(*args, error='unknown nested directory')
            config.unlink()
            config.with_name('saved-config').rename(config)
            self.git('-C', str(evidence), 'config', 'test.consent', 'changed')
            self.cli('tasks', 'release', self.task, saved['revision'], plan['token'], '--confirm',
                     error='preview changed')
            plan = self.cli(*args)
            self.cli('tasks', 'release', self.task, saved['revision'], plan['token'], '--confirm')
            self.assertTrue(self.cli('diagrams', 'verify', self.task, Path(info['directory']).name,
                                     '--historical')['historical_verified'])

    def test_published_task_does_not_advance(self):
        task = self.cli('tasks', 'new', 'published')
        self.task = task['task']
        self.cli('tasks', 'snapshot', self.task, 'caller.py')
        self.assertEqual(self.cli('tasks', 'resume', self.task)['status'], 'incomplete')
        self.prepare(error='untracked task')
        self.cli('tasks', 'save', self.task, task['revision'], 'caller.py', progress='Status: paused')
        before = self.cli('tasks', 'resume', self.task)
        info = self.prepare()
        self.cli('diagrams', 'verify', self.task, Path(info['directory']).name)
        self.assertEqual(self.cli('tasks', 'resume', self.task), before)

    def test_direct_reference_and_new_version(self):
        (self.root / "other.py").write_text("unrelated")
        first = self.prepare()
        folder = Path(first["directory"])
        self.assertEqual(folder.parent, self.path / "diagrams")
        self.assertEqual(first["repo_root"], str(self.root))
        self.assertEqual(first["revision"], self.git("rev-parse", "HEAD"))
        self.assertEqual(first["url"], "https://example.invalid/org/test.git")
        self.assertFalse((folder / "evidence").exists())
        self.assertEqual(self.cli("diagrams", "verify", self.task, folder.name), first)
        (folder / "call.html").write_text("original")
        self.assertNotEqual(self.prepare()["directory"], str(folder))
        self.assertEqual((folder / "call.html").read_text(), "original")
        self.git("commit", "--allow-empty", "-qm", "moved HEAD")
        self.cli("diagrams", "verify", self.task, folder.name, error="repository drift")

    def test_snapshot_of_disk_not_index(self):
        self.source.write_bytes(b"B\n")
        self.git("add", "caller.py")
        self.source.write_bytes(b"C\r\n")
        (self.root / "private.txt").write_text("not selected")
        index = (self.root / ".git/index").read_bytes()
        self.prepare(error="snapshot permission")
        self.assertFalse((self.path / "diagrams").exists())
        info = self.prepare("--allow-snapshot")
        repo = Path(info["repo_root"])
        self.assertEqual(repo, Path(info["directory"]) / "evidence")
        self.assertEqual(info["head"], self.git("rev-parse", "HEAD"))
        self.assertNotEqual(info["head"], info["revision"])
        self.assertEqual(self.git("-C", str(repo), "rev-parse", "HEAD"), info["revision"])
        self.assertEqual(self.git("-C", str(repo), "ls-tree", "--name-only", "HEAD"), "caller.py")
        self.assertEqual((repo / "caller.py").read_bytes(), b"C\r\n")
        self.assertEqual(subprocess.check_output(["git", "show", "HEAD:caller.py"], cwd=repo,
                                                 env=self.env), b"C\r\n")
        self.assertEqual(self.git("-C", str(repo), "config", "protocol.allow"), "never")
        self.assertEqual((self.root / ".git/index").read_bytes(), index)
        self.assertFalse((repo / ".git/objects/info/alternates").exists())
        self.assertFalse((repo / "private.txt").exists())
        self.assertNotIn("token", (repo / ".git/config").read_text())

    def test_untracked_permission_is_per_file(self):
        (self.root / "extra.py").write_bytes(b"extra\n")
        self.prepare("extra.py", "--allow-snapshot", "--allow-untracked", "other.py",
                     error="untracked: extra.py")
        info = self.prepare("extra.py", "--allow-snapshot", "--allow-untracked", "extra.py")
        self.assertEqual((Path(info["repo_root"]) / "extra.py").read_bytes(), b"extra\n")
        self.assertIsNone(info["files"]["extra.py"]["index_blob"])
        self.assertEqual(self.cli("diagrams", "verify", self.task, Path(info["directory"]).name), info)

    def test_unsafe_paths_rejected_before_copy(self):
        (self.root / ".gitignore").write_text("ignored.py\n")
        (self.root / "ignored.py").write_text("ignore")
        (self.root / ".env").write_text("private")
        (self.root / "link").symlink_to(self.root)
        for name in ("../outside", "link/caller.py", ".env", ".git/config", "ignored.py", "*.py"):
            with self.subTest(name=name):
                self.prepare(name, "--allow-snapshot", "--allow-untracked", name, error="unsafe")
        self.assertFalse((self.path / "diagrams").exists())
        self.git("update-index", "--force-remove", "caller.py")
        blob = self.git("rev-parse", "HEAD:caller.py")
        subprocess.run(["git", "update-index", "--index-info"], cwd=self.root, env=self.env,
                       input=f"100644 {blob} 2\tcaller.py\n", text=True, check=True)
        self.prepare("--allow-snapshot", error="conflict")

    def test_verify_detects_drift_and_preserves_old_evidence_and_progress(self):
        progress = self.path / "progress.md"
        saved = self.path / "snapshot.json"
        before = progress.read_bytes(), saved.read_bytes()
        self.source.write_bytes(b"C\n")
        info = self.prepare("--allow-snapshot")
        version = Path(info["directory"]).name
        args = ("diagrams", "verify", self.task, version)
        self.assertEqual(self.cli(*args), info)
        self.source.write_bytes(b"D\n")
        self.cli(*args, error="drift")
        self.assertEqual((progress.read_bytes(), saved.read_bytes()), before)
        self.assertEqual((Path(info["repo_root"]) / "caller.py").read_bytes(), b"C\n")
        self.source.write_bytes(b"C\n")
        (Path(info["repo_root"]) / "caller.py").write_bytes(b"tampered")
        self.cli(*args, error="drift")

    def test_task_boundary(self):
        (self.path / "diagrams").symlink_to(self.root)
        self.prepare(error="redirected")
        (self.path / "diagrams").unlink()
        (self.root / ".git/info/exclude").write_text("")
        self.prepare(error="check-ignore")
        self.assertEqual((self.root / ".git/info/exclude").read_text(), "")


if __name__ == "__main__":
    unittest.main()
