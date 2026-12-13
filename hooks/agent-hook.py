#!/usr/bin/env python3
"""Claude Code のフック（~/.claude/hooks/ のスクリプト）を、Codex CLI と Antigravity CLI（agy）でも同じに動かす入口。

使い方（各エージェントの hooks.json から呼ばれる）：

  agent-hook.py codex <Codex のイベント名>   # SessionStart・UserPromptSubmit・PreToolUse・PostToolUse・Stop・SessionEnd
  agent-hook.py agy   <agy のイベント名>     # SessionStart・PreInvocation・PreToolUse・PostToolUse・Stop

どのフックをどのイベントで動かすかの正本は、各スクリプトの冒頭の2行で、ここには一覧を持たない。

  # hook-events: Stop PreToolUse[Bash]   … Claude Code のイベント名と matcher（hooks/README.md「登録」）
  # hook-agents: claude codex agy        … 動かすエージェント。この行が無いスクリプトは Claude Code だけ

このスクリプトは、エージェントの入力を Claude Code の形に読み替えてスクリプトを呼び、スクリプトの出力を
そのエージェントの形に読み替えて返す。スクリプトの側は Claude Code の入出力だけを知っていればよい。

- Codex は入出力がほぼ Claude Code と同じ。違いは、PreToolUse の ask を扱えない（deny に読み替える）ことと、
  ファイルの編集が apply_patch の1つのツールで来ること（パッチを読み、ファイルごとの Write・Edit に分ける）
- agy は入力が camelCase で、ツール名と引数が違う（run_command の CommandLine、write_file の Path・Content、
  edit_file の Path・Target・Replacement、MCP は call_mcp_tool の ServerName・ToolName・Arguments を
  mcp__<server>__<tool> に）。UserPromptSubmit に当たるイベントは無いので、各ターンの最初の
  PreInvocation（invocationNum が 0）を当てる。PostToolUse は結果に意見を添える手段が無いので、知らせたい
  ことを会話ごとの小さなファイルに置き、次の PreInvocation でシステムメッセージとして渡す
- エージェントの transcript はスクリプトに渡さない（形が Claude Code と違い、読み違えるため）。代わりに、依頼の文・
  Write と Edit で書いたファイル・最後の応答を、Claude Code の transcript と同じ形の控えに書き足し、その控えを
  transcript_path として渡す（~/.cache/agent-hook/transcripts/、本人だけが読める）。agy の Stop には最後の応答の
  本文が来ないので、agy の transcript から取り出して last_assistant_message と控えに入れる

どこで失敗しても、エージェントの動きは止めない（例外は握りつぶし、何も返さない）。環境変数 AGENT_HOOK_DEBUG に
フォルダを渡すか、~/.cache/agent-hook/debug/ を作っておくと、受け取った入力と返した出力をそこに書く（確かめるとき用）。設計と経緯は hooks/README.md
「複数のエージェントでのフック」、エージェントごとの違いと版が上がったときに測り直す項目は hooks/AGENT-GAPS.md。
"""
import json
import os
import re
import subprocess
import shutil
import sys
import time
from pathlib import Path

HOOKS_DIR = Path.home() / ".claude" / "hooks"
SELF_NAMES = {"agent-hook.py", "codex-guard.py"}
EVENTS_RE = re.compile(r"^# hook-events:\s*(.+?)(?:\s{2,}|$)", re.M)
AGENTS_RE = re.compile(r"^# hook-agents:\s*(.+?)(?:\s{2,}|$)", re.M)
TOKEN_RE = re.compile(r"^([A-Za-z]+)(?:\[(.*)\])?$")
SCRIPT_TIMEOUT = 45

AGY_TOOLS = {
    "run_command": ("Bash", lambda a: {"command": a.get("CommandLine", "")}),
    "write_file": ("Write", lambda a: {"file_path": a.get("Path", ""), "content": a.get("Content", "")}),
    "edit_file": ("Edit", lambda a: {"file_path": a.get("Path", ""), "old_string": a.get("Target", ""),
                                     "new_string": a.get("Replacement", "")}),
}


# ---- 宣言の読み取り ---------------------------------------------------------------

