"""実際のpjと一時HOME・偽Orcaで、外部への起動・送信なしに検証する。"""
from contextlib import closing
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest

HERE = Path(__file__).resolve().parent
PJ = HERE.parent / 'skills/pj/scripts'
WIN = os.name == 'nt'
BASH = str(Path(shutil.which('git')).parent.parent / 'bin/bash.exe') if WIN else 'bash'
AGENTS = ('claude', 'codex', 'agy')
TASK = '図書室との打合せと書架整理を進めて'
QUERY = 'Booksのセッションを{}で起動して。' + TASK

FAKE = '''#!/usr/bin/env python3
from pathlib import Path
import json, sys, os
base = Path.home()
agent = os.environ['PROVIDER']
name = 'antigravity' if agent == 'agy' else agent
cwd = str(base / 'Projects/demo')
args = sys.argv[1:]
op = ' '.join(args[:2])
active = os.environ.get('LIVE')
if '--help' in args:
    print('SESSION_ID' if os.environ.get('UNSUPPORTED') else '--resume SESSION_ID --cd --conversation --prompt-interactive')
    sys.exit()
if Path(sys.argv[0]).stem != 'orca':
    print(json.dumps([dict(sessionId='aaaa', cwd=os.environ.get('LIVE_CWD'))] if active else []))
    sys.exit()
a = dict(agentType=name, address='term_test', state=os.environ.get('STATE', 'working'), hasLivePty=True)
t = dict(handle='term_test', agentIdentity=name, connected=True, writable=True, worktreePath=cwd)
if active == 'unknown':
    t['agentIdentity'] = None
if active == 'desk':
    cwd = t['worktreePath'] = str(base / 'Projects/desk')
r = {'status --json':dict(reachable=True), 'repo list':dict(repos=[dict(path=cwd)]),
     'worktree list':dict(worktrees=[dict(path=cwd,displayName='書架の整理 · demo',isMainWorktree=True)]),
     'orchestration send':dict(messageId='msg_1',warnings=['書きかけの文がある'] if os.environ.get('HELD') else None),
     'orchestration inbox':dict(messages=[dict(id='msg_1',read=0,delivered_at=None if os.environ.get('HELD') else 'now')]),
     'worktree ps':dict(worktrees=[dict(path=cwd,agents=[a])] if active else []),
     'terminal list':dict(terminals=[t] if active else []),
     'worktree create':dict(worktree=dict(path=cwd))}.get(op, {})
if op in ('worktree create','worktree set','terminal create','orchestration send','terminal send'):
    with (base / 'calls').open('a') as f:
        print(json.dumps([op,args,sys.stdin.read() if op=='orchestration send' else '']),file=f)
    if os.environ.get('FAIL'):
        sys.exit(1)
print(json.dumps(dict(result=r)))
'''

