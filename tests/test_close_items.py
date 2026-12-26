"""台帳と退避先の保護を一時ホームとローカルのリモートで検証する。"""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class CloseItems(unittest.TestCase):
    def test_mixed_ledgers(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp).resolve()
            repo = home / 'Projects' / 'example'
            repo.mkdir(parents=True)
            env = dict(os.environ, HOME=str(home), USERPROFILE=str(home),
                       ASSISTANT_INSTANCE=str(home), GIT_CONFIG_NOSYSTEM='1')
            for key in ('GIT_DIR', 'GIT_WORK_TREE', 'GIT_INDEX_FILE', 'GIT_COMMON_DIR'):
                env.pop(key, None)

            def git(*args):
                return subprocess.check_output(['git', *args], cwd=repo, env=env, text=True)

            git('init', '-q', '-b', 'main')
            git('config', 'user.email', 'test@example.invalid')
            git('config', 'user.name', 'Test')
            git('init', '-q', '--bare', '-b', 'main', str(home / 'remote.git'))
            git('remote', 'add', 'origin', str(home / 'remote.git'))
            rows = []
            body = '## Tasks\n- [ ] sample\n'
            for folder in ('excluded', 'archive', 'staged', 'ok'):
                (repo / folder).mkdir()
                (repo / folder / 'action-items.md').write_text(body, encoding='utf-8')
                rows.append(f'example/{folder}/action-items.md\t2\tsample\tverified')
            git('add', '.')
            (repo / '.gitignore').write_text('excluded/\narchive/action-items-archive.md\n')
            git('add', '.gitignore')
            git('commit', '-qm', 'initial')
            git('push', '-qu', 'origin', 'main')
            (repo / 'staged/action-items.md').write_text(body + 'pending\n')
            git('add', 'staged/action-items.md')
            before = git('diff', '--cached')
            (home / 'today.md').write_text('# Today')
            (home / 'data').mkdir()
            (home / 'data/candidates.json').write_text('{}')
            cfg = {'archiveScript': str(ROOT / 'scripts/archive-action-items.py')}
            (home / 'assistant.json').write_text(json.dumps(cfg))
            subprocess.run(['node', str(ROOT / 'skills/assistant/scripts/close-items.mjs'), '--apply'],
                           cwd=home, env=env, input='\n'.join(rows), text=True, check=True)
            self.assertEqual(before, git('diff', '--cached'))
            self.assertEqual('', git('diff'))
            for folder in ('excluded', 'archive', 'staged'):
                self.assertFalse((repo / folder / 'action-items-archive.md').exists())
                self.assertEqual(body, git('show', f'HEAD:{folder}/action-items.md'))
            self.assertIn('verified', git('show', 'origin/main:ok/action-items-archive.md'))
            self.assertEqual(git('rev-parse', 'HEAD'), git('rev-parse', 'origin/main'))
            # 担当外の印：閉じも退避もせず、行末に足して push する。2回目は何もしない
            (repo / 'other').mkdir()
            (repo / 'other/action-items.md').write_text('## Tasks\n- [!] sample\n', encoding='utf-8')
            git('add', 'other')
            git('commit', '-qm', 'other', '--', 'other')
            git('push', '-q')
            for _ in range(2):
                subprocess.run(['node', str(ROOT / 'skills/assistant/scripts/close-items.mjs'), '--not-mine', '--apply'],
                               cwd=home, env=env, input='example/other/action-items.md\t2\tsample\treason', text=True, check=True)
            row = git('show', 'origin/main:other/action-items.md').splitlines()[1]
            self.assertTrue(row.startswith('- [!] sample 担当外：reason'))
            self.assertEqual(1, row.count('担当外'))
            self.assertFalse((repo / 'other/action-items-archive.md').exists())
            self.assertNotIn('other', (home / 'data/closed.csv').read_text(encoding='utf-8'))
            self.assertEqual(before, git('diff', '--cached'))
