import json
import runpy
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / "hooks" / "secret-output-guard.py"
guard = runpy.run_path(str(SCRIPT))


class SecretOutputTest(unittest.TestCase):
    def test_deny(self):
        for cmd in [
            'ssh host \'launchctl print "gui/$(id -u)/org.example" | head -72\'',
            "ssh host bash -s <<'EOF'\n/bin/launchctl print gui/501/a | grep state\nEOF",
            "sudo /bin/launchctl print system/a", "launchctl print gui/501",
            "launchctl getenv KEY", "launchctl list org.example", "launchctl dumpstate",
            "bash -lc 'env | sort'", "printenv", "printenv KEY", "export -p", "set",
            "ps eww", "ps -E", "ps auxE", "ps -ax -E", "cat ~/.config/example/oauth-token",
            'echo "${KEY:-unset}"', 'echo "${API_KEY:+yes}${API_KEY:-no}"',
            'printf %s "$CLAUDE_CODE_OAUTH_TOKEN"', 'cat .env', "cat ~/.claude/.credentials.json",
            'python3 -c \'print(os.environ)\'', 'print(os.getenv("API_KEY"))',
            "console.log(process.env)", "security find-generic-password -w",
            "subprocess.run(['launchctl', 'print', target])",
            'cat ~/.config/example/* 2>/dev/null | grep -v -i "http|key" | head -5', "cat ~/.config/example/speech-key",
            "ls; head -c 40 $HOME/.config/example/hosts.yml", "ssh host 'cat ~/.config/example/hc.env'",
            "jq . ~/.config/example/credentials.json", "cat ~/.ssh/id_example",
        ]:
            with self.subTest(cmd=cmd):
                self.assertTrue(guard["unsafe"](cmd))

    def test_allow(self):
        for cmd in [
            "ssh host 'launchctl list | grep example'", "launchctl list", "launchctl print-disabled gui/501",
            "launchctl kickstart gui/501/a", "env -u API_KEY app", "set -eu", "ps -ef",
            'test -n "$API_KEY" && echo present', 'echo "${#TOKEN}"', "cat .env.example",
            "python3 ~/.claude/hooks/secret-output-guard.py --status org.example",
            "cat ~/.config/example/tool.mjs", "sed -n 1,20p ~/.config/example/README.md", "ls ~/.config/example",
            "cat ~/.ssh/config", "python3 ~/.claude/hooks/secret-output-guard.py --show ~/.config/example/a.env",
            "git status -sb", "python3 -m unittest discover", "ps aux",
        ]:
            with self.subTest(cmd=cmd):
                self.assertFalse(guard["unsafe"](cmd))

    def test_no_echo(self):
        data = dict(tool_name="Bash", tool_input=dict(command="launchctl print dummy_canary"))
        p = subprocess.run([sys.executable, str(SCRIPT)], input=json.dumps(data),
                           capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(p.stdout)["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertNotIn("dummy_canary", p.stdout + p.stderr)

    CANARY = "Zq7" + "aB3dE5fG7hJ9kL1mN3pQ5rS7tU9v"

    def hook(self, home, **data):
        p = subprocess.run([sys.executable, str(SCRIPT)], input=json.dumps(data), capture_output=True, text=True,
                           check=True, env={"HOME": str(home), "PATH": "/usr/bin:/bin", "TMPDIR": str(home)})
        self.assertEqual(p.stderr, "")
        self.assertNotIn(self.CANARY, p.stdout)
        return json.loads(p.stdout)["hookSpecificOutput"] if p.stdout else None

    def home(self):
        home = Path(tempfile.mkdtemp())
        store = home / ".config" / "example"
        store.mkdir(parents=True)
        (store / "speech-key").write_text(self.CANARY + "\n")
        (store / "client.json").write_text(json.dumps({"client_id": "public-client-0123456789", "refresh_token": "R" + self.CANARY[::-1]}))
        (store / "a.env").write_text("REGION=japaneast-long-name-01\nHC_PING_KEY='P" + self.CANARY[2:] + "x'\n")
        return home

    def test_mask_output(self):
        home = self.home()
        out = dict(stdout="前 " + self.CANARY + " 後 public-client-0123456789", stderr="", interrupted=False)
        r = self.hook(home, hook_event_name="PostToolUse", tool_name="Bash", tool_input={}, tool_response=out)
        self.assertEqual(r["updatedToolOutput"], dict(out, stdout="前 ［伏せた鍵］ 後 public-client-0123456789"))
        for v in ("R" + self.CANARY[::-1], "P" + self.CANARY[2:] + "x", "gh" + "p_" + "a1B2" * 9):
            r = self.hook(home, hook_event_name="PostToolUse", tool_name="Read", tool_response={"file": {"content": v}})
            self.assertEqual(r["updatedToolOutput"]["file"]["content"], "［伏せた鍵］")
        self.assertIsNone(self.hook(home, hook_event_name="PostToolUse", tool_name="Bash",
                                    tool_response=dict(stdout="普通の出力 japaneast-long-name-01")))

    def test_saved_output(self):
        home = self.home()
        full = home / "full.txt"
        full.write_text("x\n" + self.CANARY + "\ny\n")
        self.hook(home, hook_event_name="PostToolUse", tool_name="Bash", tool_response=dict(stdout="x", persistedOutputPath=str(full)))
        self.assertEqual(full.read_text(), "x\n" + "*" * len(self.CANARY) + "\ny\n")

    def test_failure_and_sweep(self):
        home = self.home()
        r = self.hook(home, hook_event_name="PostToolUseFailure", tool_name="Bash", error="Exit 1 " + self.CANARY)
        self.assertIn("鍵", r["additionalContext"])
        log = home / "log.jsonl"
        row = json.dumps({"error": "日本語 " + self.CANARY}, ensure_ascii=False) + "\n"
        log.write_text(row)
        for n in (1, 2):
            self.assertIsNone(self.hook(home, hook_event_name="Stop", transcript_path=str(log)))
            text = log.read_text()
            self.assertNotIn(self.CANARY, text)
            self.assertEqual(len(text), len(row) * n)
            self.assertEqual(len([json.loads(x) for x in text.splitlines()]), n)
            with log.open("a") as fh:
                fh.write(row)

    def test_sweep_after_newline(self):
        # 鍵のファイルに無く、形だけで見つける鍵が、改行の直後にある記録
        home = self.home()
        log = home / "log.jsonl"
        for key in ("a1B2" * 13 + "JQQJ99" + "c3D4" * 6, "sk-" + "a1B2" * 10, "hcw_" + "a1B2" * 6):
            for before in ("x\n", "x\t", "x ", "x\\n", ""):
                log.write_text(json.dumps({"out": before + key + "\ny"}) + "\n")
                self.hook(home, hook_event_name="Stop", transcript_path=str(log))
                self.assertEqual(json.loads(log.read_text())["out"], before + "*" * len(key) + "\ny")
                for memo in Path(tempfile.gettempdir()).glob("secret-sweep-logjsonl"):
                    memo.unlink()

    def test_show(self):
        home = self.home()
        p = subprocess.run([sys.executable, str(SCRIPT), "--show", str(home / ".config/example/a.env")], capture_output=True,
                           text=True, check=True, env={"HOME": str(home)})
        self.assertEqual(p.stdout, "REGION=japaneast-long-name-01\nHC_PING_KEY='［伏せた鍵］'\n")

    def test_allowlisted_fields(self):
        raw = ("\tstate = waiting\n\tpid = 124\n\truns = 3\n\tlast exit code = -1\n"
               "\tinherited environment = {\n\t\tTOKEN => dummy_canary\n\t\tpid = 456\n\t}\n"
               "\tstate = dummy_canary\n\truns = 1 dummy_canary\n\trun interval = 60 seconds\n")
        self.assertEqual(guard["fields"](raw), {"state": "waiting", "pid": "124", "runs": "3",
                                               "last exit code": "-1", "run interval": "60 seconds"})

    def test_no_raw_fallback(self):
        for rc in (0, 1):
            p = subprocess.CompletedProcess([], rc, b"dummy_canary", b"dummy_canary")
            with patch("subprocess.run", return_value=p), patch("builtins.print") as out:
                self.assertEqual(guard["status"]("org.example"), 1)
                self.assertNotIn("dummy_canary", str(out.call_args))
        self.assertEqual(guard["status"]("../invalid"), 2)
