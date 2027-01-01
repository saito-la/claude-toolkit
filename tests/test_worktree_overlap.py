"""hooks/worktree-overlap-check.py：試しの origin と作業場を作り、知らせる時と黙る時を確かめる。"""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

HOOKS = Path(__file__).resolve().parents[1] / "hooks"
SCRIPT = HOOKS / "worktree-overlap-check.py"


class OverlapTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(os.path.realpath(self._tmp.name))
        self.home = self.tmp / "home"
        self.home.mkdir()
        (self.home / ".gitconfig").write_text("[user]\n name=t\n email=t@example.com\n[init]\n defaultBranch=main\n")
        self.env = {"HOME": str(self.home), "PATH": os.environ["PATH"]}
        self.origin, self.main = self.tmp / "origin.git", self.tmp / "main"
        self.git(self.tmp, "init", "-q", "--bare", str(self.origin))
        self.git(self.tmp, "clone", "-q", str(self.origin), str(self.main))
        for name in ("shared.md", "other.md", "日本語 名.md"):
            (self.main / name).write_text("1\n", encoding="utf-8")
        self.commit(self.main, "first")
        self.git(self.main, "push", "-q", "origin", "main")
        self.a, self.b = self.tmp / "a", self.tmp / "b"
        for w in (self.a, self.b):
            self.git(self.main, "worktree", "add", "-q", "-b", w.name, str(w), "origin/main")

    def git(self, cwd, *args):
        return subprocess.run(["git", "-C", str(cwd), *args], env=self.env, check=True, capture_output=True, text=True).stdout

    def commit(self, wt, msg):
        self.git(wt, "add", "-A")
        self.git(wt, "commit", "-q", "-m", msg)

    def say(self, wt, session="s1", prompt="続けて", fetch=False):
        if not fetch:   # 裏の取得が試しの途中に割り込まないよう、いま取得したばかりの控えを置く
            self.fetch_state(begun=time.time(), done=time.time(), ok=time.time(), error=None)
        r = subprocess.run([sys.executable, str(SCRIPT)], input=json.dumps({"session_id": session, "cwd": str(wt), "prompt": prompt}),
                           env=self.env, capture_output=True, text=True, check=True)
        self.assertEqual(r.stderr, "")
        return r.stdout

    def fetch_state(self, **st):
        import hashlib
        common = os.path.realpath(self.main / ".git")
        f = self.home / ".cache/worktree-overlap" / f"fetch-{hashlib.sha256(common.encode()).hexdigest()[:24]}.json"
        if st:
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(json.dumps(st))
        return json.loads(f.read_text()) if f.exists() else {}

    def test_same_file_once_and_again_after_change(self):
        (self.a / "shared.md").write_text("a\n")
        self.assertEqual(self.say(self.a), "")
        (self.b / "shared.md").write_text("b\n")
        said = self.say(self.a)
        self.assertIn("同じファイルを変更中", said)
        self.assertIn("shared.md", said)
        self.assertEqual(len(said.splitlines()), 1)
        self.assertIn("shared.md", self.say(self.b))
        self.assertEqual(self.say(self.a), "")                       # 同じ内容は繰り返さない
        self.assertIn("shared.md", self.say(self.a, session="s2"))   # 別の会話には出す
        (self.b / "shared.md").write_text("1\n")
        self.assertEqual(self.say(self.a), "")                       # 消えたときは黙る
        (self.b / "shared.md").write_text("b2\n")
        self.assertIn("shared.md", self.say(self.a))                 # また起きれば出す

    def test_different_files_are_silent(self):
        (self.a / "shared.md").write_text("a\n")
        (self.b / "other.md").write_text("b\n")
        self.assertEqual(self.say(self.a) + self.say(self.b), "")

    def test_untracked_committed_and_non_ascii(self):
        (self.a / "新しい 記録.md").write_text("a\n", encoding="utf-8")
        (self.b / "新しい 記録.md").write_text("b\n", encoding="utf-8")
        (self.b / "日本語 名.md").write_text("b\n", encoding="utf-8")
        self.commit(self.b, "b")
        said = self.say(self.a)
        self.assertIn("新しい 記録.md", said)
        self.assertNotIn("日本語 名.md", said)

    def test_behind_after_other_merges(self):
        (self.a / "shared.md").write_text("a\n")
        self.say(self.a)
        (self.b / "shared.md").write_text("b\n")
        self.commit(self.b, "b")
        self.git(self.b, "push", "-q", "origin", "HEAD:main")
        said = self.say(self.a)
        self.assertIn("1 コミット遅れている", said)
        self.assertIn("shared.md", said)
        self.assertNotIn("同じファイルを変更中", said)   # b は統合済み
        self.assertEqual(self.say(self.a), "")
        self.assertEqual(self.say(self.b), "")
        (self.b / "other.md").write_text("b\n")
        self.commit(self.b, "b2")
        self.git(self.b, "push", "-q", "origin", "HEAD:main")
        self.assertIn("2 コミット遅れている", self.say(self.a))

    def test_other_worktree_unreadable_is_reported(self):
        (self.a / "shared.md").write_text("a\n")
        (self.b / "shared.md").write_text("b\n")
        self.say(self.a)
        gitfile = self.b / ".git"
        keep = gitfile.read_text()
        gitfile.write_text("gitdir: /nonexistent\n")
        said = self.say(self.a)
        self.assertIn("調べられない", said)
        self.assertIn("無いとは言えない", said)
        self.assertEqual(self.say(self.a), "")
        gitfile.write_text(keep)
        self.assertEqual(self.say(self.a), "")   # 前から知らせていた重なりは、直っても繰り返さない

    def test_background_fetch(self):
        other = self.tmp / "elsewhere"
        self.git(self.tmp, "clone", "-q", str(self.origin), str(other))
        (other / "other.md").write_text("x\n")
        self.commit(other, "x")
        self.git(other, "push", "-q", "origin", "main")
        self.assertEqual(self.say(self.a, fetch=True), "")
        self.wait_fetch()
        self.assertIn("1 コミット遅れている", self.say(self.a, fetch=True))

    def test_fetch_failure_is_reported_once(self):
        self.git(self.main, "remote", "set-url", "origin", "https://user:secret" + "@127.0.0.1:1/x.git")
        self.assertEqual(self.say(self.a, fetch=True), "")
        self.wait_fetch()
        said = self.say(self.a, fetch=True)
        self.assertIn("origin を取得できない", said)
        self.assertNotIn("secret", said)
        self.assertEqual(self.say(self.a, fetch=True), "")

    def wait_fetch(self):
        for _ in range(100):
            if self.fetch_state().get("done"):
                return
            time.sleep(0.2)
        self.fail("裏の取得が終わらない")

    def test_silent_cases(self):
        outside = self.tmp / "outside"
        outside.mkdir()
        self.assertEqual(self.say(outside), "")
        (self.a / "shared.md").write_text("a\n")
        (self.b / "shared.md").write_text("b\n")
        self.assertEqual(self.say(self.a, prompt="<task-notification>x"), "")
        self.assertIn("shared.md", self.say(self.a))

    def test_unexpected_failure_is_reported_once(self):
        gone = self.tmp / "gone"
        self.assertIn("調べきれなかった", self.say(gone))
        self.assertEqual(self.say(gone), "")

    def test_codex_entry(self):
        hooks = self.home / ".claude" / "hooks"
        hooks.mkdir(parents=True)
        (hooks / SCRIPT.name).symlink_to(SCRIPT)
        (self.a / "shared.md").write_text("a\n")
        (self.b / "shared.md").write_text("b\n")
        self.fetch_state(begun=time.time(), done=time.time(), ok=time.time(), error=None)
        r = subprocess.run([sys.executable, str(HOOKS / "agent-hook.py"), "codex", "UserPromptSubmit"], env=self.env, text=True,
                           input=json.dumps({"session_id": "c", "cwd": str(self.a), "prompt": "続けて"}), capture_output=True, check=True)
        self.assertIn("shared.md", json.loads(r.stdout)["hookSpecificOutput"]["additionalContext"])


if __name__ == "__main__":
    unittest.main()
