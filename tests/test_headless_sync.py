"""同期の競合と未追跡資料の保全を一時リポジトリで検証する。"""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ENGINE = Path(__file__).resolve().parents[1] / 'skills/assistant/scripts/headless.mjs'


class SyncTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name)
        self.env = dict(os.environ, HOME=str(home), ASSISTANT_INSTANCE=str(home),
                        GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM='1',
                        GIT_AUTHOR_NAME='test', GIT_COMMITTER_NAME='test',
                        GIT_AUTHOR_EMAIL='test@example.invalid', GIT_COMMITTER_EMAIL='test@example.invalid')
        (home / 'assistant.json').write_text('{}')
        self.src = home / 'upstream'
        self.repo = home / 'Projects/ledger'
        self.git(home, 'init', '-q', 'upstream')
        (self.src / 'action-items.md').write_text('base')
        (self.src / '.gitignore').write_text('private/')
        self.commit()
        self.git(home, 'clone', '-q', str(self.src), str(self.repo))
        self.git(self.repo, 'config', 'merge.autoStash', 'true')
        (self.repo / 'unrelated').write_text('keep')
        (self.repo / 'private').mkdir()
        (self.repo / 'private/data').write_text('local')

    def git(self, folder, *args):
        return subprocess.check_output(['git', *args], cwd=folder, env=self.env)

    def commit(self):
        self.git(self.src, 'add', '.')
        self.git(self.src, 'commit', '-qm', 'fixture')

    def sync(self, conflict=None):
        before = self.git(self.repo, 'rev-parse', 'HEAD')
        index = self.git(self.repo, 'ls-files', '-s')
        result = subprocess.run(['node', str(ENGINE), 'sync'], cwd=self.repo.parent.parent,
                                env=self.env, capture_output=True, text=True)
        # 台帳のリポジトリは追随できなくても止めず（終了コード 0）、そのリポジトリだけ動かさずに知らせる
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        if conflict:
            self.assertIn(conflict, result.stdout)
            self.assertIn('作業コピーのまま読む', result.stdout)
            self.assertNotIn('unrelated', result.stdout)
            self.assertEqual(index, self.git(self.repo, 'ls-files', '-s'))
        expected = before if conflict else self.git(self.src, 'rev-parse', 'HEAD')
        self.assertEqual(expected, self.git(self.repo, 'rev-parse', 'HEAD'))
        self.assertEqual(b'', self.git(self.repo, 'stash', 'list'))
        self.assertEqual('keep', (self.repo / 'unrelated').read_text())
        self.assertEqual('local', (self.repo / 'private/data').read_text())

    def test_staged_and_unstaged(self):
        p = self.repo / 'action-items.md'
        p.write_text('stage')
        self.git(self.repo, 'add', p.name)
        p.write_text('work')
        (self.src / p.name).write_text('remote')
        self.commit()
        self.sync(p.name)
        self.assertEqual('work', p.read_text())

    def test_untracked(self):
        name = '資料 1.md'
        (self.repo / name).write_text('local')
        (self.src / name).write_text('remote')
        self.commit()
        self.sync(name)
        self.assertEqual('local', (self.repo / name).read_text())

    def test_ignored(self):
        (self.src / 'private').mkdir()
        (self.src / 'private/data').write_text('synthetic')
        self.git(self.src, 'add', '-f', 'private/data')
        self.commit()
        self.sync('private/data')

    def test_diverged(self):
        (self.repo / 'local.md').write_text('local')
        self.git(self.repo, 'add', 'local.md')
        self.git(self.repo, 'commit', '-qm', 'local')
        (self.src / 'another').write_text('remote')
        self.commit()
        before = self.git(self.repo, 'rev-parse', 'HEAD')
        result = subprocess.run(['node', str(ENGINE), 'sync'], cwd=self.repo.parent.parent,
                                env=self.env, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('分岐している', result.stdout)
        self.assertEqual(before, self.git(self.repo, 'rev-parse', 'HEAD'))

    def test_unrelated(self):
        (self.repo / 'action-items.md').write_text('edits')
        (self.src / 'another').write_text('remote')
        self.commit()
        self.sync()
        self.assertEqual('edits', (self.repo / 'action-items.md').read_text())


if __name__ == '__main__':
    unittest.main()