def declared(path):
    """スクリプトの冒頭から (イベントと matcher の組の一覧, エージェントの集合) を読む。"""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            head = "".join(f.readline() for _ in range(8))
    except OSError:
        return [], set()
    ev = EVENTS_RE.search(head)
    ag = AGENTS_RE.search(head)
    pairs = []
    for tok in (ev.group(1).split() if ev else []):
        m = TOKEN_RE.match(tok)
        if m:
            pairs.append((m.group(1), m.group(2)))
    return pairs, set(ag.group(1).split()) if ag else {"claude"}


def matches(matcher, value):
    if matcher in (None, "", "*"):
        return True
    try:
        return re.fullmatch(matcher, value or "") is not None
    except re.error:
        return matcher == value


def scripts_for(agent, event, value):
    out = []
    for p in sorted(HOOKS_DIR.glob("*")):
        if os.environ.get("AGENT_HOOK_SELFTEST") == "1" and p.name.startswith("notify-chat"):
            continue
        if p.name in SELF_NAMES or p.suffix not in (".py", ".sh") or not p.is_file():
            continue
        pairs, agents = declared(p)
        if agent not in agents:
            continue
        # Codex と agy の PostToolUse は失敗したツールの後にも来るので、Claude Code の PostToolUseFailure の宣言も拾う
        evs = {event, "PostToolUseFailure"} if event == "PostToolUse" else {event}
        if any(e in evs and matches(m, value) for e, m in pairs):
            out.append(p)
    return out


# ---- 入力の読み替え ---------------------------------------------------------------

def parse_patch(patch, cwd):
    """apply_patch のパッチを、ファイルごとの (Claude のツール名, tool_input) に分ける。"""
    out, cur = [], None
    for line in (patch or "").split("\n"):
        m = re.match(r"^\*\*\* (Add|Update|Delete) File: (.+)$", line)
        if m:
            cur = {"kind": m.group(1), "path": m.group(2).strip(), "plus": [], "minus": []}
            out.append(cur)
            continue
        m = re.match(r"^\*\*\* Move to: (.+)$", line)
        if m and cur:
            cur["path"] = m.group(1).strip()
            continue
        if cur is None or line.startswith("***") or line.startswith("@@"):
            continue
        if line.startswith("+"):
            cur["plus"].append(line[1:])
        elif line.startswith("-"):
            cur["minus"].append(line[1:])
    res = []
    for c in out:
        fp = c["path"] if os.path.isabs(c["path"]) else os.path.join(cwd or os.getcwd(), c["path"])
        if c["kind"] == "Add":
            res.append(("Write", {"file_path": fp, "content": "\n".join(c["plus"])}))
        elif c["kind"] == "Update":
            res.append(("Edit", {"file_path": fp, "old_string": "\n".join(c["minus"]),
                                 "new_string": "\n".join(c["plus"])}))
    return res


def agy_last_reply(transcript):
    try:
        with open(transcript, encoding="utf-8") as f:
            lines = f.readlines()[-200:]
    except (OSError, TypeError):
        return None
    for line in reversed(lines):
        try:
            d = json.loads(line)
        except ValueError:
            continue
        if d.get("type") == "PLANNER_RESPONSE" and isinstance(d.get("content"), str) and d["content"].strip():
            return d["content"]
    return None


