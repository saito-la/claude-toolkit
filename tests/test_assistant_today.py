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

    def test_linkify_keeps_every_ledger_of_a_project(self):
        """同じ案件の2枚の台帳を指す項目で、リンクにした後も両方の行への参照が残る。"""
        home = self.root / 'Projects/sample'
        (home / 'sub').mkdir(parents=True)
        (home / 'AGENTS.md').write_text('# sample', encoding='utf-8')
        for path in ('action-items.md', 'sub/action-items.md'):
            (home / path).write_text('# 題\n\n- [ ] 一\n- [ ] 二\n', encoding='utf-8')
        self.write('link.py', """import sys, urllib.parse
for line in sys.stdin.read().strip().split('\\n'):
    d, label, p, f, l = line.split('\\t')
    print('[%s](pj://open?%s)' % (label, urllib.parse.urlencode(dict(d=d, p=p, f=f, l=l))))
""")
        self.write('assistant.json', dict(features=dict(pjLinks=True), pjLinks=dict(link=str(self.root / 'link.py'))))
        self.write('today.md', '# 2030-01-01\n## やること\n1. 書類を出す ‹sample/action-items.md:3,4› ‹sample/sub/action-items.md:4›\n')
        self.invoke('linkify-today', 'today.md')
        text = (self.root / 'today.md').read_text(encoding='utf-8')
        self.assertNotIn('‹', text)
        out = subprocess.run(['node', '--input-type=module', '-e',
                              f"import {{refsOf}} from '{(ENGINE / 'today-refs.mjs').as_uri()}';"
                              "import {readFileSync} from 'fs';"
                              "console.log(refsOf(readFileSync('today.md','utf8')).map(r=>r.path+':'+r.n).join())"],
                             cwd=self.root, env=self.env, capture_output=True, encoding='utf-8')
        self.assertEqual(out.stdout.strip(), 'sample/action-items.md:3,sample/action-items.md:4,sample/sub/action-items.md:4')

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

    def test_personal_actions_only(self):
        self.write('assistant.json', dict(features=dict(actionsOnly=True)))
        self.write('action-items.md', '- [!] 費用の配分を決める\n- [ ] 先方が案を提出する\n')
        self.write('data/candidates.json', dict(ledgers=dict(upcoming=[dict(
            path='action-items.md', line=2, text='提出', deadline=dict(kind='external', ymd='2032-03-19'))])))
        draft = """# 今日 2032-03-01
## やること
1. 配分案を決める ‹action-items.md:1›
ほかの候補
## 2分で済むこと
2. 担当者に期限を伝える 10:00
## 先の締切
- 3/19（金） — 先方の提出 ‹action-items.md:2›
## 他人ボール
- 返事待ち
## 掲載判定
判断 1
督促 2
"""
        self.write('data/today-source.md', draft)
        self.invoke('check-today', '--render')
        self.invoke()
        result = (self.root / 'today.md').read_text(encoding='utf-8')
        self.assertIn('配分案を決める', result)
        self.assertIn('担当者に期限を伝える', result)
        for word in ['先方の提出', '返事待ち', '掲載判定', 'ほかの候補']:
            self.assertNotIn(word, result)
        for bad in ['判断 1', '督促 2', ' ‹action-items.md:2›']:
            self.write('data/today-source.md', draft.replace(bad, ''))
            self.invoke('check-today', '--render', code=1)
        for bad in ['返事待ち', '3/20以降に連絡する', '回答が届いたら選ぶ', '判断する\n   - 回答を待つ']:
            self.write('data/today-source.md', draft.replace('配分案を決める', bad))
            self.invoke('check-today', '--render', code=1)
        self.assertEqual(result, (self.root / 'today.md').read_text(encoding='utf-8'))
        self.write('data/today-source.md', draft.replace('配分案', '予算'))
        self.invoke(code=1)

    def test_without_today_file(self):
        self.write('assistant.json', dict(features=dict(todayFile=False)))
        self.assertIn('actionsOnly', subprocess.run(['node', str(ENGINE / 'check-today.mjs')], cwd=self.root, env=self.env,
                                                    capture_output=True, encoding='utf-8').stderr)
        self.write('assistant.json', dict(features=dict(actionsOnly=True, todayFile=False)))
        self.write('data/today-source.md', '# 今日 2032-03-01\n## やること\n1. 案を選ぶ 10:00\n## 掲載判定\n判断 1\n')
        self.invoke(code=1)
        self.invoke('check-today', '--render')
        self.invoke()
        self.assertFalse((self.root / 'today.md').exists())
        self.assertIn('案を選ぶ', (self.root / 'data/today-view.md').read_text(encoding='utf-8'))
        self.assertIn('今日の一覧：2032-03-01', self.invoke('headless', 'status'))
        self.invoke('open-today', '--no-open', code=1)

    def test_fit_today(self):
        self.write('assistant.json', dict(features=dict(actionsOnly=True, workload=True, fitToday=True)))
        draft = """# 今日 2032-03-01
## 受信トレイ
1. 見本を読む（約1時間30分） 11:00
   - 選択肢を確認する（約30分）
## やること
2. 案を選ぶ（約4分） 12:00
3. 【本日必須】記入する（約5分） 12:10
4. 【本日必須】相談する（約7分） 12:20
5. 【期限超過】回答する（約10分） 12:30
## 2分で済むこと
6. 指示を出す（2分） 12:40
## 掲載判定
判断 1 2 3 4 5 6
"""
        self.write('data/today-source.md', draft)
        def show(value, day='2032-03-01', code=0):
            self.write('data/candidates.json', dict(today=day, capacity=dict(freeMinutes=value, dayMinutes=120, assignableMinutes=value)))
            self.invoke('check-today', '--render', code=code)
            return (self.root / 'today.md').read_text(encoding='utf-8')
        result = show(24)
        self.invoke()
        primary, rest = result.split('<details>')
        self.assertIn('今日 4件・24分', primary)
        self.assertIn('6. 指示', primary)
        self.assertIn('3. 【本日必須】', primary)
        self.assertIn('ほかの候補 2件・1時間34分', rest)
        self.assertIn('   - 選択肢', rest)
        self.assertNotIn('見本', primary)
        self.assertNotIn('掲載判定', rest)
        # 一覧を確定した後に材料を集め直して持ち時間が減っても、一覧は使える。作業稿を変えれば使えない
        for value in (3, 119):
            self.write('data/candidates.json', dict(today='2032-03-01', capacity=dict(freeMinutes=value, dayMinutes=120, assignableMinutes=value)))
            self.invoke()
        self.write('data/today-source.md', draft.replace('案を選ぶ', '案を2つ選ぶ'))
        self.invoke(code=1)
        self.write('data/today-source.md', draft)
        self.assertEqual(result, show(24, '2032-03-02', 1))
        self.assertEqual(result, show(None, code=1))
        self.assertIn('22分超過', show(0))
        self.assertNotIn('<details>', show(118))
        self.write('data/today-source.md', draft.replace('（約4分）', ''))
        self.invoke('check-today', '--render', code=1)
        self.write('data/today-source.md', draft.replace('## 受信トレイ', '## 今日着手する' + chr(10) + '- 先に選ぶ（No.2）' + chr(10) + '## 受信トレイ'))
        self.assertIn('2. 案を選ぶ', show(24).split('<details>')[0])

    def test_future_deadlines_survive_render(self):
        day = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9))).date()
        self.write('assistant.json', dict(features=dict(actionsOnly=True, forecast=True),
                   credentialDir=str(self.root), deadlineTasks=dict(credential='fake.json')))
        self.write('fake.json', dict(expiry_date=10**13))
        self.write('offline.mjs', 'globalThis.fetch = async () => Response.json({items: []});')
        self.write('data/today-source.md', f"""# 今日 {day}
## 直近の締切
- {day.month}/{day.day}（当日） — 申請締切
## 掲載判定
""")
        self.invoke('check-today', '--render')
        self.assertNotIn('申請締切', (self.root / 'today.md').read_text(encoding='utf-8'))
        self.assertIn('申請締切', self.invoke('deadline-tasks', options=('--import', './offline.mjs')))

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

    def collect_rows(self, rows, day='2032-03-01'):
        (self.root / 'Projects').mkdir(exist_ok=True)
        self.write('Projects/action-items.md', rows)
        self.write('assistant.json', dict(credentialDir=str(self.root), workDoc=dict(id='sample', credential='fake.json'),
                                          deadlineTasks=dict(credential='fake.json')))
        self.write('fake.json', dict(expiry_date=10**13))
        self.env.update(DAY=day, TZ='Asia/Tokyo')
        self.write('offline.mjs', """
const day = process.env.DAY;
const instant = Date.parse(day + 'T00:00:00Z');
globalThis.Date = class extends Date {
  constructor(...args) { super(...(args.length ? args : [instant])); }
  static now() { return instant; }
};
const content = ['# Capture', '# 2w Schedule', day.replaceAll('-', '/'), '# Sink'].map(text => ({
  paragraph: { paragraphStyle: { namedStyleType: 'HEADING_1' }, elements: [{ textRun: { content: text } }] }
}));
globalThis.fetch = async (url, opts) => {
  if (opts.method && opts.method !== 'GET') throw Error(opts.method);
  if (url.includes('docs.googleapis.com')) return Response.json({body: {content}});
  if (url.includes('/users/@me/lists')) return Response.json({items: [{title: '締切', id: 'test'}]});
  if (url.includes('/lists/test/tasks')) return Response.json({items: JSON.parse(process.env.SAMPLE_TASKS || '[]')});
  throw Error(url);
};
""")
        self.invoke('collect', options=('--import', './offline.mjs'))
        return json.loads((self.root / 'data/candidates.json').read_text(encoding='utf-8'))['ledgers']

    def test_restart_after_gap(self):
        # 一覧から外した後に生成が中断。再開時は前回の一覧にない期日も拾う。
        self.write('today.md', '# 2031-09-29')
        data = self.collect_rows("""- [ ] 図案を送る（期限10/3）
- [ ] 見本を提出する（10/9必着）
- [ ] 色を決める（目安10/2）""", '2031-10-15')
        self.assertEqual([r['deadline']['overdueDays'] for r in data['overdue']], [6, 12])
        self.assertEqual(len(data['aims']), 1)

    def test_contract_without_due_date(self):
        # 複数の台帳にまたがる契約。受信一覧から省いた返事を引き継ぎ前に落とさない。
        self.write('other_action_items.md', '- [ ] 印刷契約の条件を読む')
        self.write('action-items.md', '- [ ] 版下の契約を発注係に渡す。準備に数週間かかる')
        row = dict(path='action-items.md', line=1, text='契約を渡す', mail={'subject': '印刷の回答', 'from': 'desk'})
        self.write('data/candidates.json', dict(ledgers=dict(ballReturned=[row])))
        before = """## やること
1. 条件を読む ‹other_action_items.md:1›
"""
        self.write('today.md', before)
        self.assertIn('返していない受信', self.invoke(code=1))
        self.write('today.md', before + '2. 契約を渡す ‹action-items.md:1›')
        self.invoke()

    def test_two_deadlines(self):
        data = self.collect_rows('- [ ] 2032-03-19までに表紙を選ぶ。3/31までに見本を送る（必着3/31）')
        self.assertEqual([r['deadline']['ymd'] for r in data['upcoming']], ['2032-03-19', '2032-03-31'])
        self.assertEqual(data['files'][0]['openCount'], 1)
        before = """# 2032-03-01
## やること
1. 表紙を選ぶ ‹action-items.md:1›
## 先の締切
- 3/31（水） — 見本を送る ‹action-items.md:1›
"""
        self.write('today.md', before)
        self.assertIn('2032-03-19', self.invoke(code=1))
        self.write('today.md', before + '- 3/19（金） — （No.1）')
        self.invoke()
        output = self.invoke('deadline-tasks', options=('--import', './offline.mjs'))
        self.assertIn('載せる期日 2 件', output)
        self.assertIn('+ 2032-03-19 表紙を選ぶ', output)
        self.assertIn('+ 2032-03-31 見本を送る', output)
        self.assertNotIn('+ 2032-03-31 表紙を選ぶ', output)

    def test_request_dates_are_not_deadlines(self):
        data = self.collect_rows('- [ ] 初校（依頼 3/8・期限 2032-03-12）、再校（依頼 3/12・期限 2032-03-20）', '2032-03-15')
        self.assertEqual([r['deadline']['ymd'] for r in data['overdue']], ['2032-03-12'])
        self.assertEqual([r['deadline']['ymd'] for r in data['upcoming']], ['2032-03-20'])

    def test_reason_for_deadline(self):
        data = self.collect_rows('- [ ] 掲示を外す。期限 2032-03-14（掲示の期限が 2032-03-13 のため）')
        self.assertEqual([r['deadline']['ymd'] for r in data['upcoming']], ['2032-03-14'])

    def test_meeting_different_sources(self):
        # 同じ開催回の案内と続報。通の一致だけでは重複を検出できない境界を記録。
        invite = '[案内](https://example.org/#all/1111111111111111)'
        reply = '[続報](https://example.org/#all/2222222222222222)'
        self.write('today.md', f"""## 受信トレイ
1. 第8回読書会の出欠を回答する {invite}
## やること
2. 第8回読書会の欠席を登録する {reply}""")
        self.assertNotIn('同じ出所', self.invoke())
        self.write('today.md', f'## やること\n1. 第8回読書会の出欠を回答する {invite} {reply}')
        self.invoke()

    def test_morning_changes(self):
        (self.root / 'Projects').mkdir()
        self.write('today.md', """# 2032-03-01
## やること
1. 票を書く ‹action-items.md:1›
2. 数を確かめる ‹action-items.md:2›
3. 印刷する ‹action-items.md:3›
4. 色を選ぶ ‹other_action_items.md:1›
5. 納品する ‹action-items.md:5›
6. 確認する ‹action-items.md:1,3›""")
        self.write('data/today-refs.json', dict(day='# 2032-03-01', rows={
            'action-items.md:1': '- [ ] 票を書く', 'action-items.md:2': '- [ ] 数を確かめる',
            'action-items.md:3': '- [ ] 印刷する'}))
        self.write('Projects/action-items.md', """- [ ] 分担の返事を確かめる
- [ ] 提出を確かめる
- [ ] 数を確かめる
- [x] 印刷する
- [x] 別件""")
        self.invoke('evidence')
        items = json.loads((self.root / 'data/evidence.json').read_text(encoding='utf-8'))['items']
        for index, mark in enumerate(['要確認', 'ずれた', '閉じた', '要確認', '要確認', '要確認']):
            self.assertIn(mark, items[index]['marks'])
            if mark != '閉じた':
                self.assertNotIn('閉じた', items[index]['marks'])

    def test_mark_added_after_first_check_is_same_row(self):
        """控えた後に固定の印が付いた行は同じ行とみなし、ずれていれば --fix で番号を直す。文が変わった行と、印が替わった行は報せる。"""
        (self.root / 'Projects').mkdir()
        mark, other = ' <!-- id:k7f3m2q9 -->', ' <!-- id:a2b3c4d5 -->'
        self.write('Projects/action-items.md', '- [ ] 票を書く\n- [ ] 数を確かめる\n')
        self.write('today.md', '# 2032-03-01\n## やること\n1. 票を書く ‹action-items.md:1›\n2. 数を確かめる `action-items.md` 2行\n')
        self.invoke()
        self.write('Projects/action-items.md', f'- [ ] 票を書く{mark}\n- [ ] 数を確かめる{other}\n')
        self.invoke()
        self.write('Projects/action-items.md', f'- [ ] 票を書く{mark}\n  - [ ] 用紙を選ぶ\n- [ ] 数を確かめる{other}\n')
        self.assertIn('3行へずれた', self.invoke(code=1))
        self.invoke('check-today', '--fix')
        self.assertIn('`action-items.md` 3行', (self.root / 'today.md').read_text(encoding='utf-8'))
        self.write('Projects/action-items.md', f'- [ ] 票を出す{mark}\n  - [ ] 用紙を選ぶ\n- [ ] 数を確かめる{other}\n')
        self.assertIn('台帳から無くなった', self.invoke(code=1))
        self.write('data/today-refs.json', dict(day='# 2032-03-01', rows={'action-items.md:1': '- [ ] 票を書く' + other}))
        self.write('Projects/action-items.md', f'- [ ] 票を書く{mark}\n  - [ ] 用紙を選ぶ\n- [ ] 数を確かめる{other}\n')
        self.assertIn('台帳から無くなった', self.invoke(code=1))

    def test_fix_renumbers_links_of_nested_ledger(self):
        """案件の下のフォルダにある台帳のリンクも --fix で直す。続いた番号がまとめてずれても取り違えず、範囲の中は直さない。"""
        home = self.root / 'Projects/sample'
        (home / 'sub').mkdir(parents=True)
        rows = [f'- [ ] 用件{n}' for n in range(1, 7)]
        ledger = lambda path, lines: (home / path).write_text('\n'.join(lines), encoding='utf-8')
        ledger('sub/action-items.md', rows); ledger('action-items.md', rows)
        link = lambda f, l: f'[sample](pj://open?d=sample&p=x&s=0&f={f}&l={l})'
        nested = 'sub/action-items.md'
        text = f"""# 2032-03-01
## やること
1. 甲 {link(nested, '1,2')} {link('action-items.md', '2')}
2. 乙 {link(nested, '3')}
## 掲載対象外
- 丙 {link(nested, '3')}
"""
        self.write('today.md', text)
        self.invoke()
        ledger(nested, ['- [ ] 新しい用件'] + rows)
        self.assertIn('--fix で直す', self.invoke(code=1))
        self.invoke('check-today', '--fix')
        fixed = (self.root / 'today.md').read_text(encoding='utf-8')
        self.assertEqual(fixed, text.replace(f'{nested}&l=3', f'{nested}&l=4').replace('l=1,2', 'l=2,3'))
        self.assertNotIn('ずれた', self.invoke())
        pins = json.loads((self.root / 'data/today-refs.json').read_text(encoding='utf-8'))['rows']
        self.assertEqual({k: v for k, v in pins.items() if 'sub/' in k},
                         {f'sample/{nested}:{n + 1}': rows[n - 1] for n in (1, 2, 3)})
        ranged = f"# 2032-03-02\n## やること\n1. 甲 {link(nested, '2-3')}\n"
        self.write('today.md', ranged)
        self.invoke()
        ledger(nested, ['- [ ] もう1件', '- [ ] 新しい用件'] + rows)
        self.assertIn('手で直す', self.invoke('check-today', '--fix', code=1))
        self.assertEqual((self.root / 'today.md').read_text(encoding='utf-8'), ranged)

    def test_archived_since_morning_and_unread_mail(self):
        projects = self.root / 'Projects'
        projects.mkdir()
        env = dict(self.env, GIT_AUTHOR_DATE='2032-03-01T00:00:00Z', GIT_COMMITTER_DATE='2032-03-01T00:00:00Z')
        git = lambda *a: subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=me@example.org', *a],
                                        cwd=projects, env=env, check=True, capture_output=True)
        rows = ['- [ ] 票を書く', '- [ ] 月次の報告', '- [ ] 見積を頼む <!-- id:k7f3m2q9 -->', '- [ ] 返事を待つ 待ち：desk@example.org 2032-02-20']
        self.write('Projects/action-items.md', '\n'.join(rows))
        self.write('Projects/action-items-archive.md', '- [x] 月次の報告 済み：2月分')
        git('init', '-q'); git('add', '.'); git('commit', '-qm', '1')
        self.write('Projects/action-items.md', rows[3])
        self.write('Projects/action-items-archive.md', '\n'.join(['- [x] 月次の報告 済み：2月分', '- [x] 票を書く 済み：確認',
                                                                 '- [x] 先方が辞退 <!-- id:k7f3m2q9 -->']))
        self.write('today.md', '# 2032-03-01\n## やること\n' + '\n'.join(f'{n}. 用件{n} ‹action-items.md:{n}›' for n in (1, 2, 3, 4)))
        self.write('data/today-refs.json', dict(day='# 2032-03-01', rows={f'action-items.md:{i + 1}': r for i, r in enumerate(rows)}))
        cfg = json.loads((self.root / 'assistant.json').read_text()) if (self.root / 'assistant.json').exists() else {}
        self.write('assistant.json', dict(cfg, credentialDir=str(self.root), gmail=dict(credential='fake.json', account='me@example.org')))
        self.write('fake.json', dict(expiry_date=10**13, access_token='sample'))
        self.write('down.mjs', "globalThis.fetch = async () => new Response('', { status: 503 });")
        output = self.invoke('evidence', '--since', '2032-03-01T01:00:00Z', options=('--import', './down.mjs'))
        marks = [i['marks'] for i in json.loads((self.root / 'data/evidence.json').read_text(encoding='utf-8'))['items']]
        # 先月に閉じた同じ文面の行を、今日閉じたと読まない
        self.assertEqual([m[0] for m in marks[:3]], ['閉じた', '要確認', '閉じた'])
        self.assertIn('メール未確認', marks[3])
        self.assertNotIn('変化なし', marks[3])
        self.assertIn('読めなかった', output)

    def test_missing_reference_keeps_task_and_marks_step(self):
        self.collect_rows('- [ ] 期限3/19 見本を送る')
        self.write('today.md', '# 2032-03-01')
        self.env['SAMPLE_TASKS'] = json.dumps([dict(title='見本', id='x', status='needsAction',
            notes='assistant-key: action-items.md@2032-03-19', due='2032-03-19')])
        self.invoke('deadline-tasks', '--apply', options=('--import', './offline.mjs'))
        steps = json.loads((self.root / 'data/steps.json').read_text(encoding='utf-8'))
        self.assertIn('tasks', steps['2032-03-01'])

    def test_ambiguous_dispatch(self):
        self.write('assistant.json', dict(features=dict(pjLinks=True), pjLinks=dict(open='unused')))
        self.write('today.md', """## やること
1. 確認 [desk](pj://open?d=a&p=one) [desk](pj://open?d=b&p=two)""")
        for args, code in [((), 1), (('--pick', 'desk'), 1), (('--pick', 'b'), 0)]:
            result = subprocess.run(['node', str(ENGINE / 'dispatch.mjs'), '--item', '1', '--dry-run', *args],
                                    cwd=self.root, env=self.env, input='理由：点検', capture_output=True, encoding='utf-8')
            self.assertEqual(result.returncode, code, result.stdout + result.stderr)
            if code:
                self.assertIn('--pick', result.stderr)
                self.assertNotIn('開く先', result.stdout)
            else:
                self.assertIn('開く先：b', result.stdout)

    def test_scheduled_cancelled_and_sent(self):
        incoming = 'abcd1234abcd1234'
        row = f'- [ ] 資料を返信する 期限3/19 {incoming}'
        self.collect_rows(row)
        cfg = json.loads((self.root / 'assistant.json').read_text())
        cfg['gmail'] = dict(credential='fake.json', account='me@example.org')
        self.write('assistant.json', cfg)
        self.write('fake.json', dict(expiry_date=10**13, access_token='sample'))
        self.write('today.md', f"""# 2032-03-01
## 直近の締切
- 3/19（金） — 返信の送信を確かめる ‹action-items.md:1› [依頼](https://example.org/#all/{incoming})""")
        self.write('gmail.mjs', """
import './offline.mjs';
const other = globalThis.fetch;
const state = process.env.MAIL_STATE;
const msg = (id, from, to, labelIds, time) => ({
  id, threadId: 't', labelIds, internalDate: String(time),
  payload: { headers: [{name: 'From', value: from}, {name: 'To', value: to},
    {name: 'Date', value: new Date(time).toUTCString()}] }
});
const request = msg('abcd1234abcd1234','desk@example.org','me@example.org',['INBOX'],Date.now()-900000);
const reply = msg('1234abcd1234abcd','me@example.org','desk@example.org',
  ['DRAFT','SENT'].includes(state) ? [state] : [], Date.now()+(state === 'scheduled' ? 3600000 : -300000));
globalThis.fetch = async (url,opts) => {
  const u = new URL(url);
  if (u.hostname !== 'gmail.googleapis.com') return other(url,opts);
  const path = u.pathname.split('/me/')[1];
  if (path === 'settings/sendAs') return Response.json({sendAs:[{sendAsEmail:'me@example.org'}]});
  if (path === 'messages') return Response.json({messages:[u.searchParams.get('q').includes('in:sent') ? reply : request]});
  if (path === 'drafts') return Response.json({});
  if (path === 'threads/t') return Response.json({messages:[request,reply]});
  if (path === 'messages/'+request.id) return Response.json(request);
  if (path === 'messages/'+reply.id) return Response.json(reply);
  throw Error(path);
};
""")
        options = ('--import', './gmail.mjs')
        for state, mark in [('scheduled', '予約した'), ('elapsed', '要確認'), ('DRAFT', '下書き'), ('SENT', '送った')]:
            with self.subTest(state=state):
                self.env['MAIL_STATE'] = state
                self.invoke('collect', options=options)
                data = json.loads((self.root / 'data/candidates.json').read_text())
                self.assertEqual(len(data['sent']['messages']), int(state == 'SENT'))
                self.assertEqual(bool(data['mailState']['ledgerRows'][0]['scheduledIds']), state in ('scheduled', 'elapsed'))
                self.assertEqual(bool(data['ledgers']['ballReturned']), state == 'DRAFT')
                self.assertEqual(data['ledgers']['upcoming'][0]['deadline']['ymd'], '2032-03-19')
                if state != 'SENT':
                    self.invoke(options=options)
                output = self.invoke('evidence', '--since', '2032-02-29', options=options)
                self.assertIn(mark, output)
                if state != 'SENT':
                    self.assertNotIn('送った「', output)
                if state == 'scheduled':
                    result = subprocess.run(['node', str(ENGINE / 'close-items.mjs')], cwd=self.root, env=self.env,
                                            input='action-items.md\t1\t資料\t予約送信', capture_output=True, encoding='utf-8', check=True)
                    self.assertIn('予約', result.stdout)
                    self.assertNotIn('行を閉じる', result.stdout)
                    listing = (self.root / 'today.md').read_text(encoding='utf-8')
                    self.write('today.md', listing.replace('返信の送信を確かめる', '返信する'))
                    self.assertIn('再送を促さず', self.invoke(code=1, options=options))
                    self.write('today.md', '## やること'+chr(10)+'1. 返信する ‹action-items.md:1›')
                    self.assertIn('再送を促さず', self.invoke(code=1, options=options))
                    self.write('today.md', listing)

    def test_pending_notice_does_not_create_another_draft(self):
        self.write('notice.mjs', """
import { judgeRule, withRuleDefaults } from './notices.mjs';
import assert from 'node:assert/strict';
const rule = withRuleDefaults({label:'sample', weekdays:['Mon'], from:'09:00', to:'17:00',
  notifyTo:[], draftLine:'sample', lookaheadDays:1});
const facts = [{kind:'appointment', start:'2032-03-01T09:00', end:'2032-03-01T10:00', title:'sample'}];
const run = mails => judgeRule(rule, {today:'2032-03-01', facts, absent:/^absent$/, mails, marks:[]});
const mail = {id:'a', sentYmd:'2032-03-01', text:'3/1'};
const scheduled = run([{...mail, scheduled:true}]);
assert.equal(scheduled.items[0].notified, null);
assert.equal(scheduled.items[0].scheduled, 'a');
assert.equal(scheduled.draft, null);
assert.ok(run([]).draft);
assert.equal(run([mail]).items[0].notified.id, 'a');
""".replace('./notices.mjs', (ENGINE / 'notices.mjs').as_uri()))
        subprocess.run(['node', 'notice.mjs'], cwd=self.root, env=self.env, check=True)
