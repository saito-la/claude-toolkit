#!/usr/bin/env bash
# hook-events: SessionStart[startup|resume|clear|compact]  （settings.json に要る登録。drift-check が照合する。書式は hooks/README.md「登録」）
# hook-agents: claude codex agy  （動かすエージェント。agent-hook.py が読む。書式は hooks/README.md「複数のエージェントでのフック」）
# 人物情報のプロトコル（PERSON-PROTOCOL.md と各自の補足 -local.md）を、起動・再開・/clear・会話の要約のたびに
# 文脈へ流し込む。指示ファイルから読ませただけでは、会話の要約の後に埋もれ、人名の漢字の推測を防ぐ規則が
# 効かなくなるため。仕組みは hooks/README.md「人物情報のプロトコルの読み込み」。
cat "$HOME/.claude/PERSON-PROTOCOL.md" "$HOME/.claude/PERSON-PROTOCOL-local.md" 2>/dev/null
exit 0
