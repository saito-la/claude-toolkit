"""一時リポジトリの実際のworktreeで、終了時の原本保護を検査する。"""
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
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

    def finish(self, *args):
        """作業場の中で wt-finish.sh を動かし、終了の印が置かれたかと出力を返す。Orca は動かさない。"""
        home = self.main.parent
        fake = home / "bin"
        fake.mkdir(exist_ok=True)
        (fake / "orca").write_text("#!/bin/sh" + chr(10) + "exit 1" + chr(10))
        (fake / "orca").chmod(0o755)
        for repo, cmd in ((self.main, ["init", "--bare", str(home / "origin.git")]),
                          (self.main, ["remote", "add", "origin", str(home / "origin.git")]),
                          (self.main, ["push", "origin", "HEAD:main"]), (self.main, ["fetch", "origin"])):
            subprocess.run(["git", *cmd], cwd=repo, capture_output=True)
        env = dict(os.environ, HOME=str(home), PATH=f"{fake}{os.pathsep}{os.environ['PATH']}")
        r = subprocess.run([BASH, str(PJ / "wt-finish.sh"), *args], cwd=self.wt, env=env,
                           capture_output=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)
        mark = self.main / ".git/worktrees" / self.wt.name.replace(" ", "-") / "pj-ended"
        return mark.exists() or (load_script(PJ / "wt-sweep.py").marked(self.wt)), r.stdout

    def say_claude(self, prompt):
        """Claude の会話での発言。宣言の記録が残ったかを返す。"""
        hook = load_script(PJ.parents[2] / "hooks/pj-ended-reset.py")
        with (patch.object(hook, "_monthly_report_selfheal"),
              patch.object(Path, "home", return_value=self.main.parent),
              patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": str(self.output)}),
              patch("sys.stdin", io.StringIO(json.dumps({"prompt": prompt}))),
              patch.object(hook, "subprocess", wraps=subprocess) as proc):
            proc.run = subprocess.run
            proc.Popen.return_value = None
            hook.main()
        sweep = load_script(PJ / "wt-sweep.py")
        return sweep.request(sweep.git_dir(self.wt)) is not None

    def test_close_needs_declaration(self):
        ended, out = self.finish()
        self.assertFalse(ended)
        self.assertIn("終了の宣言の記録が無い", out)
        self.assertTrue(self.say_claude("送信したので確認して。セッション終了"))
        self.assertFalse(self.finish("--keep")[0])
        self.assertFalse(self.say_claude("続けて"))
        self.assertFalse(self.finish()[0])
        self.assertTrue(self.say_claude("セッション終了"))
        self.assertTrue(self.say_claude("<task-notification>終わった</task-notification>"))
        self.assertTrue(self.finish()[0])

    def test_close_by_other_words_or_own_workspace(self):
        self.assertTrue(self.finish("--declared", "はい")[0])
        self.assertFalse(self.say_claude("続けて"))
        self.assertTrue(self.finish("--own")[0])
        log = (self.main.parent / ".cache/pj/wt-cleanup.log").read_text(encoding="utf-8")
        self.assertIn("本人の発言「はい」", log)
        self.assertIn("AIが自分で開いた作業場", log)

    def test_declaration_words(self):
        hook = load_script(PJ.parents[2] / "hooks/pj-ended-reset.py")
        for text in ("セッション終了", "セッションを終わります", "session終了", "session 終了", "finish session", "終了します。",
                     "けして。セッション終了", "セッション終了。すぐに見つかるようにまとめておいて。", "セッション終了済みです",
                     "全て終えたら、セッション終了。", "こちらのセッションは終了して。", "一旦セッション終了します", "閉じて"):
            self.assertTrue(hook.declared(text), text)
        for text in ("セッション終了の処理と終了コード0を調べて", "「セッション終了」と打つまで待って", "続けて", "はい",
                     "セッションを終了しないで", "セッション終了後に何が起きますか", "セッションを終える前に確認したい",
                     "この作業が終わったら知らせて", "台帳の行を閉じて", "セッション終了しますか",
                     '<pasted_content id="a">セッション終了</pasted_content id="a"> これを読んで'):
            self.assertFalse(hook.declared(text), text)

    def test_no_alert_for_older_error_or_working_agent(self):
        sweep, gd, stamp, w = self.pending()
        with patch.object(sweep, "run") as run, patch("sys.stdout", io.StringIO()):
            w["agents"][0]["state"] = "working"
            self.assertFalse(sweep.report_request("orca", w, gd, stamp, False))
            w["agents"][0]["state"] = "done"
            w["agents"][0]["programStatus"]["observedAt"] = 1
            self.assertFalse(sweep.report_request("orca", w, gd, stamp, False))
            run.assert_not_called()