def normalize(agent, event, data):
    """(Claude のイベント名, [Claude の形の入力, ...]) を返す。動かさないイベントは (None, [])。"""
    cwd = data.get("cwd") or os.getcwd()
    if agent == "codex":
        base = dict(data)
        base["transcript_path"] = ""
        if event == "SessionStart":
            base["source"] = data.get("source") or "startup"
        if data.get("tool_name") in ("PowerShell", "powershell", "shell_command", "exec_command"):
            ti = data.get("tool_input") or {}
            base.update(tool_name="Bash", tool_input={"command": ti.get("command") or ti.get("cmd") or ""})
        if event in ("PreToolUse", "PostToolUse") and data.get("tool_name") == "apply_patch":
            ti = data.get("tool_input") or {}
            items = []
            for name, tin in parse_patch(ti.get("command") or ti.get("patch") or "", cwd):
                p = dict(base)
                p["tool_name"], p["tool_input"] = name, tin
                items.append(p)
            return event, items
        return event, [base]
    # agy
    base = {
        "session_id": data.get("conversationId") or "agy",
        "transcript_path": "",
        "cwd": cwd,
        "agent": "agy",
    }
    if event == "SessionStart":
        return "SessionStart", [dict(base, hook_event_name="SessionStart", source="startup")]
    if event == "PreInvocation":
        if data.get("invocationNum", 0) != 0:
            return None, []
        return "UserPromptSubmit", [dict(base, hook_event_name="UserPromptSubmit",
                                         prompt=data.get("lastUserInput") or "")]
    if event in ("PreToolUse", "PostToolUse"):
        tc = data.get("toolCall") or {}
        name, args = tc.get("name") or "", tc.get("args") or {}
        if name == "call_mcp_tool":
            # agy は MCP のツールを1つのツール call_mcp_tool（ServerName・ToolName・Arguments）で呼ぶ（1.5.29 で実測）
            cname = "mcp__%s__%s" % (args.get("ServerName", ""), args.get("ToolName", ""))
            conv = lambda a: a.get("Arguments") or {}
        else:
            cname, conv = AGY_TOOLS.get(name, (name, lambda a: a))
        p = dict(base, hook_event_name=event, tool_name=cname, tool_input=conv(args),
                 tool_use_id=tc.get("id"))
        if event == "PostToolUse":
            p["tool_response"] = {"error": data.get("error")} if data.get("error") else {}
        return event, [p]
    if event == "Stop":
        return "Stop", [dict(base, hook_event_name="Stop",
                             stop_hook_active=bool(data.get("continuationActive")),
                             last_assistant_message=agy_last_reply(data.get("transcriptPath")))]
    return None, []


# ---- Claude Code の形の transcript の控え ------------------------------------------

TX_DIR = Path.home() / ".cache" / "agent-hook" / "transcripts"
TX_MAX_LINES = 400


def tx_path(agent, session):
    safe = re.sub(r"[^A-Za-z0-9_.-]", "_", str(session or "x"))[:80]
    return TX_DIR / ("%s-%s.jsonl" % (agent, safe))


def tx_append(path, rec):
    """控えに1行足す。長くなったら古い行から捨てる（言語の検査は直近のターン、未コミットの知らせは書いたファイルしか読まない）。"""
    try:
        TX_DIR.mkdir(parents=True, exist_ok=True)
        os.chmod(TX_DIR, 0o700)
        lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
        lines.append(json.dumps(rec, ensure_ascii=False))
        path.write_text("\n".join(lines[-TX_MAX_LINES:]) + "\n", encoding="utf-8")
        os.chmod(path, 0o600)
    except Exception:
        pass


def tx_record(agent, cevent, payloads):
    """入力から控えに書き足し、各入力の transcript_path を控えにする。"""
    for p in payloads:
        path = tx_path(agent, p.get("session_id"))
        if cevent == "UserPromptSubmit" and p.get("prompt"):
            tx_append(path, {"type": "user", "message": {"role": "user", "content": p["prompt"]}})
        elif cevent == "PostToolUse" and p.get("tool_name") in ("Write", "Edit"):
            fp = (p.get("tool_input") or {}).get("file_path")
            if fp:
                tx_append(path, {"type": "assistant", "message": {"role": "assistant", "content": [
                    {"type": "tool_use", "name": p["tool_name"], "input": {"file_path": fp}}]}})
        elif cevent == "Stop" and isinstance(p.get("last_assistant_message"), str) and p["last_assistant_message"].strip():
            tx_append(path, {"type": "assistant", "message": {"role": "assistant", "content": [
                {"type": "text", "text": p["last_assistant_message"]}]}})
        p["transcript_path"] = str(path) if path.exists() else ""


# ---- スクリプトの実行と出力のまとめ -------------------------------------------------

