#!/usr/bin/env python3
# hook-events: PreToolUse[Bash] PostToolUse[Bash|Read|Grep] PostToolUseFailure[Bash|Read|Grep] Stop
# hook-agents: claude codex agy
"""鍵がセッションの記録に残るのを、実行前・実行後・応答の終わりの3段で防ぐ。

1. 実行前（PreToolUse）：環境や鍵を表示するコマンドを止める。
2. 実行後（PostToolUse）：出力に鍵があれば伏せ字に替えてから AI に渡す。記録にも伏せ字だけが残る（Claude Code だけ）。
   書き方を問わず効くよう、コマンドではなく値で見る。この端末の鍵のファイルにある値と、形で分かる鍵が対象。
3. 応答の終わり（Stop）：記録のファイルに残った鍵を、同じ長さの * で上書きする。失敗したコマンドの出力は 2 で
   替えられないため。

--status <ラベル> は launchd の決まった項目だけ、--show <ファイル> は設定ファイルを鍵を伏せて返す。
"""
import glob
import json
import os
import re
import subprocess
import sys
import tempfile


# SSH・シェルの引用内、ヒアドキュメント、パイプの左辺も検査する。
# 診断出力は head・grep や後段の伏せ字に頼らない。
START = r"""(?:^|[\s;&|('"\x60])(?:/[\w./-]+/)?"""
END = r"""(?=$|[\s;&|)<>'"\x60])"""
STOP = r"""(?=[ \t]*(?:$|[;&|)<>'"\x60]))"""
LAUNCH = re.compile(
    START + r"""launchctl['"]?[\s,'"]+(?:(?:print|getenv|export|dumpstate|procinfo)"""
    + END + r"""|list""" + END + r"""(?!""" + STOP + r"""))""", re.M)
ENV = re.compile(
    START + r"""(?:printenv""" + END
    + r"""|(?:env|set|export|declare|typeset)(?:[ \t]+-[p0v]+)?""" + STOP
    + r"""|ps[ \t]+-?[auxwE]*[eE][auxweE]*""" + END
    + r"""|ps[ \t]+-[auxw]+[ \t]+-E\b"""
    + r"""|security[ \t]+find-(?:generic|internet)-password\b[^\n;|]*\s-[wg]\b)""", re.M)
SECRET = r"""(?:key|[a-z0-9_]*(?:token|secret|password|passwd|api_?key|private_key|access_key)[a-z0-9_]*)"""
VALUE = re.compile(
    START + r"""(?:echo|printf|print|printenv|declare|typeset)\s+[^;|\n]*\$\{?"""
    + SECRET + r"""\b|""" + START + r"""(?:cat|head|tail|less|more|sed|awk|bat)(?=\s)[^;|\n]*"""
    + r"""(?:[/\s'"](?:oauth-token|\.env(?:\.(?:local|production))?|\.credentials\.json|id_rsa|id_ed25519))""" + END
    + r"""|\bprint\s*\(\s*(?:dict\()?os\.(?:environ(?:\)|\s*\[\s*['"]""" + SECRET
    + r"""['"])|(?:getenv|environ\.get)\(\s*['"]""" + SECRET + r"""['"])"""
    + r"""|\bconsole\.log\(\s*process\.env(?:\)|\.""" + SECRET + r"""\b)""",
    re.I | re.M)
# 鍵の置き場のファイルを、そのまま出すコマンド。まとめて指す * も、名前から鍵と分からないファイルも止める。コードと説明書は通す
STORE = re.compile(
    START + r"""(?:cat|head|tail|less|more|bat|nl|tac|strings|xxd|od|base64|sed|awk|cut|sort|jq|column)(?=\s)[^;|\n&]*?"""
    + r"""[\s'"=](?P<path>[^\s'";|&<>()]*(?:/\.config/|/\.ssh/|/\.aws/|/\.gnupg/)[^\s'";|&<>()]*)""", re.M)
SAFE = re.compile(r"""\.(?:mjs|cjs|js|ts|py|sh|zsh|md|txt|csv|plist|css|html|pub|log|example)$|/(?:config|known_hosts|package\.json)$""")
HELP = ("認証情報が記録に残るおそれがあるため実行を止めました。"
        "稼働確認は python3 ~/.claude/hooks/secret-output-guard.py --status ラベル "
        "または引数なしの launchctl list で行い、鍵は有無だけを判定してください。"
        "設定ファイルの中身は python3 ~/.claude/hooks/secret-output-guard.py --show ファイル で、鍵を伏せて読めます。")


