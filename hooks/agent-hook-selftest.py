#!/usr/bin/env python3
"""agent-hook.py の自己点検。Codex と agy の形の入力を決まった組で流し、期待どおりの出力が返るかを見る。

エージェントの版が上がって入出力の形が変わったとき、入口が黙って働かなくなるのを見つけるためのもの
（揃わない点と前提の一覧は hooks/AGENT-GAPS.md）。実際のエージェントは起動せず、~/.claude/hooks/ の
実物のスクリプトを入口経由で呼ぶ。相手に届く操作や削除は起きない入力だけを使う。

- 一時のフォルダを cwd にし、TMPDIR も一時のフォルダにする（終了の印や完了通知の状態に触れない）
- AGENT_HOOK_SELFTEST=1 を付ける。使用量の送信と設定の同期のフックは、これを見て何もしない

  python3 ~/.claude/hooks/agent-hook-selftest.py           # 結果を表示。失敗があれば終了コード 1
  python3 ~/.claude/hooks/agent-hook-selftest.py --json    # 結果を JSON で（drift-check が読む）

確かめるのは入口の読み替えと、各エージェントの出力の形まで。エージェント自身が出力をどう扱うかは
AGENT-GAPS.md の 4.4 の課題で、実際のエージェントで確かめる。
"""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HOOK = Path.home() / ".claude" / "hooks" / "agent-hook.py"


def call(agent, event, payload, env):
    r = subprocess.run([sys.executable, str(HOOK), agent, event], input=json.dumps(payload, ensure_ascii=False).encode(),
                       capture_output=True, env=env, timeout=120)
    out = r.stdout.decode("utf-8", "replace").strip()
    try:
        return json.loads(out) if out else None
    except ValueError:
        return {"_raw": out}


