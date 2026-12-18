"""起動中のブラウザへの操作を、実際のDockやブラウザに触れず検査する。"""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


COMMAND = Path(__file__).resolve().parents[1] / 'tools/claude-chrome/claude-chrome.sh'


@unittest.skipUnless(os.name == 'posix', 'bashを使う')
class RunningChrome(unittest.TestCase):
    def test_reapply_on_reuse(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            icons = home / '.config/claude-chrome/icons'
            icons.mkdir(parents=True)
            (icons / 'GoogleChromeTest112233.png').write_bytes(b'image')
            (icons.parent / 'profiles.conf').write_text('test profile 9631 Test #112233')
            for name, script in {
                'curl': """echo '[{"type":"page"}]'""",
                'node': """echo "${1##*/} $2 ${3##*/} $4" >> "$HOME/calls"
if [ "${1##*/}" = new-tab.mjs ]; then echo target; fi""",
                'open': 'echo open >> "$HOME/calls"',
            }.items():
                path = home / name
                path.write_text('#!/bin/sh' + chr(10) + script)
                path.chmod(0o700)
            env = {'HOME': tmp, 'PATH': tmp + os.pathsep + os.environ['PATH']}
            for action in ('start', 'tab', 'open'):
                with self.subTest(action=action):
                    log = home / 'calls'
                    log.write_text('')
                    result = subprocess.run(['bash', str(COMMAND), action, 'about:blank'],
                                            text=True, capture_output=True, env=env, check=True)
                    calls = log.read_text().splitlines()
                    self.assertEqual(calls[0], 'set-dock-tile.mjs 9631 GoogleChromeTest112233.png --maintain')
                    if action == 'tab':
                        self.assertEqual(result.stdout.strip(), 'target')
                    if action == 'open':
                        self.assertEqual(calls[-1], 'open')


if __name__ == '__main__':
    unittest.main()
