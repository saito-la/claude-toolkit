#!/usr/bin/env python3
# hook-events: PreToolUse[Bash] PostToolUse[Bash] PostToolUseFailure[Bash] Stop  （settings.json に要る登録。drift-check が照合する。書式は hooks/README.md「登録」）
# hook-agents: claude codex agy  （動かすエージェント。agent-hook.py が読む。書式は hooks/README.md「複数のエージェントでのフック」）
"""AI 操作用の常駐 Chrome（CDP）に、このセッションが開いたまま残したタブを Stop で検出する。

instructions/tools.md「ブラウザのタブの後始末」を機械で支える歯止め。自動では閉じない
（人に見せるために開いたタブを巻き込まないため）。閉じるかどうかは Claude が判断する。

- 対象のブラウザは、起動中のプロセスの引数から引く。`--remote-debugging-port=<N>` と、
  `--user-data-dir` に CLAUDE_CHROME_DIR_MATCH（既定 `claude-chrome`）を含む Chrome。ポートと
  プロファイルの一覧はこのスクリプトに持たない
- Bash の PreToolUse でタブの targetId を記録し、PostToolUse／PostToolUseFailure で、その呼び出しの
  あいだに現れたタブを「このセッションが開いたタブ」とする。コマンドの文面では絞らない
  （スキルの CLI や、Claude が書いて `node x.mjs` で走らせるスクリプトは文面に印を持たないため）
- 並行するほかのセッションの Bash の実行と時間が重なった呼び出しでは、どちらが開いたか分からない。
  そのときは、自分のコマンドが AI 用 Chrome を触る印（TRACE・対象のポート番号）を持つ場合だけ自分のものとする。
  実行の時間帯はセッションをまたいで WINDOWS_DIR に記録する
- Stop：このセッションが開いたタブのうち、まだ残っているものだけを数える。会話の記録は読まない
- 人に見せる open は対象外。作業タブは1枚ごとに初回だけ知らせ、Codex は返答を止めない。
- SessionStart など上記以外のイベントでは何もしない（旧版の登録が残っていても害が無い）
"""
import glob
import json
import os
import re
import shlex
import subprocess
import sys
import time
import urllib.request

DIR_MATCH = os.environ.get("CLAUDE_CHROME_DIR_MATCH", "claude-chrome")
STATE_DIR = os.path.expanduser(os.environ.get("BROWSER_TAB_CHECK_DIR", "~/.cache/browser-tab-check"))
TRACE = re.compile(r"claude-chrome|connectOverCDP|remote-debugging-port|/json/new|Target\.createTarget|playwright|puppeteer")
STALE = 3600  # これより古い記録は、落ちたセッションの残骸として捨てる


def chrome_ports():
    try:
        out = subprocess.run(["ps", "-axo", "command="], capture_output=True, text=True, timeout=10).stdout
    except Exception:
        return []
    ports = set()
    for line in out.splitlines():
        m = re.search(r"--remote-debugging-port=(\d+)", line)
        d = re.search(r"--user-data-dir=(\S+)", line)
        if m and d and DIR_MATCH in d.group(1):
            ports.add(int(m.group(1)))
    return sorted(ports)


def pages(port):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list", timeout=2) as r:
            return [t for t in json.load(r) if t.get("type") == "page"]
    except Exception:
        return None


def snapshot(ports):
    snap = {}
    for p in ports:
        ts = pages(p)
        if ts is not None:
            snap[str(p)] = [t["id"] for t in ts]
    return snap


def safe(s):
    return re.sub(r"[^A-Za-z0-9_-]", "_", str(s))


def path(kind, sid, extra=""):
    return os.path.join(STATE_DIR, f"{kind}-{safe(sid)}{('-' + safe(extra)) if extra else ''}.json")


def load(p):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def save(p, obj):
    try:
        os.makedirs(STATE_DIR, exist_ok=True)
        tmp = f"{p}.{os.getpid()}"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(obj, f)
        os.replace(tmp, p)
    except OSError:
        pass


def remove(p):
    try:
        os.remove(p)
    except OSError:
        pass


def touches_browser(tool_input, ports):
    text = tool_input if isinstance(tool_input, str) else json.dumps(tool_input, ensure_ascii=False)
    return bool(TRACE.search(text)) or any(re.search(rf":{p}(?!\d)", text) for p in ports)


def for_display(tool_input):
    """人に見せる claude-chrome [--profile] open URL の単独実行だけを識別する。"""
    cmd = tool_input.get("command") if isinstance(tool_input, dict) else tool_input
    try:
        args = shlex.split(cmd or "")
    except ValueError:
        return False
    return (len(args) in (3, 4) and os.path.basename(args[0]) == "claude-chrome"
            and (len(args) == 3 or args[1].startswith("--")) and args[-2] == "open")