def run(script, payload, cwd):
    bash = "/bin/bash"
    if os.name == "nt":
        git = shutil.which("git")
        bundled = Path(git).parent.parent / "bin/bash.exe" if git else None
        bash = str(bundled) if bundled and bundled.exists() else "bash.exe"
    cmd = [sys.executable, str(script)] if script.suffix == ".py" else [bash, script.as_posix()]
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    # pj の印のフックなどは CLAUDE_PROJECT_DIR をセッションの始まりのフォルダとして読む。Claude Code の
    # 中から起動したエージェントが親の値を受け継いで別のフォルダを見ないよう、このエージェントの cwd に揃える
    env["CLAUDE_PROJECT_DIR"] = cwd
    env["AGENT_HOOK_AGENT"] = payload.get("agent", "")
    try:
        r = subprocess.run(cmd, input=json.dumps(payload, ensure_ascii=False).encode(), env=env,
                           capture_output=True, timeout=SCRIPT_TIMEOUT)
    except Exception:
        return None
    out = r.stdout.decode("utf-8", "replace").strip()
    err = r.stderr.decode("utf-8", "replace").strip()
    res = {"name": script.name, "code": r.returncode, "stdout": out, "stderr": err, "json": None}
    if out.startswith("{"):
        try:
            res["json"] = json.loads(out)
        except ValueError:
            pass
    return res


def collect(event, results):
    """スクリプトの出力を、エージェントに依らない形 {deny, ask, block, context, message} にまとめる。"""
    agg = {"deny": [], "ask": [], "block": [], "context": [], "message": []}
    for r in results:
        if not r:
            continue
        tag = "[%s] " % r["name"]
        if r["code"] == 2:
            reason = r["stderr"] or r["name"] + " が止めた"
            (agg["deny"] if event == "PreToolUse" else agg["block"]).append(tag + reason)
            continue
        j = r["json"]
        if j is None:
            if r["stdout"] and event in ("SessionStart", "UserPromptSubmit"):
                agg["context"].append(r["stdout"])
            continue
        hso = j.get("hookSpecificOutput") or {}
        pd = hso.get("permissionDecision")
        if pd == "deny":
            agg["deny"].append(tag + (hso.get("permissionDecisionReason") or ""))
        elif pd == "ask":
            agg["ask"].append(tag + (hso.get("permissionDecisionReason") or ""))
        if j.get("decision") == "block":
            (agg["deny"] if event == "PreToolUse" else agg["block"]).append(tag + (j.get("reason") or ""))
        if hso.get("additionalContext"):
            agg["context"].append(hso["additionalContext"])
        if j.get("systemMessage"):
            agg["message"].append(tag + j["systemMessage"])
    return agg


def emit_codex(event, agg):
    if event == "PreToolUse":
        if agg["deny"] or agg["ask"]:
            reason = "\n".join(agg["deny"] + [a + "（Codex は確認の画面を出せないため止めた。実行するならユーザーが自分で行う）"
                                             for a in agg["ask"]])
            return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                           "permissionDecisionReason": reason}}
        return None
    out = {}
    if agg["block"]:
        out["decision"], out["reason"] = "block", "\n".join(agg["block"])
    if agg["context"] and event in ("SessionStart", "UserPromptSubmit", "PostToolUse"):
        out["hookSpecificOutput"] = {"hookEventName": event, "additionalContext": "\n\n".join(agg["context"])}
    if agg["message"]:
        out["systemMessage"] = "\n".join(agg["message"])
    return out or None


def pending_file(data):
    d = data.get("artifactDirectoryPath")
    if not d:
        return None
    return Path(d) / "scratch" / ".agent-hook-pending.json"


def take_pending(data):
    f = pending_file(data)
    if not f or not f.exists():
        return []
    try:
        msgs = json.loads(f.read_text(encoding="utf-8"))
        f.unlink()
        return msgs if isinstance(msgs, list) else []
    except Exception:
        return []


