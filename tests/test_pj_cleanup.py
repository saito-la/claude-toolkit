"""一時リポジトリの実際のworktreeで、終了時の原本保護を検査する。"""
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

PJ = Path(__file__).resolve().parents[1] / "skills/pj/scripts"
BASH = str(Path(shutil.which("git")).parent.parent / "bin/bash.exe") if os.name == "nt" else "bash"


def load_script(path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Cleanup(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.main = Path(tmp.name).resolve() / "main"
        self.wt = self.main.parent / "orca/workspaces/example/work tree"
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

    def submit(self, prompt):
        hook = load_script(PJ.parents[2] / "hooks/pj-ended-reset.py")
        data = {"agent": "codex", "cwd": str(self.output), "prompt": prompt}
        with (patch.object(hook, "_monthly_report_selfheal"),
              patch.object(Path, "home", return_value=self.main.parent),
              patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": str(self.output)}),
              patch("sys.stdin", io.StringIO(json.dumps(data))),
              patch.object(hook, "subprocess", wraps=subprocess) as proc):
            proc.run = subprocess.run
            proc.Popen.return_value = None
            hook.main()
            return proc.Popen.call_args

    def pending(self):
        sweep = load_script(PJ / "wt-sweep.py")
        sweep.WS_ROOT = self.main.parent / "orca/workspaces"
        sweep.LOG = self.main.parent / "cleanup.log"
        call = self.submit("セッション終了")
        gd = sweep.git_dir(self.wt)
        stamp = sweep.request(gd)
        self.assertIsNotNone(stamp)
        self.assertEqual(call.args[0][-3:], ["--watch-request", self.wt.as_posix(), stamp])
        self.assertFalse(sweep.marked(self.wt))
        w = dict(path=str(self.wt), hostId="local", workspaceKind="git", workspaceStatus="in-progress",
                 agents=[dict(state="done", agentType="codex",
                              programStatus=dict(state="error", observedAt=int(stamp) // 1_000_000 + 5000))])
        return sweep, gd, stamp, w

    def test_interrupted_turn_never_closes(self):
        sweep, gd, stamp, w = self.pending()
        with (patch.object(sweep, "worktrees", return_value=[w]),
              patch.object(sweep, "find_orca", return_value="orca"),
              patch.object(sweep, "git_dir", return_value=gd),
              patch.object(sweep, "run", return_value=(0, "")) as run,
              patch.object(sweep.time, "sleep"), patch("sys.stdout", new_callable=io.StringIO) as out):
            with patch("sys.argv", ["sweep", "--dry-run"]):
                sweep.main()
            self.assertIn("終了処理がエラーで中断", out.getvalue())
            run.assert_not_called()
            sweep.watch_request("orca", str(self.wt), stamp)
            run.assert_called_once()
            self.assertEqual(run.call_args.args[0][1:3], ["worktree", "set"])
            self.assertIn("in-review", run.call_args.args[0])
            self.assertIn("--unread", run.call_args.args[0])
            self.assertTrue((gd / "pj-end-requested").exists())

    def test_resume_or_success_stops_watch(self):
        sweep, gd, stamp, w = self.pending()
        self.submit("続けます")
        self.assertIsNone(sweep.request(gd))
        self.submit("セッションを終えます。")
        second = sweep.request(gd)
        self.assertIsNotNone(second)
        self.assertNotEqual(stamp, second)
        with patch.object(sweep, "worktrees") as listing, patch.object(sweep.time, "sleep"):
            sweep.watch_request("orca", str(self.wt), stamp)
            (gd / "pj-ended").touch()
            sweep.watch_request("orca", str(self.wt), second)
            listing.assert_not_called()
        self.assertTrue(sweep.marked(self.wt))

    def test_no_keyword_detection(self):
        self.assertIsNone(self.submit("セッション終了の処理と終了コード0を調べて"))

    def test_no_alert_for_older_error_or_working_agent(self):
        sweep, gd, stamp, w = self.pending()
        with patch.object(sweep, "run") as run, patch("sys.stdout", io.StringIO()):
            w["agents"][0]["state"] = "working"
            self.assertFalse(sweep.report_request("orca", w, gd, stamp, False))
            w["agents"][0]["state"] = "done"
            w["agents"][0]["programStatus"]["observedAt"] = 1
            self.assertFalse(sweep.report_request("orca", w, gd, stamp, False))
            run.assert_not_called()