def main():
    as_json = "--json" in sys.argv
    tmp = Path(tempfile.mkdtemp(prefix="agent-hook-selftest-"))
    work = tmp / "work"
    work.mkdir()
    art = tmp / "agy-artifacts"
    env = dict(os.environ, TMPDIR=str(tmp), AGENT_HOOK_SELFTEST="1", PYTHONIOENCODING="utf-8")
    env.pop("CLAUDE_PROJECT_DIR", None)
    env.pop("AGENT_HOOK_DEBUG", None)
    protected = '"' + str(Path.home() / "Projects" / "zz-agent-hook-selftest-nonexistent" / "x.txt") + '"'
    md = work / "plan.md"
    md.write_text("# 計画（案）\n", encoding="utf-8")
    tx = tmp / "agy-transcript.jsonl"
    tx.write_text(json.dumps({"type": "PLANNER_RESPONSE", "content": "Here is the answer you asked for. The sky looks bright blue on a clear day like today."}) + "\n",
                  encoding="utf-8")
    cx = lambda ev, **k: dict({"hook_event_name": ev, "cwd": str(work), "session_id": "selftest-codex"}, **k)
    ag = lambda ev, **k: dict({"hookEventName": ev, "cwd": str(work), "conversationId": "selftest-agy",
                               "artifactDirectoryPath": str(art), "transcriptPath": str(tx)}, **k)
    bash = lambda c: {"tool_name": "Bash", "tool_input": {"command": c}}
    run = lambda c: {"toolCall": {"name": "run_command", "args": {"CommandLine": c}, "id": "t1"}}
    deny_codex = lambda o: bool(o) and (o.get("hookSpecificOutput") or {}).get("permissionDecision") == "deny"
    probe = "ssh example 'launchctl print gui/501/dummy_canary | head -72'"
    cases = [
        ("codex 環境の表示を拒否し入力を返さない",
         lambda: call("codex", "PreToolUse", cx("PreToolUse", **bash(probe)), env),
         lambda o: deny_codex(o) and "dummy_canary" not in str(o)),
        ("agy 環境の表示を拒否し入力を返さない",
         lambda: call("agy", "PreToolUse", ag("PreToolUse", **run(probe)), env),
         lambda o: bool(o) and o.get("decision") == "deny" and "dummy_canary" not in str(o)),
        ("codex 削除の検査が止める", lambda: call("codex", "PreToolUse", cx("PreToolUse", **bash("rm " + protected)), env), deny_codex),
        ("codex 普通のコマンドは黙って通す", lambda: call("codex", "PreToolUse", cx("PreToolUse", **bash("echo ok")), env), lambda o: o is None),
        ("codex 見出しの検査が apply_patch の後に指摘する", lambda: call("codex", "PostToolUse", cx(
            "PostToolUse", tool_name="apply_patch", tool_input={"command": "*** Begin Patch\n*** Add File: plan.md\n+# 計画（案）\n*** End Patch"}), env),
         lambda o: bool(o) and o.get("decision") == "block" and "見出し" in (o.get("reason") or "")),
        ("codex 依頼の控え（UserPromptSubmit）", lambda: call("codex", "UserPromptSubmit", cx("UserPromptSubmit", prompt="空の色を教えて"), env),
         lambda o: o is None or isinstance(o, dict)),
        ("codex 言語の検査が英語の応答を止める", lambda: call("codex", "Stop", cx(
            "Stop", stop_hook_active=False, last_assistant_message="Here is the answer you asked for. The sky looks bright blue on a clear day like today."), env),
         lambda o: bool(o) and o.get("decision") == "block" and "日本語" in (o.get("reason") or "")),
        ("codex 起動時に人物情報のプロトコルを渡す", lambda: call("codex", "SessionStart", cx("SessionStart", source="startup"), env),
         lambda o: bool(o) and "人物情報" in ((o.get("hookSpecificOutput") or {}).get("additionalContext") or "")),
        ("agy 削除の検査が止める", lambda: call("agy", "PreToolUse", ag("PreToolUse", **run("rm " + protected)), env),
         lambda o: bool(o) and o.get("decision") == "deny"),
        ("agy 普通のコマンドは何も出力しない（{} は拒否になる）", lambda: call("agy", "PreToolUse", ag("PreToolUse", **run("echo ok")), env),
         lambda o: o is None),
        ("agy MCP の予約送信を送信の検査が止める（ask を deny に）", lambda: call("agy", "PreToolUse", ag("PreToolUse", toolCall={
            "name": "call_mcp_tool", "args": {"ServerName": "gmail-private", "ToolName": "schedule_draft",
                                              "Arguments": {"draft_id": "selftest"}}, "id": "t3"}), env),
         lambda o: bool(o) and o.get("decision") == "deny" and "schedule_draft" in (o.get("reason") or "")),
        ("agy MCP の読むだけのツールは何も出力しない", lambda: call("agy", "PreToolUse", ag("PreToolUse", toolCall={
            "name": "call_mcp_tool", "args": {"ServerName": "gcal-utokyo", "ToolName": "list_calendars", "Arguments": {}},
            "id": "t4"}), env), lambda o: o is None),
        ("agy 見出しの検査の指摘を置く", lambda: call("agy", "PostToolUse", ag("PostToolUse", toolCall={
            "name": "write_file", "args": {"Path": str(md), "Content": "# 計画（案）\n"}, "id": "t2"}), env),
         lambda o: o == {}),
        ("agy 置いた指摘を次の呼び出しの前に渡す", lambda: call("agy", "PreInvocation", ag("PreInvocation", invocationNum=1), env),
         lambda o: bool(o) and any("見出し" in json.dumps(s, ensure_ascii=False) for s in o.get("injectSteps", []))),
        ("agy 依頼の控え（ターンの最初の PreInvocation）", lambda: call("agy", "PreInvocation", ag(
            "PreInvocation", invocationNum=0, lastUserInput="空の色を教えて"), env),
         lambda o: isinstance(o, dict)),
        ("agy 言語の検査が英語の応答に出し直しを求める", lambda: call("agy", "Stop", ag("Stop", continuationActive=False), env),
         lambda o: bool(o) and o.get("decision") == "continue" and "日本語" in (o.get("reason") or "")),
        ("agy 起動時に人物情報のプロトコルを渡す", lambda: call("agy", "SessionStart", ag("SessionStart"), env),
         lambda o: bool(o) and "人物情報" in json.dumps(o.get("injectSteps", []), ensure_ascii=False)),
    ]
    # 通知の有無を同じ模擬入力で照合する。渡す先はフックだけで、コマンドは実行しない。
    for mode in ("all", "externalOnly", "none"):
        command = f"node x.mjs --sendUpdates={mode}"
        allow = lambda o: o is None
        deny_agy = lambda o: bool(o) and o.get("decision") == "deny"
        cases.extend([
            (f"codex 予定の通知設定 {mode}",
             lambda c=command: call("codex", "PreToolUse", cx("PreToolUse", **bash(c)), env),
             allow if mode == "none" else deny_codex),
            (f"agy 予定の通知設定 {mode}",
             lambda c=command: call("agy", "PreToolUse", ag("PreToolUse", **run(c)), env),
             allow if mode == "none" else deny_agy),
        ])
    cases.append(("codex 自己点検のファイルを読める",
                  lambda: call("codex", "PreToolUse", cx("PreToolUse", **bash(f'head -n 1 "{Path(__file__).resolve()}"')), env),
                  lambda o: o is None))
    if os.name == "nt":
        cases.append(("codex PowerShellの削除を止める", lambda: call(
            "codex", "PreToolUse", cx("PreToolUse", **bash("Remove-Item -LiteralPath " + protected)), env), deny_codex))
    results = []
    for name, fn, ok in cases:
        try:
            out = fn()
            passed = bool(ok(out))
        except Exception as e:  # noqa: BLE001
            out, passed = repr(e), False
        results.append({"case": name, "ok": passed, "out": out if not passed else None})
    failed = [r for r in results if not r["ok"]]
    if as_json:
        print(json.dumps({"failed": len(failed), "total": len(results), "results": results}, ensure_ascii=False))
    else:
        for r in results:
            print(("OK  " if r["ok"] else "NG  ") + r["case"] + ("" if r["ok"] else "  → " + json.dumps(r["out"], ensure_ascii=False)[:300]))
        print("%d 件中 %d 件が期待どおり" % (len(results), len(results) - len(failed)))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
