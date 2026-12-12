#!/usr/bin/env python3
"""以前の Codex の入口（PreToolUse だけ）。今は agent-hook.py が全イベントを受け持つ。

/etc/codex/hooks.json を新しい codex-system-hooks.json に置き換えていない端末のために残す。
中身は agent-hook.py の codex PreToolUse をそのまま呼ぶだけで、どのフックを動かすかは
各スクリプトの冒頭の `# hook-agents:` が決める（hooks/README.md「複数のエージェントでのフック」）。
"""
import os
import sys

if __name__ == "__main__":
    here = os.path.dirname(os.path.realpath(__file__))
    os.execv(sys.executable, [sys.executable, os.path.join(here, "agent-hook.py"), "codex", "PreToolUse"])
