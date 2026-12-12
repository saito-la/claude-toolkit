#!/usr/bin/env python3
# hook-events: Stop  （settings.json に要る登録。drift-check が照合する。書式は hooks/README.md「登録」）
# hook-agents: claude codex agy  （動かすエージェント。agent-hook.py が読む。書式は hooks/README.md「複数のエージェントでのフック」）
"""セッションが触れたリポジトリの未コミット・未 push を Stop で知らせる。止めない。

cwd のリポジトリだけでなく、セッション中に Write・Edit したファイルの属するリポジトリをすべて見る（別プロジェクトへ
書いた成果物が未追跡のまま残る事故への対策。2026-11-11 の岡田先生向けデッキ）。Bash で書いた先は拾わないので、
完全な検査ではない。終了の検査と commit & push は SESSION-END.md の Step 5 が受け持つ。

- 未コミット・未 push があれば警告（systemMessage）を出す。同じセッションでは30分に1回まで
- worktree（Orca の作業場など）のブランチの未 push は数えない。統合は終了の手順の wt-finish.sh で行うもので、
  会話の途中に積まれているのが正常なため
- block はしない。以前は直近の人の発言に「終了」等の語があると block して commit & push させたが、依頼文中の
  「終了コード0」に一致して会話の途中で統合させ、作業場を閉じさせた（2026-12-08）。自由文の語で終了を推測しない
- 何も無ければ無言。fetch はしない（遅くなるため）。未 push は upstream か origin/main との差で数える
"""
import json
import os
import subprocess
import sys
import time

WARN_INTERVAL = 1800


def git(repo, *args):
    try:
        r = subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True, timeout=10)
        return r.returncode, r.stdout
    except Exception:
        return 1, ""


def is_linked_worktree(repo):
    """本体ではない worktree か（git-dir と common-dir が違う）。"""
    rc1, gd = git(repo, "rev-parse", "--absolute-git-dir")
    rc2, cd = git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir")
    return rc1 == 0 and rc2 == 0 and gd.strip() != cd.strip()


def toplevel(path):
    d = path if os.path.isdir(path) else os.path.dirname(path)
    while d and not os.path.isdir(d) and d != "/":
        d = os.path.dirname(d)
    rc, out = git(d, "rev-parse", "--show-toplevel")
    return out.strip() if rc == 0 and out.strip() else None


def main():
    try:
        data = json.load(sys.stdin)
    except Exception:
        return
    tx = data.get("transcript_path") or ""
    events = []
    if tx and os.path.exists(tx):
        for line in open(tx, encoding="utf-8", errors="replace"):
            try:
                events.append(json.loads(line))
            except Exception:
                pass
    paths = [data.get("cwd") or os.getcwd()]
    for e in events:
        if e.get("type") != "assistant":
            continue
        for x in e.get("message", {}).get("content", []) or []:
            if isinstance(x, dict) and x.get("type") == "tool_use" and x.get("name") in ("Write", "Edit"):
                fp = x.get("input", {}).get("file_path")
                if fp:
                    paths.append(fp)
    repos = sorted({r for r in (toplevel(p) for p in set(paths)) if r})
    problems = []
    for r in repos:
        rc, st = git(r, "status", "--porcelain")
        dirty = [l for l in st.splitlines() if l.strip()] if rc == 0 else []
        ahead = 0
        if not is_linked_worktree(r):
            rc1, up = git(r, "rev-parse", "--abbrev-ref", "@{u}")
            base = up.strip() if rc1 == 0 and up.strip() else "origin/main"
            rc2, n = git(r, "rev-list", "--count", f"{base}..HEAD")
            ahead = int(n.strip()) if rc2 == 0 and n.strip().isdigit() else 0
        if dirty or ahead:
            problems.append(f"{r}：未コミット {len(dirty)} 件、未 push {ahead} コミット")
    if not problems:
        return
    msg = "未コミット・未 push のリポジトリがあります：\n" + "\n".join(problems)
    sid = data.get("session_id", "x")
    stamp = os.path.join(os.environ.get("TMPDIR", "/tmp"), f"uncommitted-repos-check-{sid}")
    try:
        if time.time() - os.path.getmtime(stamp) < WARN_INTERVAL:
            return
    except OSError:
        pass
    try:
        open(stamp, "w").close()
    except OSError:
        pass
    print(json.dumps({"systemMessage": msg}, ensure_ascii=False))


if __name__ == "__main__":
    main()
