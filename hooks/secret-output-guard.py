#!/usr/bin/env python3
# hook-events: PreToolUse[Bash]
# hook-agents: claude codex agy
"""環境や鍵を表示する診断を実行前に止める。--status では決まった項目だけ返す。"""
import json
import os
import re
import subprocess
import sys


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
HELP = ("認証情報が記録に残るおそれがあるため実行を止めました。"
        "稼働確認は python3 ~/.claude/hooks/secret-output-guard.py --status ラベル "
        "または引数なしの launchctl list で行い、鍵は有無だけを判定してください。")


def unsafe(command):
    command = command.replace(chr(92) + "\n", "").replace(chr(92) + '"', '"')
    return any(pattern.search(command) for pattern in (LAUNCH, ENV, VALUE))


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
    try:
        data = json.load(sys.stdin)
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
