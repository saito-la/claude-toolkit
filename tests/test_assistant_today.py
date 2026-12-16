"""today.mdの案件の集約と番号参照を一時インスタンスで検証する。"""
import datetime
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ENGINE = Path(__file__).resolve().parents[1] / 'skills/assistant/scripts'


class Today(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / 'data').mkdir()
        self.env = dict(os.environ, HOME=tmp.name, USERPROFILE=tmp.name, ASSISTANT_INSTANCE=tmp.name)
        self.write('assistant.json', {})
        self.write('data/candidates.json', {})

    def write(self, path, data):
        (self.root / path).write_text(data if isinstance(data, str) else json.dumps(data), encoding='utf-8')

    def invoke(self, name='check-today', *args, code=0, options=()):
        result = subprocess.run(['node', *options, str(ENGINE / (name + '.mjs')), *args],
                                cwd=self.root, env=self.env, capture_output=True, encoding='utf-8')
        self.assertEqual(result.returncode, code, result.stdout + result.stderr)
        return result.stdout

    def test_hint_only_for_matching_pair_across_sections(self):
        for section, who, time, warn in [('やること', 'A', '09:30', True),
                                         ('やること', 'B', '09:30', False),
                                         ('やること', 'A', '10:30', False),
                                         ('下書き', 'A', '09:30', False)]:
            with self.subTest(section=section, who=who, time=time):
                self.write('today.md', f"""# Today
## 下書き
1. Aさんに返信 [案](https://example.org/#drafts?compose=abc)
   - 9:30の面談を確定する
## {section}
2. {time} {who}先生との面談
## 今日の予定
- 9:30 Aさん（No.1）
""")
                self.assertEqual('相手と時刻が一致' in self.invoke(), warn)

    def test_schedule_with_multiple_references(self):
        tasks = """## やること
1. 10:00 資料を確認する
2. 10:00 議題を整理する
## 今日の予定
"""
        self.write('today.md', tasks + '- 10:00 会議（No.1・2）')
        self.assertIn('開始時刻が一致', self.invoke())
        self.write('today.md', tasks + '- 11:00 会議（No.1）（No.2）')
        self.assertNotIn('開始時刻が一致', self.invoke())

    def test_same_source_still_fails(self):
        self.write('action-items.md', '- [ ] sample')
        self.write('today.md', '## やること\n1. X ‹action-items.md:1›\n2. Y ‹action-items.md:1›')
        self.assertIn('同じ出所', self.invoke(code=1))

    def test_plan_and_forecast(self):
        self.write('assistant.json', {'features': {'forecast': True, 'workload': True}})
        self.write('action-items.md', '- [ ] X\n- [ ] Y')
        self.write('today.md', """# 2025-01-06
## 今日の見立て
1. 面談（No.1）。理由［予定直結］：当日の準備。
## 今日着手する
- （No.1）
## やること
1. 面談（約7分） ‹action-items.md:1,2›
   - 資料を読む（5分）
   - 連絡する（2分）
## 他人ボール
- （No.1）
""")
        cand = dict(today='2025-01-06', capacity=dict(assignableMinutes=7),
                    kyo=dict(plan=dict(found=True, lines=['資料を読む', '連絡する'])))
        self.write('data/candidates.json', cand)
        self.invoke('predictions', 'record')
        self.invoke()
        cand['today'] = '2025-01-07'
        self.write('data/candidates.json', cand)
        self.invoke('predictions', 'check', '--date', '2025-01-06')
        record = (self.root / 'predictions/2025-01-06.md').read_text(encoding='utf-8')
        self.assertIn('今日着手する：はい', record)
        self.write('today.md', '## 他人ボール\n- （No.9）')
        self.assertIn('（No.9）に当たる項目', self.invoke(code=1))

    def test_deadline_references(self):
        day = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9))).date()
        self.write('assistant.json', dict(credentialDir=str(self.root), deadlineTasks=dict(credential='fake.json')))
        self.write('fake.json', dict(expiry_date=10**13))
        self.write('offline.mjs', 'globalThis.fetch = async () => Response.json({items: []});')
        self.write('data/candidates.json', dict(today=str(day), ledgers=dict(upcoming=[
            dict(path='action-items.md', line=1, deadline=dict(kind='external', ymd=str(day)))])))
        self.write('today.md', f"""# {day}
## 下書き
1. 提出 ‹action-items.md:1›
2. 返信 [案](https://example.org/#drafts?compose=abc)
## 直近の締切
- {day.month}/{day.day}（当日） — （No.1）
- {day.month}/{day.day}（当日） — （No.2）
""")
        output = self.invoke('deadline-tasks', options=('--import', './offline.mjs'))
        self.assertIn('載せる期日 2 件', output)
        self.assertIn('提出', output)
        self.assertIn('返信', output)
        self.assertNotIn('No.', output)