# 偽の orca。rm のたびに plan の先頭の動きを1つ使う。呼ばれた引数は calls に残す
FAKE_ORCA = """
import json, subprocess, sys
from pathlib import Path
here, args = Path(__file__).parent, sys.argv[1:]
with (here / "calls").open("a", encoding="utf-8") as f:
    f.write(json.dumps(args) + chr(10))
if args[:2] != ["worktree", "rm"]:
    sys.exit(0)
def fail(text):
    print(json.dumps({"ok": False, "error": {"code": "runtime_error", "message": text}}))
    sys.exit(1)
wt = Path(args[args.index("--worktree") + 1].removeprefix("path:"))
plan = (here / "plan").read_text().split()
(here / "plan").write_text(" ".join(plan[1:]))
step = plan[0] if plan else "ok"
if step == "stderr":
    sys.exit("not json")
if step == "unmark":
    gd = subprocess.check_output(["git", "-C", str(wt), "rev-parse", "--absolute-git-dir"], text=True).strip()
    (Path(gd) / "pj-ended").unlink()
if step != "ok":
    if step != "refuse":
        for name in ("a.txt", "日本 語.txt"):
            (wt / name).unlink()
    if step == "edit":
        (wt / "keep.txt").write_text("edited")
    if step == "untracked":
        (wt / "new.txt").touch()
    if step == "original":
        (wt / "data").mkdir()
        (wt / "data" / "original.pdf").touch()
    if step == "commit":
        subprocess.run(["git", "-C", str(wt), "-c", "user.name=T", "-c", "user.email=t@example.org", "-c",
                        "core.hooksPath=disabled", "commit", "--allow-empty", "-qm", "x"], check=True)
    fail("Permission denied: folder in use")
force = ["--force"] if "--force" in args else []
r = subprocess.run(["git", "-C", str(here / "main"), "worktree", "remove", *force, str(wt)],
                   capture_output=True, text=True)
if r.returncode:
    fail(r.stderr)
print(json.dumps({"ok": True, "result": {"removed": True}}))
"""