def unsafe(command):
    command = command.replace(chr(92) + "\n", "").replace(chr(92) + '"', '"')
    return (any(pattern.search(command) for pattern in (LAUNCH, ENV, VALUE))
            or any(not SAFE.search(m["path"]) for m in STORE.finditer(command)))


# ---- 値で見つける ----
MARK = "［伏せた鍵］"
NAME = re.compile(r"""(?:token|secret|password|passwd|api_?key|private_?key|access_?key|ping_?key|webhook|credential|^key$)""", re.I)
# 名前が鍵に見えても値が鍵でないもの（公開の URL・日時・種類）
NOT_NAME = re.compile(r"""(?:_uri|_url|_type|_expiry|expir\w*|_id|_at|_path|_file|scopes?)$""", re.I)
SHAPE = (
    r"""sk-ant-[\w-]{20,}|\bsk-[A-Za-z0-9_-]{32,}|gh[pousr]_[A-Za-z0-9]{30,}|github_pat_\w{40,}|AIza[\w-]{35}|ya29\.[\w.-]{30,}"""
    r"""|GOCSPX-[\w-]{20,}|xox[abprs]-[\w-]{20,}|AKIA[0-9A-Z]{16}|\b1//0[\w-]{40,}|\bhc[wr]_[A-Za-z0-9]{20,}"""
    r"""|\b[A-Za-z0-9]{40,60}JQQJ99[A-Za-z0-9]{20,}|(?<=[?&]token=)[\w%.-]{20,}|(?<=[?&]key=)[\w%.-]{20,}""")
SHAPES = re.compile(SHAPE + r"""|-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)""")
# 記録（JSONL）の中の改行は \n の2文字なので、語の境目を \b で見ると、改行の直後の鍵を見逃すか、n まで消して行を壊す
RAW = re.compile(SHAPE.replace(r"\b", r"(?:(?<=\\[nrt])|(?<![\w\\]))").encode())
STORES = ("~/.config/*", "~/.config/.*", "~/.config/*/*", "~/.config/*/.*", "~/.claude/.credentials.json", "~/.codex/auth.json",
          "~/.netrc", "~/.npmrc", "~/.aws/credentials")
# ブラウザの置き場は大きく、鍵の形も違う。box は AI に読ませない決まりの端末があるので、ここでも開かない
SKIP = ("/claude-chrome/", "/box/")


def solid(v):
    """伏せる値か。短い値と、ただの語・パス・URL は、普通の出力まで伏せてしまうので除く。"""
    return (isinstance(v, str) and 16 <= len(v) <= 8192 and not re.search(r"\s", v)
            and not re.match(r"(?:https?:|/|~|[a-z]+$)", v) and len(set(v)) >= 8)


def named(node, name=""):
    if isinstance(node, dict):
        for k, v in node.items():
            yield from named(v, k)
    elif isinstance(node, list):
        for v in node:
            yield from named(v, name)
    elif NAME.search(name) and not NOT_NAME.search(name) and solid(node):
        yield node


def values_in(path, text):
    found = {m.group() for m in SHAPES.finditer(text) if not m.group().startswith("-----")}
    if path.endswith(".json"):
        try:
            return found | set(named(json.loads(text)))
        except ValueError:
            pass
    for m in re.finditer(r"""^\s*(?:export\s+)?["']?([\w.-]+)["']?\s*[:=]\s*["']?([^"'\s#]+)""", text, re.M):
        if NAME.search(m[1]) and not NOT_NAME.search(m[1]) and solid(m[2]):
            found.add(m[2])
    # 値だけが1行入ったファイル（〜-key、oauth-token など）
    if (NAME.search(os.path.basename(path)) or re.search(r"[-_.]key$", path)) and solid(text.strip()):
        found.add(text.strip())
    return found


def secrets():
    found = set()
    for path in {p for pattern in STORES for p in glob.glob(os.path.expanduser(pattern))}:
        if any(s in path for s in SKIP) or SAFE.search(path):
            continue
        try:
            if os.path.isfile(path) and os.path.getsize(path) <= 262144:
                with open(path, encoding="utf-8") as fh:
                    found |= values_in(path, fh.read())
        except (OSError, UnicodeDecodeError):
            continue
    found |= {v for k, v in os.environ.items() if NAME.search(k) and not NOT_NAME.search(k) and solid(v)}
    # 長いものから替える。短い値が長い値の一部でも、残りが漏れない
    return sorted(found, key=len, reverse=True)


def mask(node, known):
    if isinstance(node, str):
        for v in known:
            node = node.replace(v, MARK)
        return SHAPES.sub(MARK, node)
    if isinstance(node, dict):
        return {k: mask(v, known) for k, v in node.items()}
    return [mask(v, known) for v in node] if isinstance(node, list) else node