def overlapped(sid, start, end):
    """ほかのセッションの Bash の実行が [start, end] と重なったか。"""
    now = time.time()
    for p in glob.glob(os.path.join(STATE_DIR, "pre-*.json")) + glob.glob(os.path.join(STATE_DIR, "done-*.json")):
        w = load(p)
        if not w:
            continue
        s, e = w.get("start", 0), w.get("end") or now
        if now - s > STALE:
            remove(p)
            continue
        if w.get("sid") != sid and s <= end and e >= start:
            return True
    return False


def attribute(sid, pre_path):
    """pre の記録から今までに現れたタブを、このセッションのものとして足す。"""
    w = load(pre_path)
    remove(pre_path)
    if not w:
        return
    end = time.time()
    save(path("done", sid, w.get("id", "x")), {"sid": sid, "start": w["start"], "end": end})
    if overlapped(sid, w["start"], end) and not w.get("trace"):
        return
    mine = load(path("mine", sid)) or {}
    added = [(str(port), t) for port in chrome_ports() for t in pages(port) or []
             if t["id"] not in w["tabs"].get(str(port), [])]
    # 初回起動の空タブが同時に現れても、人に見せる1枚と混同しない。
    if w.get("display") and len({p for p, _ in added}) == 1:
        blank = {"about:blank", "chrome://newtab/", "chrome://new-tab-page/", "edge://newtab/"}
        if sum(t.get("url") not in blank for _, t in added) == 1:
            return
    if not added:
        return
    for p, tab in added:
        mine[p] = sorted(set(mine.get(p, [])) | {tab["id"]})
    save(path("mine", sid), mine)


def prune():
    """終わったセッションの記録（mine・told）を1日で捨てる。"""
    for p in glob.glob(os.path.join(STATE_DIR, "*.json")):
        try:
            if time.time() - os.path.getmtime(p) > 86400:
                os.remove(p)
        except OSError:
            pass


def on_stop(data, sid):
    prune()
    for pre in glob.glob(os.path.join(STATE_DIR, f"pre-{safe(sid)}-*.json")):
        attribute(sid, pre)  # PostToolUse が来なかった呼び出し（中断など）の分
    mine = load(path("mine", sid)) or {}
    if not mine:
        return
    left, alive = [], {}
    for p, ids in mine.items():
        still = [t for t in pages(int(p)) or [] if t["id"] in ids]
        if still:
            alive[p] = [t["id"] for t in still]
            left += [(p, t) for t in still]
    save(path("mine", sid), alive)
    if not left:
        return
    told = set(load(path("told", sid)) or [])
    left = [(p, t) for p, t in left if t["id"] not in told]
    if not left or data.get("stop_hook_active"):
        return
    save(path("told", sid), sorted(told.union(t["id"] for _, t in left)))
    if data.get("agent") == "codex":
        print(json.dumps({"systemMessage": f"AI用Chromeに未確認の作業タブが{len(left)}枚残っています。"}, ensure_ascii=False))
        return
    lines = [f"  ポート {p}：{(t.get('title') or '')[:40]}　{(t.get('url') or '')[:80]}　(id {t['id']})" for p, t in left]
    reason = (
        "このセッションのツール呼び出しで AI 操作用の Chrome に開いたタブが残っています：\n" + "\n".join(lines)
        + "\ntools.md「ブラウザのタブの後始末」に従い、作業が終わったタブは閉じる"
        "（CDP の /json/close/<id>、または Target.closeTarget）。人に見せるために開いたタブは残してよい。"
        "閉じた結果そのブラウザにタブが1つも残らなければ、アプリも終了する。"
        "後始末の後の最後の発言は、tools.md「Stop フックに止められたとき」のとおり、"
        "直前の返答を省かずに載せ直し、タブの扱いは末尾に一言だけ添える。"
    )
    print(json.dumps({"decision": "block", "reason": reason}, ensure_ascii=False))


def main():
    try:
        data = json.load(sys.stdin)
    except Exception:
        return
    sid = data.get("session_id", "x")
    event = data.get("hook_event_name", "")
    tid = data.get("tool_use_id", "x")
    if data.get("tool_name") not in (None, "Bash"):
        return
    if event == "PreToolUse":
        ports = chrome_ports()
        save(path("pre", sid, tid), {
            "sid": sid, "id": tid, "start": time.time(), "tabs": snapshot(ports),
            "trace": touches_browser(data.get("tool_input") or {}, ports),
            "display": for_display(data.get("tool_input")),
        })
    elif event in ("PostToolUse", "PostToolUseFailure"):
        attribute(sid, path("pre", sid, tid))
    elif event == "Stop":
        on_stop(data, sid)


if __name__ == "__main__":
    main()