class Removal(unittest.TestCase):
    """削除の失敗・やり直し・途中まで消えた作業場の回復。実際の Orca は使わない。"""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.main = self.root / "main"
        self.wt = self.root / "orca/workspaces/example/work tree"
        self.main.mkdir()
        self.git("init", "-b", "main")
        (self.main / ".gitignore").write_text("data/")
        for name in ("a.txt", "日本 語.txt", "keep.txt"):
            (self.main / name).write_text(name, encoding="utf-8")
        self.git("add", ".")
        self.git("commit", "-m", "init")
        self.git("init", "--bare", str(self.root / "origin.git"))
        self.git("remote", "add", "origin", str(self.root / "origin.git"))
        self.git("push", "origin", "main")
        self.git("worktree", "add", "-b", "session", str(self.wt))
        (self.root / "fake.py").write_text(FAKE_ORCA, encoding="utf-8")
        self.sweep = load_script(PJ / "wt-sweep.py")
        self.sweep.WS_ROOT = self.root / "orca/workspaces"
        self.sweep.LOG = self.root / "cleanup.log"
        self.gd = self.sweep.git_dir(self.wt)
        self.last = int(time.time() * 1000)
        (self.gd / "pj-ended").touch()

    def git(self, *args):
        subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.org",
                        "-c", "core.hooksPath=disabled", *args], cwd=self.main, check=True, capture_output=True)

    def go(self, plan, *argv, only=True, force=False):
        """plan の動きをする偽の orca で片付けを1回走らせ、（記録, rm の回数, 出力）を返す。"""
        (self.root / "plan").write_text(plan)
        for name in ("calls", "cleanup.log"):
            (self.root / name).unlink(missing_ok=True)
        real, w = self.sweep.run, dict(path=str(self.wt), hostId="local", workspaceKind="git", lastActivityAt=1)

        def run(args, **kw):
            if args[0] == "orca":
                args = [sys.executable, "-X", "utf8", str(self.root / "fake.py"), *args[1:]]
            elif args[0] == "bash":
                args = [BASH, *args[1:]]
            return real(args, **kw)

        with (patch.object(self.sweep, "run", run), patch.object(self.sweep, "find_orca", return_value="orca"),
              patch.object(self.sweep, "worktrees", return_value=[w]), patch.object(self.sweep.time, "sleep"),
              patch("sys.argv", ["sweep", *(["--only", str(self.wt)] if only else []), *argv]),
              patch("sys.stdout", new_callable=io.StringIO) as out):
            self.sweep.main()
        calls = self.root / "calls"
        lines = [json.loads(x) for x in calls.read_text(encoding="utf-8").splitlines()] if calls.exists() else []
        self.assertEqual({"--force" in x for x in lines if x[:2] == ["worktree", "rm"]} - {force}, set())
        log = self.sweep.LOG.read_text(encoding="utf-8") if self.sweep.LOG.exists() else ""
        return log, sum(x[:2] == ["worktree", "rm"] for x in lines), out.getvalue()

    def test_retry_after_refusal(self):
        log, n, _ = self.go("refuse stderr")
        self.assertEqual(n, 3)
        self.assertFalse(self.wt.exists())
        self.assertIn("runtime_error: Permission denied: folder in use", log)
        self.assertIn("not json", log)

    def test_partial_removal_recovers_in_same_run(self):
        log, n, _ = self.go("partial")
        self.assertEqual(n, 2)
        self.assertIn("ファイル2件を戻した", log)
        self.assertFalse(self.wt.exists())

    def test_partial_removal_recovers_in_later_sweep(self):
        _, n, _ = self.go("partial", only=False)
        self.assertEqual(n, 1)  # 拾い直しは待たせない
        self.assertFalse((self.wt / "a.txt").exists())
        _, n, out = self.go("", "--dry-run", only=False)
        self.assertEqual(n, 0)
        self.assertIn("2件を戻してから", out)
        self.assertFalse((self.wt / "a.txt").exists())
        _, n, _ = self.go("", only=False)
        self.assertEqual(n, 1)
        self.assertFalse(self.wt.exists())

    def stale(self, *argv, days=8, **w):
        """印の無い作業場を1回点検し、（Orca への変更, 出力）を返す。"""
        (self.gd / "pj-ended").unlink(missing_ok=True)
        last = self.last - days * 86_400_000
        w = dict(path=str(self.wt), hostId="local", workspaceKind="git", workspaceStatus="in-progress",
                 lastActivityAt=last) | w
        real, calls = self.sweep.run, []

        def run(args, **kw):
            if args[0] == "orca":
                calls.append(args[1:])
                return 0, ""
            return real([BASH, *args[1:]] if args[0] == "bash" else args, **kw)

        with (patch.object(self.sweep, "run", run), patch.object(self.sweep, "find_orca", return_value="orca"),
              patch.object(self.sweep, "worktrees", return_value=[w]), patch("sys.argv", ["sweep", *argv]),
              patch("sys.stdout", new_callable=io.StringIO) as out):
            self.sweep.main()
        self.assertTrue(self.wt.exists())
        self.assertTrue(all(x[:2] == ["worktree", "set"] for x in calls), calls)  # 閉じる・消す操作は呼ばない
        return calls, out.getvalue()

    def ai(self, *argv, hours=25, **w):
        """Orca で開いた記録の無い作業場を1回点検し、（作業場が残ったか, rm の回数, 出力）を返す。"""
        (self.gd / "pj-ended").unlink(missing_ok=True)
        at = time.time() - hours * 3600
        os.utime(self.gd / "logs/HEAD", (at, at))
        (self.root / "plan").write_text("")
        w = dict(path=str(self.wt), hostId="local", workspaceKind="git", lastActivityAt=int(at * 1000), agents=[],
                 liveTerminalCount=0) | w
        other = dict(path=str(self.main), isMainWorktree=False, createdAt=w.pop("other", 1))
        real, rm = self.sweep.run, []

        def run(args, **kw):
            if args[0] == "orca":
                rm.extend([1] if args[1:3] == ["worktree", "rm"] else [])
                args = [sys.executable, "-X", "utf8", str(self.root / "fake.py"), *args[1:]]
            return real([BASH, *args[1:]] if args[0] == "bash" else args, **kw)

        with (patch.object(self.sweep, "run", run), patch.object(self.sweep, "find_orca", return_value="orca"),
              patch.object(self.sweep, "worktrees", return_value=[w, other]), patch.object(self.sweep.time, "sleep"),
              patch("sys.argv", ["sweep", *argv]), patch("sys.stdout", new_callable=io.StringIO) as out):
            self.sweep.main()
        return self.wt.exists(), len(rm), out.getvalue()

    def test_ai_made_is_removed_when_done(self):
        self.assertEqual(self.ai("--dry-run")[:2], (True, 0))
        self.assertEqual(self.ai()[:2], (False, 1))

    def test_ai_made_in_use_or_unfinished_is_kept(self):
        for w in (dict(hours=1), dict(liveTerminalCount=1), dict(agents=[dict(state="done")]), dict(isPinned=True)):
            with self.subTest(w):
                self.assertEqual(self.ai(**w)[:2], (True, 0))
        (self.wt / "new.txt").touch()
        self.assertEqual(self.ai()[:2], (True, 0))
        self.assertFalse((self.gd / "pj-ended").exists())

    def test_opened_by_person_is_never_treated_as_ai_made(self):
        for w in (dict(createdAt=1), dict(creatorProvenance=dict(kind="host")), dict(other=None)):
            with self.subTest(w):
                self.assertEqual(self.ai(hours=9999, **w)[:2], (True, 0))

    def test_stale_is_flagged_once_and_never_closed(self):
        calls, out = self.stale("--dry-run")
        self.assertEqual(calls, [])
        self.assertIn("放置", out)
        calls, _ = self.stale()
        self.assertEqual(len(calls), 1)
        self.assertIn("in-review", calls[0])
        self.assertIn("--unread", calls[0])
        self.assertIn("残すものは無い", calls[0][calls[0].index("--comment") + 1])
        self.assertEqual(self.stale(workspaceStatus="in-review")[0], [])
        self.assertIn("放置", self.stale("--dry-run", workspaceStatus="in-review")[1])

    def test_stale_reports_what_remains(self):
        (self.wt / "new.txt").touch()
        self.assertIn("未コミットの変更がある", self.stale()[1])

    def test_stale_reason_survives_failed_fetch(self):
        self.git("remote", "set-url", "origin", str(self.root / "missing.git"))
        self.assertIn("残すものは無い", self.stale()[1])
        (self.gd / "pj-ended").touch()  # 消すほうは、最新を確かめられなければ残す
        self.assertIn("最新状態を確認できない", self.go("")[0])
        self.assertTrue(self.wt.exists())

    def test_stale_is_cleared_when_work_resumes(self):
        self.stale()
        calls, _ = self.stale(days=0, workspaceStatus="in-review", comment=self.sweep.STALE_NOTE + "x")
        self.assertEqual(len(calls), 1)
        self.assertIn("in-progress", calls[0])
        self.assertEqual(calls[0][calls[0].index("--comment") + 1], "")
        self.assertFalse((self.gd / "pj-stale").exists())

    def test_stale_leaves_others_alone(self):
        for w in (dict(days=6), dict(isPinned=True), dict(agents=[dict(state="working")]), dict(lastActivityAt=0)):
            with self.subTest(w):
                self.assertEqual(self.stale(**w), ([], ""))
        self.assertNotIn("--comment", self.stale(comment="自分で書いたメモ")[0][0])

    def test_gives_up_after_retries(self):
        _, n, _ = self.go("refuse " * 9)
        self.assertEqual(n, 1 + len(self.sweep.RETRY_SEC))
        self.assertTrue((self.wt / "a.txt").exists())

    def test_other_changes_are_kept(self):
        for step, why in (("edit", "未コミットの変更"), ("untracked", "未コミットの変更"),
                          ("commit", "無いコミット"), ("original", "原本がある")):
            with self.subTest(step):
                self.setUp()
                log, n, _ = self.go(step)
                self.assertEqual(n, 1)
                self.assertIn(why, log)
                self.assertFalse((self.wt / "a.txt").exists())  # 戻しもしない
                self.assertEqual(self.go("")[1], 0)
                self.assertTrue((self.wt / "keep.txt").exists())

    def test_deleted_by_user_is_kept(self):
        (self.wt / "a.txt").unlink()
        log, n, _ = self.go("")
        self.assertEqual(n, 0)
        self.assertIn("未コミットの変更がある", log)

    def test_failure_before_new_mark_is_ignored(self):
        self.go("partial", only=False)
        os.utime(self.gd / "pj-ended", ns=(1, 1))  # 会話が続き、終了の印が置き直された
        self.assertEqual(self.go("")[1], 0)
        self.assertFalse((self.wt / "a.txt").exists())

    def test_unmarked_during_retry_stops(self):
        log, n, _ = self.go("unmark")
        self.assertEqual(n, 1)
        self.assertIn("終了の印が無いので残す", log)
        self.assertFalse((self.wt / "a.txt").exists())

    def test_deleted_submodule_is_not_restored(self):
        sub = self.root / "sub"
        self.git("init", "-b", "main", str(sub))
        self.git("-C", str(sub), "commit", "--allow-empty", "-m", "init")
        self.git("-C", str(self.wt), "-c", "protocol.file.allow=always", "submodule", "add", str(sub), "sub")
        self.git("-C", str(self.wt), "commit", "-m", "sub")
        self.git("-C", str(self.wt), "push", "origin", "HEAD:main")
        (self.gd / "pj-remove-failed").write_text(self.sweep.mark_time(self.gd))
        (self.wt / "sub/.git").unlink()
        (self.wt / "sub").rmdir()
        self.assertEqual(self.sweep.deleted_files(self.wt), [])
        self.assertEqual(self.go("")[1], 0)

    def add_submodule(self):
        """作業場にサブモジュールを足して統合し、サブモジュールの作業ツリーを返す。"""
        env = patch.dict(os.environ, {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "protocol.file.allow",
                                      "GIT_CONFIG_VALUE_0": "always"})
        env.start()
        self.addCleanup(env.stop)
        src, sub = self.root / "sub-src", self.wt / "vendor/部品"
        self.git("init", "-b", "main", str(src))
        (src / ".gitignore").write_text("data/")
        self.git("-C", str(src), "add", ".")
        self.git("-C", str(src), "commit", "-m", "init")
        self.git("init", "--bare", str(self.root / "sub.git"))
        self.git("-C", str(src), "push", str(self.root / "sub.git"), "main")
        self.git("-C", str(self.root / "sub.git"), "symbolic-ref", "HEAD", "refs/heads/main")
        self.git("-C", str(self.wt), "submodule", "add", str(self.root / "sub.git"), "vendor/部品")
        self.git("-C", str(self.wt), "commit", "-m", "sub")
        self.git("-C", str(self.wt), "push", "origin", "HEAD:main")
        return sub

    def test_clean_submodule_is_removed_with_force(self):
        self.add_submodule()
        log, n, _ = self.go("", force=True)
        self.assertEqual(n, 1)
        self.assertIn("閉じて消した", log)
        self.assertFalse(self.wt.exists())

    def test_submodule_work_is_kept(self):
        def commit(sub):
            self.git("-C", str(sub), "commit", "--allow-empty", "-m", "x")

        def detached(sub):
            self.git("-C", str(sub), "checkout", "--detach")
            commit(sub)
            self.git("-C", str(self.wt), "commit", "-am", "pin")
            self.git("-C", str(self.wt), "push", "origin", "HEAD:main")

        def side_branch(sub):
            self.git("-C", str(sub), "checkout", "-b", "side")
            commit(sub)
            self.git("-C", str(sub), "checkout", "main")

        def stash(sub):
            (sub / ".gitignore").write_text("data/ x")
            self.git("-C", str(sub), "stash")

        def original(sub):
            (sub / "data").mkdir()
            (sub / "data/original.pdf").touch()

        def hidden_edit(sub):  # 親の status に出ない設定でも見つける
            self.git("-C", str(self.wt), "config", "submodule.vendor/部品.ignore", "all")
            (sub / "new.txt").touch()

        def deinit(sub):
            self.git("-C", str(self.wt), "submodule", "deinit", "-f", "--all")

        def offline(sub):
            self.git("-C", str(sub), "remote", "set-url", "origin", str(self.root / "missing.git"))

        for change, why in ((detached, "リモートに無い"), (side_branch, "リモートに無い"), (stash, "リモートに無い"),
                            (original, "原本がある"), (hidden_edit, "に未コミットの変更"),
                            (deinit, "記録が残っている"), (offline, "最新状態を確認できない")):
            with self.subTest(change.__name__):
                self.setUp()
                change(self.add_submodule())
                log, n, _ = self.go("")
                self.assertEqual(n, 0)
                self.assertIn(why, log)
                self.assertTrue(self.wt.exists())
