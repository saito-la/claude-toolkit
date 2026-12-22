import json
import runpy
import subprocess
import sys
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
        ]:
            with self.subTest(cmd=cmd):
                self.assertTrue(guard["unsafe"](cmd))

    def test_allow(self):
        for cmd in [
            "ssh host 'launchctl list | grep example'", "launchctl list", "launchctl print-disabled gui/501",
            "launchctl kickstart gui/501/a", "env -u API_KEY app", "set -eu", "ps -ef",
            'test -n "$API_KEY" && echo present', 'echo "${#TOKEN}"', "cat .env.example",
            "python3 ~/.claude/hooks/secret-output-guard.py --status org.example",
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
