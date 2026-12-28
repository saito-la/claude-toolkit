#!/usr/bin/env python3
# hook-events: UserPromptSubmit  （settings.json に要る登録。drift-check が照合する。書式は hooks/README.md「登録」）
# hook-agents: claude codex agy  （動かすエージェント。agent-hook.py が読む。書式は hooks/README.md「複数のエージェントでのフック」）
"""人の発言のたびに、終了の宣言を記録し直し、前の終了の印を消す。

wt-finish.sh は、終了の手順で統合した worktree の git-dir に印 `pj-ended` を置き、wt-sweep.py は印のある
作業場だけを閉じて消す（skills/pj/README.md「4. Orca で開く」）。終了の後に会話が続いたら、その作業場は
もう終わっていないので、ここで印を消し、Orca のボードの状態も「進行中」に戻す。

発言に終了の宣言（DECLARED）があれば、git-dir の `pj-end-requested` に受付時刻を残す。wt-finish.sh は、この記録が
無ければ終了の印を置かない（決まりは conventions/session-lifecycle.md）。記録だけでは統合も削除もしない。宣言の無い
発言が来れば消す。Codex では、通信切断で終了の処理が届かなかったときに気づくための監視も起動する。Orca への書き込みは
待たずに切り離す。どこで失敗しても発言は止めない（常に終了コード 0）。印を消せなかったときは
wt-cleanup.log に1行残す（残った印で、続いている作業場が閉じられうるため）。git の出力は UTF-8 として読む。

ついでに、月次報告の定期実行を新しい形に直す確かめをする（_monthly_report_selfheal。このフックは配布リポジトリへの
リンクで置かれ、多くの端末で登録済みなので、更新だけで届く。tools/monthly-report/selfheal.py）。
"""
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path


# 終了の宣言。「セッション終了の処理を調べて」「「セッション終了」と打つまで」のように、宣言でなく話題にしているものは除く。
# 閉じるのは、これに加えてエージェントが終了の手順を行ったときだけなので、言い回しは広めに拾う
DECLARED = re.compile(
    r"(?:セッション|session)\s*[はをも]?\s*(?:終了|終わり|終わって|終え|閉じ|クローズ)"
    r"(?!る?(?:の|後|時|前|と|か|まで|コード|条件|手順|処理|宣言)|し(?:たら|ない|なく|ていない|てない|ます?か)|[」』`\"'])"
    r"|\b(?:finish|end|close) (?:the |this )?session\b", re.I)
SHORT = {"終了", "終了します", "終了して", "終了してください", "終わります", "終えます", "閉じて", "閉じてください"}
PASTED = re.compile(r"<pasted_content.*?</pasted_content[^>]*>", re.S)
# 裏の処理の完了などの知らせ。人の発言ではないので、宣言も印も変えない
NOTICE = ("<task-notification", "[SYSTEM NOTIFICATION", "<agent-message")


def declared(prompt):
    text = PASTED.sub("", prompt).strip()
    return text.rstrip("。.！!") in SHORT or bool(DECLARED.search(text))


def _monthly_report_selfheal():
    # 月次報告の定期実行を新しい形に直す（tools/monthly-report/selfheal.py。Mac だけ、6時間に1回）。失敗しても何もしない
    try:
        import importlib.util
        p = Path(os.path.realpath(__file__)).parent.parent / "tools" / "monthly-report" / "selfheal.py"
        spec = importlib.util.spec_from_file_location("monthly_report_selfheal", p)
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        m.maybe_heal()
    except Exception:
        pass


def note(path, msg):
    """失敗を wt-sweep.py と同じ記録（~/.cache/pj/wt-cleanup.log）に1行残す。記録にも失敗したら諦める。"""
    try:
        log = Path.home() / ".cache" / "pj" / "wt-cleanup.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        shown = os.path.normpath(path).replace(str(Path.home()), "~", 1)
        with log.open("a", encoding="utf-8") as f:
            f.write(f"{datetime.now():%Y-%m-%d %H:%M:%S} {shown} {msg}\n")
    except Exception:
        pass


def main():
    _monthly_report_selfheal()
    # セッションを始めたフォルダ。stdin の cwd は、Bash で別の作業フォルダへ移った後はそちらを指す
    try:
        data = json.load(sys.stdin)
    except (ValueError, OSError):
        data = {}
    prompt = data.get("prompt") or ""
    if prompt.lstrip().startswith(NOTICE):
        return
    cwd = os.environ.get("CLAUDE_PROJECT_DIR") or data.get("cwd") or os.getcwd()
    try:
        gd = subprocess.run(["git", "-C", cwd, "rev-parse", "--absolute-git-dir", "--show-toplevel"],
                            capture_output=True, encoding="utf-8", errors="replace", timeout=5).stdout.split("\n")
    except Exception as e:
        note(cwd, f"発言のフック：git で終了の印を確かめられなかった（{type(e).__name__}）")
        return
    if len(gd) < 2 or not gd[0]:
        return
    mark = Path(gd[0]) / "pj-ended"
    pending = mark.with_name("pj-end-requested")
    resume = mark.exists() or pending.exists()
    try:
        if resume:
            mark.unlink(missing_ok=True)
            pending.unlink(missing_ok=True)
        orca_ws = Path.home() / "orca" / "workspaces" in Path(gd[1]).parents
        stamp = str(time.time_ns())
        if (orca_ws or "/.claude/worktrees/" in Path(gd[1]).as_posix()) and declared(prompt):
            pending.write_text(stamp, encoding="ascii")
            if data.get("agent") == "codex" and orca_ws:
                script = Path(__file__).resolve().parents[1] / "skills/pj/scripts/wt-sweep.py"
                subprocess.Popen([sys.executable, str(script), "--watch-request", gd[1], stamp],
                                 cwd=str(Path.home()), start_new_session=True, stdin=subprocess.DEVNULL,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError as e:
        note(gd[1], f"発言のフック：終了の印の更新か監視の起動に失敗（{e}）")
        return
    if not resume:
        return
    orca = shutil.which("orca") or "/Applications/Orca.app/Contents/Resources/bin/orca"
    if os.access(orca, os.X_OK):
        try:
            subprocess.Popen([orca, "worktree", "set", "--worktree", f"path:{gd[1]}", "--workspace-status", "in-progress"],
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             start_new_session=True)
        except Exception:
            pass


if __name__ == "__main__":
    main()
