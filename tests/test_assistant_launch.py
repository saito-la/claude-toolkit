"""無人の起動引数、排他と日中の更新を一時インスタンスで検証する。"""
import datetime
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ENGINE = Path(__file__).resolve().parents[1] / 'skills/assistant/scripts'


class Launch(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.data = self.root / 'data'
        self.data.mkdir()
        self.today = datetime.date.today().isoformat()
        self.conf = self.root / 'assistant.json'
        self.conf.write_text(json.dumps(dict(headless=dict(model='opus[1m]', effort='high'))))
        self.env = dict(os.environ, HOME=str(self.root), ASSISTANT_INSTANCE=str(self.root),
                        PATH=str(self.root) + os.pathsep + os.environ['PATH'])
        self.tool = ENGINE / 'headless.mjs'

    def invoke(self, *args, code=0):
        p = subprocess.run(['node', self.tool, *args], cwd=self.root, env=self.env, text=True, capture_output=True)
        self.assertEqual(p.returncode, code, p.stdout + p.stderr)
        return p.stdout.strip()

    def test_options(self):
        for task in ('init', 'update'):
            self.assertEqual(self.invoke('check-launch', task), task + ' claude -p --model opus[1m] --effort high')
        self.assertFalse(list(self.data.iterdir()))
        self.conf.write_text('{}')
        self.assertEqual(self.invoke('check-launch', 'init'), 'init claude -p --model opus')
        self.conf.write_text(json.dumps(dict(headless=dict(effort='bad'))))
        self.invoke('check-launch', 'init', code=1)

    @unittest.skipIf(os.name == 'nt', 'POSIX executable stub')
    def test_update(self):
        # 外部サービスに触れずに、起動と完了の境界だけを試す。
        self.tool = shutil.copytree(ENGINE, self.root / 'engine') / 'headless.mjs'
        for name in ('check-names', 'check-today'):
            self.tool.with_name(name + '.mjs').write_text('process.exit(0)')
        stub = self.root / 'claude'
        stub.write_text("""#!/usr/bin/env python3
import json, os, sys
assert os.environ['ASSISTANT_HEADLESS']
assert sys.argv[1:6] == ['-p', '--model', 'opus[1m]', '--effort', 'high']
task = sys.stdin.readline().strip()
assert task == os.environ['EXPECTED_TASK']
assert '--no-session-persistence' in sys.argv and 'dontAsk' in sys.argv
assert any('doc-2w.mjs' in arg for arg in sys.argv) == (task == 'init')
print(json.dumps(dict(is_error=False, subtype='success')))
""")
        stub.chmod(0o700)
        self.invoke('update', code=1)
        state = self.data / 'steps.json'
        state.write_text(json.dumps({self.today: {'2w': self.today + ' 03:00:00'}}))
        self.env['EXPECTED_TASK'] = 'init'
        (self.root / 'today.md').write_text('# ' + self.today)
        self.invoke('init')
        contents = state.read_text()
        self.assertIn('init', json.loads(contents)[self.today])
        init_result = (self.data / 'headless-claude.json').read_bytes()
        self.env['EXPECTED_TASK'] = 'update'
        (self.root / 'today.md').write_text('# previous')
        self.invoke('update', code=1)
        (self.root / 'today.md').write_text('# ' + self.today)
        lock = self.data / 'headless.lock'
        lock.mkdir()
        self.invoke('update', code=3)
        lock.rmdir()
        self.invoke('update')
        self.assertEqual(state.read_text(), contents)
        self.assertFalse(lock.exists())
        self.assertTrue((self.data / 'headless-update.json').is_file())
        self.assertEqual((self.data / 'headless-claude.json').read_bytes(), init_result)
        stub.write_text('#!/bin/sh' + chr(10) + 'exit 1')
        self.invoke('update', code=1)


if __name__ == '__main__':
    unittest.main()