class Routing(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=Path.home())
        self.addCleanup(tmp.cleanup)
        self.base = b = Path(tmp.name).resolve()
        self.pj = b / '.claude/skills/pj/scripts'
        self.pj.mkdir(parents=True)
        for f in PJ.glob('pj[-_]*'):
            if f.is_file():
                shutil.copy(f, self.pj)
        self.go = self.pj / 'pj-dispatch.py'
        (b / 'bin').mkdir()
        for tool in ['orca', *AGENTS, 'open', 'ssh']:
            f = b / 'bin' / tool
            if WIN:
                f.with_suffix('.py').write_text(FAKE,encoding='utf-8')
                f.with_suffix('.cmd').write_text(f'@"{sys.executable}" "{f}.py" %*',encoding='utf-8')
                f.write_text(f'#!/bin/sh{chr(10)}exec python "{f.as_posix()}.py" "$@"')
            else:
                f.write_text(FAKE)
            f.chmod(0o700)
        check = b / 'bin/pgrep'
        check.write_text('#!/bin/sh' + chr(10) + 'exit 1')
        check.chmod(0o700)
        self.env = dict(PATH=f'{b}/bin:{Path(sys.executable).parent}:/usr/bin:/bin', HOME=str(b),
                        TMPDIR=str(b), PROVIDER='claude', SSH_CONNECTION='test', PYTHONUTF8='1')
        if WIN:
            (b / 'bin/python3').write_text('#!/bin/sh'+chr(10)+'exec python "$@"')
            self.env.update({k:v for k,v in os.environ.items() if k.upper() in
                             ('SYSTEMROOT','COMSPEC','PATHEXT','WINDIR','SYSTEMDRIVE','OS')})
            self.env.update(USERPROFILE=str(b),TEMP=str(b), TMP=str(b), APPDATA=str(b/'AppData'),
                            PATH=str(b/'bin')+';'+os.environ['PATH'])
        for rel in ['demo/Books', 'demo/general', 'desk']:
            d = b / 'Projects' / rel
            d.mkdir(parents=True)
            (d / 'AGENTS.md').write_text(chr(10).join(['---','aliases: [図書室]' if 'general' in rel else 'aliases: []','---','# Test']))
        self.root = b / 'Projects/demo'
        subprocess.run(['git','init','-q',self.root],env=self.env,check=True)
        self.cwd = str(self.root / 'Books')
        for rel, sql in [
            ('.codex/state_5.sqlite','threads(id,updated_at,cwd,title,first_user_message,source,archived)'),
            ('.gemini/antigravity-cli/conversation_summaries.db','conversation_summaries(conversation_id,last_modified_time,workspace_uris,title,preview,nesting_depth,parent_conversation_id)')]:
            db = b / rel
            db.parent.mkdir(parents=True)
            with closing(sqlite3.connect(db)) as c, c:
                c.execute('create table ' + sql)

    def seed(self):
        b = self.base
        d = b / '.claude/projects/demo'
        d.mkdir(parents=True)
        data = dict(type='user', message=dict(content=TASK), timestamp=time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),cwd=self.cwd)
        (d / 'aaaa.jsonl').write_text(json.dumps(data,separators=(',',':')))
        with closing(sqlite3.connect(b / '.codex/state_5.sqlite')) as c, c:
            c.execute("insert into threads values('bbbb',?,?,'',?,'cli',0)",(time.time(),self.cwd,TASK))
        with closing(sqlite3.connect(b / '.gemini/antigravity-cli/conversation_summaries.db')) as c, c:
            c.execute("insert into conversation_summaries values('cccc',datetime('now'),?,'',?,0,'')",
                      (json.dumps([Path(self.cwd).as_uri()]),TASK))

    def invoke(self, agent, *opts, query=None, success=True, **env):
        result = subprocess.run([sys.executable,self.go,'go',*opts,query or QUERY.format(agent)],
                                env=dict(self.env,PROVIDER=agent,**env),capture_output=True,encoding='utf-8')
        self.assertEqual(result.returncode == 0, success, result.stdout+result.stderr)
        return result.stdout

    def calls(self, op):
        log = self.base / 'calls'
        return [x for x in map(json.loads,log.read_text().splitlines()) if x[0] == op] if log.exists() else []

    def test_new_and_pj_retry(self):
        for n, a in enumerate(AGENTS,1):
            out = self.invoke(a)
            self.assertIn('新規 demo/Books '+a,out)
            self.assertEqual(len(self.calls('worktree create')),n)
            cmd = self.calls('terminal create')[-1][1]
            program = 'agy -i' if a == 'agy' else a
            if WIN:
                self.assertIn(program+' $p',self.script_text(cmd))
            else:
                self.assertIn('/Books && '+program,self.script_text(cmd))
            prompt = next(self.base.glob('pj-orca-prompt-*'))
            self.assertIn(TASK,prompt.read_text())
            self.assertNotIn('起動して',prompt.read_text())
            p = subprocess.run([BASH, self.pj/'pj-go.sh',QUERY.format(a)],env=dict(self.env,PROVIDER=a),capture_output=True,encoding='utf-8')
            self.assertEqual(p.returncode,0,p.stderr)
            self.assertEqual(len(self.calls('worktree create')),n)

    def test_workspace_goes_under_named_bot(self):
        orca = self.base / 'bin' / ('orca.py' if WIN else 'orca')
        orca.write_text(orca.read_text(encoding='utf-8').replace("dict(worktrees=[dict(path=cwd,agents=[a])] if active else [])",
            "dict(worktrees=[dict(path=cwd,worktreeId='folder:f1',bot='HELPER',botHome=True)])"),encoding='utf-8')
        # 会話の印が付かないよう独立で作り、親は後から付ける
        for name, query, sets in [('OTHER','b',0), ('','c',0), ('HELPER','a',1)]:
            self.invoke('claude',query=QUERY.format('claude')+query,PJ_ORCA_PARENT=name)
            self.assertEqual([x for x in self.calls('worktree create')[-1][1] if 'parent' in x],['--no-parent'])
            self.assertEqual(len(self.calls('worktree set')),sets)
        args = self.calls('worktree set')[0][1]
        self.assertEqual(args[args.index('--parent-worktree')+1],'folder:f1')

    @unittest.skipIf(WIN, '表示名は Mac だけで使う')
    def test_label_names_new_workspace(self):
        self.invoke('claude',query=QUERY.format('claude')+'a')
        self.assertEqual(self.calls('worktree set'),[])
        self.invoke('claude',query=QUERY.format('claude')+'b',PJ_ORCA_LABEL='書架の整理')
        args = self.calls('worktree set')[-1][1]
        self.assertEqual(args[args.index('--display-name')+1],'書架の整理 · Books')
        self.assertEqual(len(self.calls('worktree create')),2)
        # 右端で切れる長さなら、括弧書きを省き、切れ目で止める
        self.invoke('claude',query=QUERY.format('claude')+'c',PJ_ORCA_LABEL='書架の配置を見直す作業（計画の2章）を、貸出の件に続けて進めるか')
        args = self.calls('worktree set')[-1][1]
        self.assertEqual(args[args.index('--display-name')+1],'書架の配置を見直す作業 · Books')

    def test_label_length(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location('pj_label', Path(__file__).resolve().parents[1]/'skills/pj/scripts/pj_label.py')
        label = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(label)
        self.assertEqual(label.shorten('  短い\n名前 ','Books'),'短い 名前 · Books')
        self.assertEqual(label.shorten('夜間の処理が止まったまま：backup-nightly-job','long-name'),'夜間の処理が止まったまま · long-name')
        for text in ('切れ目の無いとても長い用件の名前がここに続く例で縮める','a'*80,'（'+'注'*40+'）','あ、'+'い'*40):
            for folder in ('Books','quite-long-folder'):
                shown = label.shorten(text,folder)
                self.assertLessEqual(label.width(shown),label.WIDTH,shown)
                self.assertTrue(shown.endswith('… · '+folder),shown)
        self.assertEqual(label.shorten('い'*40,'f'*60),'い'*7+'… · '+'f'*60)

    def script_text(self, args):
        line = args[args.index('--command')+1]
        if WIN:
            return Path(line.split("'")[1]).read_text(encoding='utf-8-sig').replace("'", "")
        return line

    @unittest.skipIf(WIN, 'Mac launch settings')
    def test_project_launch_settings(self):
        helper = self.base / 'bin/pj-claude-home'
        helper.write_text(chr(10).join(['#!/bin/sh', 'echo "$HOME/.claude"',
                                        'if [ "$PJ_CLAUDE_LAUNCH" = 1 ]; then echo "opus[1m] high"; fi']))
        helper.chmod(0o700)
        p = subprocess.run([BASH, self.pj/'pj-orca.sh', 'demo/Books'], env=self.env, capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        cmd = self.script_text(self.calls('terminal create')[-1][1])
        self.assertIn('CLAUDE_CONFIG_DIR=', cmd)
        self.assertIn('claude --model opus[1m] --effort high', cmd.replace(chr(92), ''))
        helper.write_text('#!/bin/sh' + chr(10) + 'echo "$HOME/.claude"')
        p = subprocess.run([BASH, self.pj/'pj-orca.sh', 'demo/Books'], env=self.env, capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertNotIn('--model', self.script_text(self.calls('terminal create')[-1][1]))

    @unittest.skipIf(WIN, 'Windowsは最上位でも端末で起動する')
    def test_root_uses_orca_agent_launch(self):
        for a in AGENTS:
            prompt = self.base / 'request.txt'
            prompt.write_text(TASK, encoding='utf-8')
            p = subprocess.run([BASH, self.pj/'pj-orca.sh', 'demo', '--agent', a, '--prompt-file', prompt],
                               env=dict(self.env, PROVIDER=a), capture_output=True, encoding='utf-8')
            self.assertEqual(p.returncode, 0, p.stderr)
            args = self.calls('worktree create')[-1][1]
            self.assertEqual(args[args.index('--agent')+1], 'antigravity' if a == 'agy' else a)
            self.assertIn(TASK, args[args.index('--prompt')+1])
        self.assertEqual(self.calls('terminal create'), [])

    def test_resume(self):
        self.cwd = str(self.base / 'orca/workspaces/demo/closed/Books')
        self.seed()
        for a,cmd in zip(AGENTS,['claude --resume aaaa','codex resume bbbb --cd .','agy --conversation cccc -i']):
            self.assertIn('再開',self.invoke(a))
            line = self.script_text(self.calls('terminal create')[-1][1])
            self.assertIn(cmd, line)
            if a == 'codex':
                self.assertIn(str(self.root / 'Books'), line.split(cmd)[0])
                self.assertNotIn('closed', line)

    @unittest.skipIf(WIN, 'symlinkの作成に権限が要る')
    def test_resume_from_account_profile(self):
        # アカウントごとの設定は同じprojectsへのリンクを持つ。同じ会話を2件と数えると続きを選べない。
        self.seed()
        home = self.base / 'Library/Application Support/orca/claude-profiles/one/home'
        home.mkdir(parents=True)
        (home / 'projects').symlink_to(self.base / '.claude/projects')
        for env in ({}, dict(CLAUDE_CONFIG_DIR=str(home))):
            self.assertIn('再開', self.invoke('claude', '--dry-run', **env))

    def test_codex_resume_root(self):
        result = subprocess.run([BASH, self.pj/'pj-orca.sh', '--agent', 'codex', '--resume', 'bbbb',
                                 '--dir', str(self.root)], env=dict(self.env, PROVIDER='codex'),
                                capture_output=True, encoding='utf-8')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('codex resume bbbb --cd .', self.script_text(self.calls('terminal create')[-1][1]))

    def test_codex_sqlite_home(self):
        # Orcaのようにhomeを差し替えても、config.tomlのsqlite_homeが指す共有の状態DBを読む
        self.cwd = str(self.base / 'orca/workspaces/demo/closed/Books')
        self.seed()
        account = self.base / 'orca/codex-accounts/demo/home'
        account.mkdir(parents=True)
        shared = (self.base / '.codex').as_posix()
        (account / 'config.toml').write_text(f'sqlite_home = "{shared}"' + chr(10))
        self.assertIn('再開', self.invoke('codex', CODEX_HOME=str(account)))
        self.assertIn('codex resume bbbb', self.script_text(self.calls('terminal create')[-1][1]))
        (account / 'config.toml').write_text('')
        # 受付の重複除けに掛からないよう、依頼の文を変えて試す
        for n, extra in enumerate([{}, {'CODEX_SQLITE_HOME': shared}], 2):
            query = QUERY.format('codex') + f'（{n}回目）'
            if extra:
                self.assertIn('再開', self.invoke('codex', query=query, CODEX_HOME=str(account), **extra))
            else:
                self.invoke('codex', query=query, CODEX_HOME=str(account), success=False)

    def test_legacy_continue(self):
        self.cwd = str(self.base / 'orca/workspaces/demo/closed/Books')
        self.seed()
        for a, expected in zip(AGENTS, ['claude --resume aaaa', 'codex resume bbbb', 'agy --conversation cccc']):
            result = subprocess.run([BASH, self.pj/'pj-orca.sh', '--agent', a, '--continue', 'demo/Books'],
                                    env=dict(self.env, PROVIDER=a), capture_output=True, encoding='utf-8')
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn(expected, self.script_text(self.calls('terminal create')[-1][1]))

    def test_live(self):
        self.seed()
        for n,a in enumerate(AGENTS,1):
            self.assertIn('再利用',self.invoke(a,LIVE='yes'))
            calls = self.calls('orchestration send')
            self.assertEqual(len(calls),n)
            self.assertIn(TASK,calls[-1][2])
            self.assertNotIn('起動して',calls[-1][2])
        self.assertFalse(self.calls('worktree create'))

    def test_live_reports_delivery(self):
        self.seed()
        self.assertIn('作業場「書架の整理 · demo」配達済み', self.invoke('claude', LIVE='yes'))
        source = self.go.read_text(encoding='utf-8')
        self.go.write_text(source.replace('DELIVERY_WAIT = 10', 'DELIVERY_WAIT = 0'), encoding='utf-8')
        out = self.invoke('claude', query=QUERY.format('claude') + '。', LIVE='yes', HELD='yes')
        self.assertIn('未配達', out)
        self.assertIn('書きかけの文がある', out)
        self.assertEqual(len(self.calls('orchestration send')), 2)

    @unittest.skipIf(WIN, 'Windowsは最上位でも端末で起動する')
    def test_launch_tells_listed_name(self):
        for target in ('demo', 'demo/Books'):
            p = subprocess.run([BASH, self.pj/'pj-orca.sh', target], env=self.env, capture_output=True, encoding='utf-8')
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertIn('作業場「書架の整理 · demo」で起動', p.stdout + p.stderr)

    def test_live_but_asking(self):
        # 本人の返事を待っている会話に割り込まない。どちらの呼び名になるかはエージェントで違う
        self.seed()
        for state in ('blocked', 'waiting'):
            self.invoke('claude', LIVE='yes', STATE=state, success=False)
        self.assertFalse(self.calls('orchestration send') + self.calls('worktree create'))

    def test_other_and_new(self):
        self.seed()
        for a in AGENTS:
            self.assertIn('新規',self.invoke(a,'--new'))
            self.assertIn('新規',self.invoke(a,query=QUERY.format(a).replace(TASK,'備品の棚卸表を作成')))

    def test_concurrent(self):
        for n,a in enumerate(AGENTS,1):
            ps = [subprocess.Popen([sys.executable,self.go,'go','--request-id',a,QUERY.format(a)],
                    env=dict(self.env,PROVIDER=a),stdout=subprocess.PIPE,stderr=subprocess.PIPE) for _ in range(3)]
            for p in ps:
                out,err = p.communicate()
                self.assertEqual(p.returncode,0,err)
            self.assertEqual(len(self.calls('worktree create')),n)

    def test_correction_races_receiver(self):
        for n,a in enumerate(AGENTS,1):
            q = QUERY.format(a)
            self.invoke(a,'--to','demo/general',success=False)
            cmds = [[sys.executable,self.go,'go','--request-id',a,'--agent',a,'--to','demo/Books',q],
                    [BASH,self.pj/'pj-go.sh',q]]
            procs = [subprocess.Popen(cmd,env=dict(self.env,PROVIDER=a),stdout=subprocess.PIPE,
                                      stderr=subprocess.PIPE) for cmd in cmds]
            for proc in procs:
                _,err = proc.communicate()
                self.assertEqual(proc.returncode,0,err)
            self.invoke(a,query='（振り分け済み：demo/general）'+q,success=False)
            self.invoke(a,query=q+'（振り分け：「原文」）',success=False)
            self.assertEqual(len(self.calls('worktree create')),n)
            self.assertEqual(len(self.calls('terminal create')),n)

    def test_receiver_without_agent_flag(self):
        q = 'Booksのセッションを起動して。' + TASK
        self.invoke('codex','--agent','codex','--request-id','one',query=q)
        self.assertIn('受付済み demo/Books codex',self.invoke('claude',query=q))
        self.assertEqual(len(self.calls('worktree create')),1)

    def test_short_and_new(self):
        for a in AGENTS:
            self.assertIn('新規', self.invoke(a,query=f'Booksのセッションを{a}で新しく起動して。確認'))
        prompts = list(self.base.glob('pj-orca-prompt-*'))
        self.assertEqual(len(prompts),3)
        for p in prompts:
            self.assertEqual(p.read_text().splitlines()[1:],['確認'])

    def test_sibling_history(self):
        self.seed()
        with closing(sqlite3.connect(self.base / '.codex/state_5.sqlite')) as c, c:
            c.execute("insert into threads values('dddd',?,?,'',?,'cli',0)",
                      (time.time(),str(self.root/'general'),TASK))
        self.invoke('codex',LIVE='yes',success=False)
        self.assertFalse(self.calls('orchestration send'))
        self.assertFalse(self.calls('worktree create'))

    def test_agy_several_workspaces(self):
        # 作業場所が1つに決まらない会話が履歴にあっても、ほかの会話の続きも新規も止めない
        self.cwd = str(self.base / 'orca/workspaces/demo/closed/Books')
        self.seed()
        with closing(sqlite3.connect(self.base / '.gemini/antigravity-cli/conversation_summaries.db')) as c, c:
            for sid, dirs in (('eeee', [self.root, self.base / 'Projects/desk']), ('ffff', [])):
                c.execute("insert into conversation_summaries values(?,datetime('now'),?,'',?,0,'')",
                          (sid, json.dumps([d.as_uri() for d in dirs]), TASK))
        self.assertIn('再開 demo/Books agy cccc', self.invoke('agy', '--dry-run'))
        self.assertIn('新規', self.invoke('agy', '--dry-run', query=QUERY.format('agy').replace(TASK, '備品の棚卸表を作成')))

    def test_live_in_reopened_workspace(self):
        # 別の作業場で開き直した会話は、記録の最初のcwdと違う場所で動く。履歴と対応するので、別件は止めない
        self.cwd = str(self.base / 'orca/workspaces/demo/closed/Books')
        self.seed()
        other = QUERY.format('claude').replace(TASK, '備品の棚卸表を作成')
        self.invoke('claude', '--dry-run', query=other, LIVE='yes', success=False)
        here = dict(LIVE='yes', LIVE_CWD=str(self.root / 'Books'))
        self.assertIn('新規', self.invoke('claude', '--dry-run', query=other, **here))
        self.assertIn('再利用', self.invoke('claude', '--dry-run', **here))

    def test_failure(self):
        self.seed()
        for a in AGENTS:
            self.invoke(a,success=False,LIVE='unknown')
            self.invoke(a,success=False,LIVE='yes',FAIL='yes')
            self.assertIn('結果未確認',self.invoke(a,success=False))
        self.assertFalse(self.calls('worktree create'))
        self.assertEqual(len(self.calls('orchestration send')),3)

    def test_unsupported(self):
        self.seed()
        for a in AGENTS:
            self.invoke(a,UNSUPPORTED='yes',success=False)
        self.assertFalse(self.calls('worktree create'))

    def test_different_provider(self):
        self.seed()
        with closing(sqlite3.connect(self.base / '.codex/state_5.sqlite')) as c, c:
            c.execute("update threads set source='exec'")
        self.assertIn('新規',self.invoke('codex'))
        self.assertNotIn('resume',' '.join(self.calls('terminal create')[-1][1]))

    def test_pj_first(self):
        for n,a in enumerate(AGENTS,1):
            result = subprocess.run([BASH,self.pj/'pj-go.sh','--agent',a,'--request-id',str(n),
                                     QUERY.format(a)], env=dict(self.env,PROVIDER=a),
                                     capture_output=True,encoding='utf-8')
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertEqual(len(self.calls('terminal create')),n)
            self.assertIn(a,self.script_text(self.calls('terminal create')[-1][1]))

    def test_generic_launch(self):
        task = '図書室の蔵書を整理したいです。'
        query = task + '適切なcodexのセッションを立ち上げて。'
        for opts in [(), ('--to', 'demo/general'), ('--to', str(self.root / 'general'))]:
            result = self.invoke('codex', '--dry-run', '--agent', 'codex', *opts, query=query)
            self.assertIn('新規 demo/general codex', result)
        self.assertFalse(self.calls('worktree create'))
        self.assertIn('新規 demo/general codex', self.invoke('codex', query=query))
        prompt = next(self.base.glob('pj-orca-prompt-*')).read_text()
        self.assertEqual(prompt.splitlines()[1:], [task])

    def test_invalid_destination(self):
        for target, query in [(self.base / 'demo/general', '図書室'),
                              (self.root / 'general', 'Booksのセッションを開いて'),
                              ('demo/general', '未登録案件のセッションを開いて'),
                              ('demo/missing', '整理'), (None, '候補不明')]:
            opts = ['--to', str(target)] if target else []
            result = subprocess.run([sys.executable, self.go, 'go', '--dry-run', *opts, query],
                                    env=self.env, capture_output=True, encoding='utf-8')
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stderr.count('次に、'), 1, result.stderr)

    def test_stop(self):
        for a in AGENTS:
            self.invoke(a,'--to','demo/general',success=False)
            self.invoke(a,'--agent',a,'--to','desk',query='update',LIVE='desk',success=False)
            self.invoke(a,'--dry-run')
        self.assertFalse(self.calls('worktree create'))
        with closing(sqlite3.connect(self.base / '.local/state/pj/dispatch.sqlite')) as db:
            self.assertEqual(db.execute('select count(*) from receipts').fetchone()[0],0)

if __name__ == '__main__':
    unittest.main()
