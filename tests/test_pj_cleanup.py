"""一時リポジトリの実際のworktreeで、終了時の原本保護を検査する。"""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

PJ = Path(__file__).resolve().parents[1] / "skills/pj/scripts"
BASH = str(Path(shutil.which("git")).parent.parent / "bin/bash.exe") if os.name == "nt" else "bash"


class Cleanup(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.main = Path(tmp.name).resolve() / "main"
        self.wt = self.main.parent / "work tree"
        self.main.mkdir()

        def git(*args):
            subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.org",
                            "-c", "core.hooksPath=disabled", *args], cwd=self.main, check=True,
                           capture_output=True)

        git("init")
        (self.main / ".gitignore").write_text(chr(10).join(["output/", "data/", ".ruff_cache/"]))
        git("add", ".gitignore")
        git("commit", "-m", "init")
        git("worktree", "add", "-b", "session", str(self.wt))
        self.output = self.wt / "output"
        self.output.mkdir()
        (self.output / ".DS_Store").touch()
        (self.output / "空").mkdir()

    def scan(self, path=None):
        return subprocess.run([BASH, "-c", 'source "$1" && pj_ignored_originals "$2"', "_",
                               (PJ / "pj-platform.sh").as_posix(), (path or self.wt).as_posix()],
                              capture_output=True, encoding="utf-8", check=True).stdout

    def test_nested_metadata_and_cache(self):
        cache = self.wt / ".ruff_cache"
        cache.mkdir()
        (cache / "index").touch()
        self.assertEqual(self.scan(), "")

    def test_original_among_metadata(self):
        (self.output / "空" / "原本 1.pdf").touch()
        self.assertIn("原本 1.pdf", self.scan())

    def test_main_link_and_neighbor(self):
        target = self.main / "data" / "input"
        target.mkdir(parents=True)
        (target / "original").touch()
        link = self.wt / "data" / "input"
        link.parent.mkdir()
        try:
            link.symlink_to(target, target_is_directory=True)
        except OSError:
            if os.name == "nt":
                self.skipTest("リンクの作成権限なし")
            raise
        self.assertEqual(self.scan(), "")
        (link.parent / "other").symlink_to(target, target_is_directory=True)
        (link.parent / "broken").symlink_to(self.main / "data" / "broken")
        result = self.scan()
        self.assertIn("other", result)
        self.assertIn("broken", result)
        self.assertNotIn("original", result)

    def test_failed_check(self):
        with self.assertRaises(subprocess.CalledProcessError):
            self.scan(self.wt / "missing")

    def test_new_edit(self):
        (self.wt / "pending").touch()
        with self.assertRaises(subprocess.CalledProcessError):
            self.scan()
