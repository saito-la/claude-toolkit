#!/usr/bin/env python3
# hook-events: SessionStart[startup|resume]  （settings.json に要る登録。drift-check が照合する。書式は hooks/README.md「登録」）
# hook-agents: claude  （動かすエージェント。agent-hook.py が読む。書式は hooks/README.md「複数のエージェントでのフック」）
"""Claude Code のセッションが、どのアカウントで動いたか（と、無人の仕組みから起動されたか）を台帳に残す。

Orca の管理アカウントは、どのアカウントで起動しても記録（projects/）を ~/.claude/projects に共有するので、
記録だけではセッションのアカウントが分からない。起動のときの CLAUDE_CONFIG_DIR（無ければ ~/.claude）の
.claude.json にあるログインのメールを、セッション ID と並べて書いておき、claude-usage スキルの export が
sessions.csv の account・run の列に写す。仕組みは hooks/README.md「セッションのアカウントの台帳」。

台帳：~/.local/state/claude-usage/session-accounts.tsv（1行「セッションID<TAB>時刻<TAB>メール<TAB>run」）。
run は無人の仕組みの印で、今は秘書の仕組み（assistant スキルの headless.mjs が ASSISTANT_HEADLESS を付ける）
だけを assistant と書く。人が開いたセッションは空。
フックの終了を妨げないよう、何があっても exit 0 で、何も出力しない。
"""
import json
import os
import sys
import time


def main():
    try:
        sid = (json.load(sys.stdin) or {}).get("session_id") or ""
    except (ValueError, OSError):
        return
    if not sid:
        return
    home = os.path.expanduser("~")
    cfg = os.environ.get("CLAUDE_CONFIG_DIR")
    path = os.path.join(cfg, ".claude.json") if cfg else os.path.join(home, ".claude.json")
    try:
        email = (json.load(open(path, encoding="utf-8")).get("oauthAccount") or {}).get("emailAddress") or ""
    except (OSError, ValueError):
        email = ""
    run = "assistant" if os.environ.get("ASSISTANT_HEADLESS") else ""
    d = os.path.join(home, ".local", "state", "claude-usage")
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "session-accounts.tsv"), "a", encoding="utf-8") as f:
        f.write("%s\t%s\t%s\t%s\n" % (sid, time.strftime("%Y-%m-%dT%H:%M:%S%z"), email, run))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
    sys.exit(0)
