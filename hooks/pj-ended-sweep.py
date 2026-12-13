#!/usr/bin/env python3
# hook-events: Stop  （settings.json に要る登録。drift-check が照合する。書式は hooks/README.md「登録」）
# hook-agents: claude codex agy  （動かすエージェント。agent-hook.py が読む。書式は hooks/README.md「複数のエージェントでのフック」）
"""終了の手順を終えた Orca の作業場を、その応答の終わりに閉じて消す。

wt-finish.sh は、終了の手順で統合した Orca の作業場の git-dir に印 `pj-ended` を置く（skills/pj/README.md
「4. Orca で開く」）。応答の終わり（Stop）に印があれば、wt-sweep.py をその作業場だけに対して、端末から
切り離して起動する。wt-sweep.py は WAIT_SEC 秒待ってから印と未コミット等を確かめ直し、Orca の端末を閉じて
作業場を消す。待つ間に人が何か打てば pj-ended-reset.py が印を消すので、閉じない。

閉じる合図は印という明示の事実だけで、時間や待機の検出は使わない。応答の終わりは、印を確かめる時点に
使うだけである。速さのため、git の1回の呼び出しで印の有無だけを見て、無ければ何もしない。どこで失敗しても
応答は止めない（常に終了コード 0、出力なし）。印を見つけた後の失敗は wt-cleanup.log に1行残す。
git の出力は UTF-8 として読む（Windows の既定の cp932 では日本語のパスで読み取りが失敗する）。
"""
import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

WAIT_SEC = os.environ.get("PJ_SWEEP_WAIT_SEC", "15")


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


def sweep_script():
    here = Path(__file__).resolve().parent  # claude-toolkit の hooks/
    for p in (here.parent / "skills" / "pj" / "scripts" / "wt-sweep.py",
              Path.home() / ".claude" / "skills" / "pj" / "scripts" / "wt-sweep.py"):
        if p.is_file():
            return p
    return None


def main():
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
        note(cwd, f"Stop フック：git で印を確かめられなかった（{type(e).__name__}）")
        return
    if len(gd) < 2 or not gd[0] or not (Path(gd[0]) / "pj-ended").exists():
        return
    script = sweep_script()
    if not script:
        note(gd[1], "Stop フック：wt-sweep.py が見つからないので閉じられない")
        return
    # 新しいセッションとして切り離す。Orca が端末を閉じるときに止めるプロセスの中に入らないようにする
    try:
        subprocess.Popen([sys.executable, str(script), "--only", gd[1], "--wait", WAIT_SEC],
                         cwd=str(Path.home()), start_new_session=True,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception as e:
        note(gd[1], f"Stop フック：wt-sweep.py を起動できなかった（{type(e).__name__}: {e}）")


if __name__ == "__main__":
    main()