def scrub(path, known, start=0):
    """ファイルの start より後にある鍵を、同じ長さの * で上書きする。長さが変わらないので、書き足している最中の記録も壊さない。"""
    with open(path, "r+b") as fh:
        fh.seek(start)
        data = fh.read()
        spans = {m.span() for v in known for m in re.finditer(re.escape(v.encode()), data)} | {m.span() for m in RAW.finditer(data)}
        for a, b in spans:
            fh.seek(start + a)
            fh.write(b"*" * (b - a))
    return len(spans)


def after(data):
    """実行後。Claude Code は updatedToolOutput で出力を差し替える。"""
    known, event = secrets(), data["hook_event_name"]
    if event == "PostToolUse":
        before = data.get("tool_response")
        safe = mask(before, known)
        # 長い出力は、全文が別のファイルに残る
        full = before.get("persistedOutputPath") if isinstance(before, dict) else None
        if full and os.path.isfile(full):
            scrub(full, known)
        if safe != before:
            print(json.dumps({"hookSpecificOutput": {"hookEventName": event, "updatedToolOutput": safe,
                "additionalContext": "出力に鍵が含まれていたので伏せました。鍵の値を出さない方法に改めてください。"}}, ensure_ascii=False))
    elif mask(data.get("error"), known) != data.get("error"):
        print(json.dumps({"hookSpecificOutput": {"hookEventName": event,
            "additionalContext": "失敗した出力に鍵が含まれています。値を書き写さないでください。応答の終わりに記録から消します。"
            "どの鍵が出たかを利用者に伝えてください。"}}, ensure_ascii=False))
    return 0


def sweep(data):
    """応答の終わり。前回より後に書かれた記録だけを見る。"""
    path = data.get("transcript_path") or ""
    if not os.path.isfile(path):
        return 0
    memo = os.path.join(tempfile.gettempdir(), "secret-sweep-" + re.sub(r"\W", "", os.path.basename(path)))
    try:
        with open(memo, encoding="ascii") as fh:
            start = int(fh.read())
    except (OSError, ValueError):
        start = 0
    size = os.path.getsize(path)
    scrub(path, secrets(), max(0, start - 65536) if start <= size else 0)
    with open(memo, "w", encoding="ascii") as fh:
        fh.write(str(size))
    return 0


def show(path):
    path = os.path.expanduser(path)
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    sys.stdout.write(mask(text, sorted(set(secrets()) | values_in(path, text), key=len, reverse=True)))
    return 0


def fields(raw):
    # サービス直下の項目だけ。入れ子の環境変数・引数・未知の値は出さない。
    result = {}
    for line in raw.splitlines():
        m = re.fullmatch(r"\t(state|pid|runs|last exit code|run interval) = (.+)", line)
        if not m:
            continue
        name, value = m.groups()
        if name == "state":
            if value in ("running", "not running", "waiting", "spawn scheduled", "exited"):
                result[name] = value
        elif re.fullmatch(r"-?[0-9]{1,10}(?: seconds)?", value):
            result[name] = value
    return result


def status(label):
    if not re.fullmatch(r"(?:system/)?[A-Za-z0-9][A-Za-z0-9_.-]{0,254}", label):
        return 2
    target = label if label.startswith("system/") else f"gui/{os.getuid()}/{label}"
    try:
        p = subprocess.run(["/bin/launchctl", "print", target], stdout=subprocess.PIPE,
                           stderr=subprocess.DEVNULL, timeout=8, check=False)
        result = fields(p.stdout.decode("utf-8", "replace")) if not p.returncode else {}
    except (OSError, subprocess.TimeoutExpired):
        result = {}
    if not result:
        print("状態を取得できませんでした。", file=sys.stderr)
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "--status":
        return status(sys.argv[2])
    if len(sys.argv) == 3 and sys.argv[1] == "--show":
        return show(sys.argv[2])
    try:
        data = json.load(sys.stdin)
        event = data.get("hook_event_name", "PreToolUse")
        if event != "PreToolUse":
            try:
                return sweep(data) if event == "Stop" else after(data)
            except Exception as e:  # 検査の不具合で作業を止めない。値は出さず、種類だけを知らせる
                print(json.dumps({"systemMessage": "鍵の伏せ字の検査に失敗：" + type(e).__name__}, ensure_ascii=False))
                return 0
        if data.get("tool_name") != "Bash" or not unsafe(data["tool_input"]["command"]):
            return 0
    except (ValueError, TypeError, KeyError, AttributeError):
        pass
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                      "permissionDecision": "deny", "permissionDecisionReason": HELP}},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
