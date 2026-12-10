#!/usr/bin/env python3
# hook-events: UserPromptSubmit  （settings.json に要る登録。drift-check が照合する。書式は hooks/README.md「登録」）
# hook-agents: claude codex agy  （動かすエージェント。agent-hook.py が読む。書式は hooks/README.md「複数のエージェントでのフック」）
"""終了を宣言した作業場で人がまた発言したら、終了の印を消す。

wt-finish.sh は、終了の手順で統合した worktree の git-dir に印 `pj-ended` を置き、wt-sweep.py は印のある
作業場だけを閉じて消す（skills/pj/README.md「4. Orca で開く」）。終了の後に会話が続いたら、その作業場は
もう終わっていないので、ここで印を消し、Orca のボードの状態も「進行中」に戻す。人の発言という明示の
事実だけを見て、発言の中身からは何も推測しない。

速さのため、git の1回の呼び出しで印の有無だけを見る。印が無ければ何もしない。Orca への書き込みは
待たずに切り離す。どこで失敗しても発言は止めない（常に終了コード 0）。印を消せなかったときは
wt-cleanup.log に1行残す（残った印で、続いている作業場が閉じられうるため）。git の出力は UTF-8 として読む。

ついでに、月次報告の定期実行を新しい形に直す確かめをする（_monthly_report_selfheal。このフックは配布リポジトリへの
リンクで置かれ、多くの端末で登録済みなので、更新だけで届く。tools/monthly-report/selfheal.py）。
"""
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path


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
    cwd = os.environ.get("CLAUDE_PROJECT_DIR")
    if not cwd:
        try:
            cwd = json.load(sys.stdin).get("cwd") or os.getcwd()
        except Exception:
            cwd = os.getcwd()
    try:
        gd = subprocess.run(["git", "-C", cwd, "rev-parse", "--absolute-git-dir", "--show-toplevel"],
                            capture_output=True, encoding="utf-8", errors="replace", timeout=5).stdout.split("\n")
    except Exception as e:
        note(cwd, f"発言のフック：git で終了の印を確かめられなかった（{type(e).__name__}）")
        return
    if len(gd) < 2 or not gd[0]:
        return
    mark = Path(gd[0]) / "pj-ended"
    if not mark.exists():
        return
    try:
        mark.unlink()
    except OSError as e:
        note(gd[1], f"発言のフック：終了の印を消せなかった（{e}）")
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