def put_pending(data, msgs):
    f = pending_file(data)
    if not f or not msgs:
        return
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        old = json.loads(f.read_text(encoding="utf-8")) if f.exists() else []
        f.write_text(json.dumps(old + msgs, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


def sysmsg(text):
    return {"systemMessage": {"systemMessage": text}}


def emit_agy(event, cevent, agg, data):
    if event == "PreToolUse":
        if agg["deny"]:
            return {"decision": "deny", "reason": "\n".join(agg["deny"])}
        if agg["ask"]:
            # 1.5.30 の既定の Auto モードは ask を尋ねずに通すので、Codex と同じく止める（AGENT-GAPS.md の A13）
            return {"decision": "deny", "reason": "\n".join(
                a + "（agy は確認を尋ねずに通すことがあるため止めた。実行するならユーザーが自分で行う）" for a in agg["ask"])}
        return None  # 何も返さない。{} は agy では拒否として扱われる（1.5.29 で実測）
    if event == "PostToolUse":
        put_pending(data, agg["block"] + agg["context"] + agg["message"])
        return {}
    if event == "Stop":
        # 止めずに知らせるだけの手段が Stop に無いので、知らせ（systemMessage）は次のモデルの呼び出しの前に渡す
        put_pending(data, agg["message"])
        if agg["block"]:
            return {"decision": "continue", "reason": "\n".join(agg["block"])}
        return {"decision": ""}
    if event in ("SessionStart", "PreInvocation"):
        steps = [sysmsg(t) for t in take_pending(data) if event == "PreInvocation"]
        out = {}
        if cevent == "UserPromptSubmit" and agg["block"]:
            steps.append({"errorMessage": {"userMessage": "\n".join(agg["block"])}})
            out["terminationBehavior"] = "terminate"
        steps += [sysmsg(t) for t in agg["context"] + agg["message"]]
        if steps:
            out["injectSteps"] = steps
        return out
    return {}


DEBUG_DIR = Path.home() / ".cache" / "agent-hook" / "debug"


def debug(name, obj):
    # 環境変数か、このフォルダがあるときだけ書く。Orca などから起動したエージェントには環境変数を渡せないため
    d = os.environ.get("AGENT_HOOK_DEBUG") or (str(DEBUG_DIR) if DEBUG_DIR.is_dir() else "")
    if not d:
        return
    try:
        Path(d).mkdir(parents=True, exist_ok=True)
        (Path(d) / ("%d-%d-%s.json" % (time.time() * 1000, os.getpid(), name))).write_text(
            json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception:
        pass


def probe(data):
    """確かめるとき用：フックの環境で git とホームへの書き込みが使えるか。debug が有効なときだけ呼ばれる。"""
    if not (os.environ.get("AGENT_HOOK_DEBUG") or DEBUG_DIR.is_dir()):
        return None
    out = {"PATH": os.environ.get("PATH", "")}
    try:
        r = subprocess.run(["git", "-C", data.get("cwd") or ".", "rev-parse", "--absolute-git-dir"],
                           capture_output=True, text=True, timeout=5)
        out["git"] = [r.returncode, r.stdout.strip(), r.stderr.strip()[:300]]
    except Exception as e:
        out["git"] = repr(e)
    try:
        t = Path.home() / ".cache" / "pj" / ".agent-hook-write-test"
        t.write_text("x")
        t.unlink()
        out["home_write"] = True
    except Exception as e:
        out["home_write"] = repr(e)
    return out


def main():
    if len(sys.argv) < 3 or sys.argv[1] not in ("codex", "agy"):
        return
    agent, event = sys.argv[1], sys.argv[2]
    raw = sys.stdin.buffer.read()
    try:
        data = json.loads(raw or b"{}")
    except ValueError:
        data = {}
    debug("in-" + agent + "-" + event, data)
    cevent, payloads = normalize(agent, event, data)
    if cevent:
        tx_record(agent, cevent, payloads)
    results = []
    for p in payloads:
        p.setdefault("hook_event_name", cevent)
        p.setdefault("agent", agent)
        value = p.get("tool_name") if cevent in ("PreToolUse", "PostToolUse") else p.get("source")
        for s in scripts_for(agent, cevent, value) if cevent else []:
            r = run(s, p, p.get("cwd") or os.getcwd())
            results.append(r)
            if cevent == "PreToolUse" and r and (r["code"] == 2 or '"deny"' in r["stdout"]):
                break
    agg = collect(cevent, results)
    out = emit_codex(event, agg) if agent == "codex" else emit_agy(event, cevent, agg, data)
    debug("out-" + agent + "-" + event, {"payloads": payloads, "results": results, "out": out, "probe": probe(data)})
    if out is not None:
        sys.stdout.buffer.write((json.dumps(out, ensure_ascii=False) + "\n").encode())


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
