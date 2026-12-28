#!/usr/bin/env python3
"""pjの共通受付。起動と再開はpj-orca.sh、個別環境の処理は呼び出し元が持つ。"""
import argparse
from contextlib import closing
from datetime import datetime, timedelta, timezone
import glob
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import tomllib
from urllib.parse import unquote, urlparse

WIN = os.name == 'nt'
HOME = Path.home().as_posix()
PROJECTS = HOME + '/Projects'
ORCA_WS = HOME + '/orca/workspaces/'
PJ_DIR = Path(__file__).resolve().parent.as_posix()
PJ_ORCA = PJ_DIR + '/pj-orca.sh'
JST = timezone(timedelta(hours=9))
DELIVERY_WAIT = 10  # 伝言が相手の端末に出るのを待つ秒数


def norm(path):
    path = str(path).replace(chr(92), '/').rstrip('/')
    if WIN:
        if re.match('^/[a-zA-Z]:/', path):
            path = path[1:]
        if re.match('^/[a-zA-Z]/', path):
            path = path[1].upper() + ':' + path[2:]
        if path[:len(HOME)].casefold() == HOME.casefold():
            path = HOME + path[len(HOME):]
    return path


def bash():
    if WIN:
        git = shutil.which('git')
        if git:
            candidate = Path(git).parent.parent / 'bin/bash.exe'
            if candidate.is_file():
                return str(candidate)
        for folder in os.get_exec_path():
            candidate = Path(folder) / 'bash.exe'
            if candidate.is_file() and 'system32' not in str(candidate).lower():
                return str(candidate)
        sys.exit('Git Bashを確認できないため停止')
    return 'bash'


def orca_bin():
    if WIN:
        fallback = Path(os.environ.get('LOCALAPPDATA', HOME)) / 'Programs/orca/resources/bin/orca.exe'
        return shutil.which('orca') or str(fallback)
    return shutil.which('orca') or next((p for p in (f'{d}/Orca.app/Contents/Resources/bin/orca'
        for d in ('/Applications', f'{HOME}/Applications')) if os.access(p, os.X_OK)), 'orca')


def claude_homes():
    roots = [Path(HOME) / '.claude']
    if os.environ.get('CLAUDE_CONFIG_DIR'):
        roots.append(Path(os.environ['CLAUDE_CONFIG_DIR']))
    if WIN and os.environ.get('APPDATA'):
        roots.extend(Path(os.environ['APPDATA']).glob('orca/claude-profiles/*/home'))
    elif not WIN:
        # 動いている会話は起動したアカウントの設定からしか見えないので、別のアカウントの分も数える。
        roots.extend((Path(HOME) / 'Library/Application Support/orca/claude-profiles').glob('*/home'))
    return sorted({root.resolve() for root in roots if root.is_dir()})


def claude_live():
    """動いているClaudeの会話のIDと、いまの作業フォルダ（分からなければ空）。別の作業場で開き直した会話は、
    記録の最初のcwdと違う場所にいる。"""
    live = {}
    for home in claude_homes():
        proc = subprocess.run([shutil.which('claude'), 'agents', '--json'], capture_output=True,
                              encoding='utf-8', check=True, timeout=20,
                              env=dict(os.environ, CLAUDE_CONFIG_DIR=str(home)))
        live.update((x['sessionId'], norm(x.get('cwd') or '')) for x in json.loads(proc.stdout) if x.get('sessionId'))
    return live


def ts(s):
    return datetime.fromisoformat(s.replace('Z', '+00:00'))


INDEX = f'{HOME}/.cache/claude-sessions/index.json'
INDEX_VERSION = 1
_repos = None


def orca_repo(name):
    """Orca の作業場のフォルダ名（リポジトリ名）から元のリポジトリのパスを引く。Orca の登録を
    第一に使い、引けなければ ~/Projects の直下と1段下から同じ名前の git リポジトリを探す。"""
    global _repos
    if _repos is None:
        _repos = {}
        try:
            r = subprocess.run([orca_bin(), 'repo', 'list', '--json'], capture_output=True, encoding='utf-8', timeout=10)
            res = json.loads(r.stdout)['result']
            for x in (res.get('repos', []) if isinstance(res, dict) else res):
                _repos.setdefault(os.path.basename(norm(x['path'])), norm(x['path']))
                _repos.setdefault(x.get('displayName'), norm(x['path']))
        except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired):
            pass
    if name in _repos:
        return _repos[name]
    for c in [f'{PROJECTS}/{name}', *sorted(glob.glob(f'{PROJECTS}/*/{name}'))]:
        if os.path.isdir(f'{c}/.git'):
            return c
    return None


def project_of(cwd):
    """worktree の cwd を元のリポジトリの中のパスに戻す。Claude Code の worktree
    （<repo>/.claude/worktrees/<名前>/<サブ>）と Orca の作業場（<ORCA_WS>/<リポジトリ名>/<作業場名>/<サブ>）。"""
    cwd = norm(cwd)
    if '/.claude/worktrees/' in cwd:
        repo, rest = cwd.split('/.claude/worktrees/', 1)
        parts = rest.split('/', 1)
        cwd = repo + ('/' + parts[1] if len(parts) > 1 else '')
    elif cwd.startswith(ORCA_WS):
        parts = cwd[len(ORCA_WS):].split('/', 2)
        repo = orca_repo(parts[0]) if len(parts) >= 2 else None
        if repo:
            cwd = repo + ('/' + parts[2] if len(parts) > 2 else '')
    return cwd


def short(path):
    p = project_of(path)
    if p.startswith(PROJECTS + '/'):
        return p[len(PROJECTS) + 1:]
    return '~' + p[len(HOME):] if p.startswith(HOME) else p


def prompt_of(o):
    """人が打った依頼の文。メタ・コマンド・道具の結果・中断の印は除く。"""
    if o.get('type') != 'user' or o.get('isMeta'):
        return ''
    c = (o.get('message') or {}).get('content')
    if not isinstance(c, str):
        return ''
    c = c.strip()
    if not c or c.startswith('<') or c.startswith('[Request interrupted'):
        return ''
    # メール処理の長い定型文は件名と差出人だけで照合する。

    if '\n## メール\n' in c:
        m = re.search(r'^- 件名：(.*)$', c, re.M)
        f = re.search(r'^- 差出人："?([^"<]*)', c, re.M)
        if m:
            return f'メール：{m.group(1).strip()}' + (f'（{f.group(1).strip()}）' if f and f.group(1).strip() else '')
    if c.startswith('続きを始める。このメールの件で、'):
        return ''
    return c


def scan(f):
    """1セッションの一覧用の要約。依頼の文が無い・人の会話でないものは None。
    応答の行は大きいので読まない（一覧は全件で約 1.5 秒）。"""
    s = {'id': os.path.basename(f)[:-6], 'file': f, 'mtime': os.path.getmtime(f), 'prompts': []}
    keys = (b'"type":"user"', b'"type":"ai-title"', b'"type":"custom-title"', b'"type":"agent-name"')
    with open(f, 'rb') as fh:
        for line in fh:
            if not any(k in line for k in keys):
                continue
            try:
                o = json.loads(line)
            except ValueError:
                continue
            t = o.get('type')
            if t == 'ai-title':
                s['ai'] = o.get('aiTitle')
            elif t == 'custom-title':
                s['custom'] = o.get('customTitle')
            elif t == 'agent-name':
                s['custom'] = s.get('custom') or o.get('agentName')
            elif t == 'user':
                # 記録が置かれるフォルダは起動したフォルダで決まる。途中の cd や worktree の片付けで
                # cwd は変わるので、最初の cwd を起動フォルダとする
                s.setdefault('cwd', o.get('cwd'))
                # SDK で始めた会話を resume.mjs で人が続けることがあるので、
                # 最初の行ではなく、人が打った行が1つでもあるかで決める
                if not (o.get('entrypoint') or '').startswith('sdk'):
                    s['human'] = True
                p = prompt_of(o)
                if p and o.get('timestamp'):
                    s['prompts'].append([ts(o['timestamp']).astimezone(JST).strftime('%m/%d %H:%M'), p])
    cwd = s.get('cwd') or ''
    # -p・SDK だけで終わった実行と、一時フォルダで動かした試しは resume の対象にしない
    if not s['prompts'] or not s.get('human') or (cwd.startswith(('/private/', '/tmp/', '/var/')) and not cwd.startswith(HOME + '/')):
        return None
    return s


def load_index():
    try:
        with open(INDEX, encoding='utf-8') as fh:
            d = json.load(fh)
        return d['files'] if d.get('version') == INDEX_VERSION else {}
    except (OSError, ValueError, KeyError):
        return {}


def save_index(files):
    os.makedirs(os.path.dirname(INDEX), exist_ok=True)
    tmp = f'{INDEX}.{os.getpid()}'
    with open(tmp, 'w', encoding='utf-8') as fh:
        json.dump({'version': INDEX_VERSION, 'files': files}, fh, ensure_ascii=False)
    os.replace(tmp, INDEX)


def recent(days):
    """直近 days 日に更新されたセッションの要約を新しい順に。要約は索引から引き、記録のファイルの
    更新時刻か大きさが変わったものだけを読み直す（scan）。索引の依頼の文は1件 1,000 字までに切る
    （使う側は 200〜500 字しか見ない）。"""
    lo = datetime.now().timestamp() - days * 86400
    idx = load_index()
    seen, out, changed = set(), [], False
    # アカウントごとの設定は同じ projects へのリンクを持つ。実体で1つにしないと、同じ会話が2件になり続きを選べない。
    for f in (str(p) for d in sorted({(h / 'projects').resolve() for h in claude_homes()}) for p in d.glob('*/*.jsonl')):
        seen.add(f)
        try:
            st = os.stat(f)
        except OSError:
            continue
        if st.st_mtime < lo:
            continue
        key = [st.st_mtime, st.st_size]
        hit = idx.get(f)
        if hit and hit[0] == key:
            s = hit[1]
        else:
            s = scan(f)
            if s:
                s['prompts'] = [[t, p[:1000]] for t, p in s['prompts']]
            idx[f] = [key, s]
            changed = True
        if s:
            out.append(s)
    gone = [f for f in idx if f not in seen]
    for f in gone:
        del idx[f]
    if changed or gone:
        try:
            save_index(idx)
        except OSError:
            pass  # 索引は速くするためだけのもの。書けなくても結果は変わらない
    return sorted(out, key=lambda s: -s['mtime'])


HIRAGANA_ONLY = re.compile(r'[\u3041-\u309f]+')


def ngram_scores(query, rs):
    """rows の行ごとに、依頼の文と（題名・依頼の文）の文字 N-gram の類似度を返す（find と同じ測り方）。"""
    import importlib.util
    spec = importlib.util.spec_from_file_location('pj_ngram', f'{PJ_DIR}/pj-ngram.py')
    ng = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ng)
    docs = [(r, ng.grams(f'{r[4]} {r[5]}')) for r in rs]
    # 履歴が1件でも重みが0にならないよう空の文書を加える。
    idf, unseen = ng.build_idf([(r[0], g) for r, g in docs] + [(None, set())])
    # ひらがなだけの2文字（「ない」「って」「てい」）は用件を表さず、長い会話ほど偶然含むので除く。
    # 除かないと、関係の無い長い会話が「続き」に選ばれた（2026-11-22）
    q = {t for t in ng.grams(query) if not HIRAGANA_ONLY.fullmatch(t)}
    total = sum(idf.get(t, unseen) for t in q) or 1.0
    return {r[0]: sum(idf.get(t, unseen) for t in q & g) / total for r, g in docs}


_router = None


def router():
    """pj のルーター（pj-router.py）をこのプロセスに読み込む。行き先の判定と、名前を除いた依頼の中身を使う。"""
    global _router
    if _router is None:
        import importlib.util
        spec = importlib.util.spec_from_file_location('pj_router', f'{PJ_DIR}/pj-router.py')
        _router = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(_router)
    return _router


def dispatch_ready():
    return hasattr(router(), 'GENERIC_LAUNCH')


def known_paths(entries=None):
    if entries is None:
        entries = router().pj_recommend.load_or_build()
    return {e['path'] for e in entries}


def route(query):
    """pj と同じ判定で (relpath, 候補の一覧) を返す。決まらなければ relpath は None。"""
    kind, payload = router().route(query)
    if kind == 'DIRECT':
        return payload, []
    if kind == 'CANDIDATES':
        return None, [p for p, _ in payload[:5]]
    return None, []


def topic_of(query, rel):
    """依頼の文から行き先の名前（パスの各段と別名）と「開いて」などの決まり文句を除いた中身。
    除き方は pj-router.py の request_text と同じ。名前はそのプロジェクトのどのセッションにも
    一致して、続きを選ぶ手がかりにならないので除く。"""
    r = router()
    names = [r.normalize(x) for x in rel.split('/')]
    for e in r.pj_recommend.load_or_build():
        if e['path'] == rel:
            names += [r.normalize(a) for a in (e.get('aliases') or [])]
    rest = r.match_text(query)
    for n in sorted(filter(None, names), key=len, reverse=True):
        rest = rest.replace(n, ' ')
    return r.FILLER_RE.sub(' ', rest).strip()


RECENT_DAYS = 30


def recent_only(rs):
    cut = datetime.now(JST) - timedelta(days=RECENT_DAYS)
    return [r for r in rs if r[1] >= cut]


NEW_RE = re.compile(r'別件|新しく|新規(?:で|に|の|$|[ 、。])|(?:新しい|新規)(?:作業場|セッション|会話)')
CONT_RE = re.compile(r'続き|続けて|続ける|再開|前回|この前')


def choose(query, rel, mine):
    """同じ案件の候補に対して、用件の一致が明確な場合だけ履歴を選ぶ。"""
    if NEW_RE.search(query) or not mine:
        return None
    topic = CONT_RE.sub('', topic_of(query, rel)).strip()
    if len(topic) < 2:
        return None
    scores = ngram_scores(topic, mine)
    ranked = sorted(recent_only(mine), key=lambda r: (-scores[r[0]], -r[1].timestamp()))
    if not ranked or scores[ranked[0][0]] < 0.5:
        return None
    if len(ranked) > 1 and scores[ranked[0][0]] - scores[ranked[1][0]] < 0.15:
        sys.exit('類似する会話が複数あるため追加起動しない')
    return ranked[0]


CODEX_RE = re.compile(r'codex[\s(（]*([a-z]+)?(?:\s*/\s*([a-z]+))?[\s)）]*で', re.I)
CODEX_EFFORTS = {'none', 'minimal', 'low', 'medium', 'high', 'xhigh', 'max', 'ultra'}


def codex_of(query, agent):
    """codex で開くなら (系統名, effort)、claude なら None。指定の無い方は None（codex の既定）。--agent が依頼の文より優先する。"""
    m = CODEX_RE.search(query)
    if agent not in (None, 'codex') or (agent != 'codex' and not m):
        return None
    family = effort = None
    for g in (m.groups() if m else ()):
        if g:
            if g.lower() in CODEX_EFFORTS:
                effort = g.lower()
            else:
                family = g.lower()
    return family, effort


def orca_json(*a):
    try:
        r = subprocess.run([orca_bin(), *a, '--json'], capture_output=True, encoding='utf-8', timeout=20)
        if r.returncode:
            return {}
        result = json.loads(r.stdout).get('result') or {}
        return {} if result.get('truncated') else result
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return {}


def orca_ok():
    return subprocess.run([bash(), PJ_ORCA, '--check'], capture_output=True).returncode == 0


def codex_sqlite_home():
    """Codexと同じ順で状態DBの置き場を決める：config.tomlのsqlite_home、CODEX_SQLITE_HOME、CODEX_HOMEの順。
    Orcaはアカウントごとにhomeを差し替え、sqlite_homeで共有の置き場を指すので、homeだけを見ると外れる。"""
    home = Path(os.environ.get('CODEX_HOME') or f'{HOME}/.codex').expanduser()
    try:
        with open(home / 'config.toml', 'rb') as f:
            configured = tomllib.load(f).get('sqlite_home')
    except FileNotFoundError:
        configured = None
    except (OSError, tomllib.TOMLDecodeError) as exc:
        sys.exit(f'codex の設定を読めないため停止：{home / "config.toml"}（{type(exc).__name__}）')
    chosen = configured or os.environ.get('CODEX_SQLITE_HOME')
    return home / Path(chosen).expanduser() if chosen else home


def history(agent, days):
    """選んだCLIの対話履歴だけを読む。IDと起動場所を保ったままchooseの行形式に合わせる。"""
    if agent == 'claude':
        for s in recent(days):
            yield s['id'], s['mtime'], s.get('cwd') or HOME, s.get('ai', ''), ' '.join(p for _, p in s['prompts'])
        return
    if agent == 'codex':
        db = codex_sqlite_home() / 'state_5.sqlite'
        sql = """select id, updated_at, cwd, title, first_user_message from threads
                 where source='cli' and archived=0 and updated_at>=?"""
    else:
        db = Path(HOME) / '.gemini/antigravity-cli/conversation_summaries.db'
        sql = """select conversation_id, cast(strftime('%s',last_modified_time) as integer),
                 workspace_uris, title, preview from conversation_summaries
                 where nesting_depth=0 and parent_conversation_id=''"""
    if not db.exists():
        sys.exit(f'{agent} の履歴DBを確認できないため停止：{db}')
    with closing(sqlite3.connect(db.as_uri() + '?mode=ro', uri=True)) as conn:
        cutoff = time.time() - days * 86400
        for sid, stamp, cwd, title, msg in conn.execute(sql, (cutoff,) if agent == 'codex' else ()):
            if agent == 'agy':
                if not stamp:
                    sys.exit('agyの更新日時を解釈できないため停止')
                if stamp < cutoff:
                    continue
                uris = json.loads(cwd) if cwd.startswith('[') else [cwd]
                if len(uris) != 1:
                    # 作業場所が複数か無い会話は、どの案件の続きか決められない。候補から外し、ほかの依頼は止めない。
                    continue
                if not (uris[0].startswith('file://') or os.path.isabs(uris[0])):
                    sys.exit('agyの作業場所を特定できないため停止')
                cwd = unquote(urlparse(uris[0]).path) if uris[0].startswith('file://') else uris[0]
            yield sid, stamp, cwd, title, msg


def snapshot(agent):
    """作業場と端末の両方で稼働を確認。識別が不完全なものも消さずに残す。"""
    ws = orca_json('worktree', 'ps').get('worktrees')
    ts = orca_json('terminal', 'list').get('terminals')
    if ws is None or ts is None:
        sys.exit('Orcaの稼働状態を確認できないため停止')
    names = {agent, 'antigravity' if agent == 'agy' else agent}
    terms = {t['handle']: t for t in ts}
    result = []
    seen = set()
    for w in ws:
        w['path'] = norm(w['path'])
        for a in w.get('agents', []):
            handle = a.get('address')
            t = terms.get(handle, {})
            if a.get('agentType') not in names or a.get('hasLivePty') is False:
                continue
            seen.add(handle)
            valid = (t.get('connected') and t.get('writable') and t.get('agentIdentity') in names
                     and norm(t.get('worktreePath')) == w['path'])
            result.append((w['path'], handle if valid else None, a))
    for h, t in terms.items():
        if h not in seen and t.get('agentIdentity') in names and t.get('connected'):
            result.append((norm(t['worktreePath']), None, {}))
    return result


def sessions(agent, days, rel):
    paths = known_paths()
    mine = []
    dirs = {}
    for sid, stamp, cwd, title, msg in history(agent, days):
        cwd = norm(cwd)
        path = short(cwd)
        # 子案件は親の候補に混ぜない。案件配下で起動した場合は最長の登録先。
        while path and path not in paths:
            path = path.rpartition('/')[0]
        dirs[sid] = cwd
        if not path or (rel and path != rel):
            continue
        mine.append((sid, datetime.fromtimestamp(stamp, JST), False, path, title or '', msg or ''))
    return sorted(mine, key=lambda r: -r[1].timestamp()), dirs


def destination(row, dirs, active, agent):
    sid = row[0]
    cwd = dirs[sid]
    hits = [(root, h, a) for root, h, a in active if cwd == root or cwd.startswith(root + '/')]
    if agent == 'claude':
        running = claude_live()
        if sid in running and not hits:
            sys.exit('ClaudeがOrca外で稼働中。追加起動しない')
    if not hits:
        if agent != 'claude' and not cwd.startswith(ORCA_WS) and os.path.isdir(cwd):
            # Orca外の端末を履歴DBだけで終了済みと取り違えない。
            if WIN:
                proc = subprocess.run(['tasklist.exe', '/FO', 'CSV', '/NH'], capture_output=True, check=True)
                possible = any(name in proc.stdout.lower() for name in
                               ([b'codex.exe', b'node.exe'] if agent == 'codex' else [b'agy.exe', b'antigravity.exe']))
            else:
                possible = subprocess.run(['pgrep', '-x', agent], capture_output=True).returncode != 1
            if possible:
                sys.exit('Orca外の同一CLIの終了を確認できないため停止')
        return None
    if len(hits) != 1 or not hits[0][1]:
        sys.exit('稼働中の宛先が一意に確認できないため停止')
    root, handle, info = hits[0]
    if agent == 'claude' and sid not in running:
        sys.exit('同じ作業場のClaudeと履歴IDが一致しないため停止')
    if agent != 'claude':
        siblings = [k for k, d in dirs.items() if d == root or d.startswith(root + '/')]
        if len(siblings) != 1:
            sys.exit('同じ作業場に複数の履歴があり稼働中のIDを特定できないため停止')
    if info.get('state') in ('blocked', 'waiting') or handle == os.environ.get('ORCA_TERMINAL_HANDLE'):
        sys.exit('確認待ちまたは自分自身のため追加送信しない')
    return handle


def shown_name(handle):
    """端末のある作業場が一覧に出ている名前。人への案内はフォルダ名でなくこれを使う。"""
    path = next((norm(t['worktreePath']) for t in orca_json('terminal', 'list').get('terminals') or []
                 if t.get('handle') == handle), '')
    return next((w['displayName'] for w in orca_json('worktree', 'list').get('worktrees') or []
                 if w.get('displayName') and norm(w['path']) == path), os.path.basename(path) or handle)


def undelivered(handle, receipt):
    """Orcaは伝言を預かっても、相手の入力欄に書きかけの文があるときなどは端末に出さずに待たせる。
    届いたかを確かめ、届いていなければ理由を返す。"""
    try:
        sent = json.loads(receipt).get('result') or {}
    except ValueError:
        sent = {}
    mid = sent.get('messageId')
    if not mid:
        return '送信の控えを読めず、届いたか確認できない'
    until = time.time() + DELIVERY_WAIT
    while True:
        rows = orca_json('orchestration', 'inbox', '--terminal', handle, '--limit', '20', '--full').get('messages')
        if any(m.get('id') == mid and (m.get('delivered_at') or m.get('read')) for m in rows or []):
            return ''
        if time.time() > until:
            if rows is None:
                return '受信箱を読めず、届いたか確認できない'
            return ' '.join(map(str, sent.get('warnings') or [])) or '相手が作業中か、Orcaが理由を返していない'
        time.sleep(0.5)


def deliver(handle, text):
    held = ''
    if text:
        r = subprocess.run([orca_bin(), 'orchestration', 'send', '--to', handle, '--type', 'handoff',
                            '--subject', '同じ案件の追加依頼', '--body-file', '-', '--json'],
                           input=text, encoding='utf-8', check=True, stdout=subprocess.PIPE)
        held = undelivered(handle, r.stdout)
    subprocess.run([orca_bin(), 'terminal', 'switch', '--terminal', handle], capture_output=True)
    state = ('未配達（伝言は預けてあるので送り直さない）：' + held if held else '配達済み') if text else ''
    print(f'作業場「{shown_name(handle)}」{state}')


def launch(agent, rel, sid, cwd, text, options):
    cmd = [bash(), PJ_ORCA, '--agent', agent]
    if sid:
        cmd += ['--resume', sid, '--dir', cwd if os.path.isdir(cwd) else project_of(cwd)]
    else:
        cmd.append(rel)
        for key, value in zip(('--model', '--effort', '--agent-home'), options):
            if value:
                cmd += [key, value]
    if text:
        fd, path = tempfile.mkstemp(prefix='pj-request.')
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            f.write(text)
        cmd += ['--prompt-file', norm(path)]
    subprocess.run(cmd, check=True)


def dispatch(args, query, rel, agent, text, reserve, policy):
    fresh = args.new or NEW_RE.search(query)
    if not shutil.which(agent):
        sys.exit(f'{agent}が未導入のため停止')
    active = snapshot(agent)
    if not fresh and policy.reuse(args, rel, agent, text, active, reserve):
        return
    pick = None
    if not fresh and policy.use_history(rel):
        mine, dirs = sessions(agent, args.days, rel)
        if args.latest:
            if not mine:
                sys.exit('継続できる履歴がないため停止')
            pick = mine[0]
        else:
            pick = choose(text.partition(chr(10))[2] or query, rel, mine)
        if not pick and (CONT_RE.search(query) or not text):
            if len(mine) == 1 and (not text or not CONT_RE.sub('', topic_of(text.partition(chr(10))[2], rel)).strip()):
                pick = mine[0]
            elif mine or CONT_RE.search(query):
                sys.exit('続きの会話を特定できないため停止')
        # 開き直した会話は、いまいる作業場でも履歴と対応させる。履歴に無い会話は足さず、下で止める。
        places = {k: v for k, v in claude_live().items() if v and k in dirs} if agent == 'claude' and active else {}
        if not pick:
            for root, handle, info in active:
                prompt = info.get('prompt') or ''
                if text and prompt.strip() == text.strip():
                    if not handle:
                        sys.exit('起動中の宛先が未確定のため停止')
                    print('受付済み', rel, agent, handle)
                    return
                if (short(root) == rel or rel.startswith(short(root) + '/')) and not any(
                        d == root or d.startswith(root + '/') for d in (*dirs.values(), *places.values())):
                    sys.exit('稼働中の作業場に対応する履歴が未確定のため停止')
    handle = destination(pick, {**dirs, **places}, active, agent) if pick else None
    sid = pick[0] if pick else None
    options = () if sid else policy.launch_options(args, rel, agent, query)
    print('再利用' if handle else '再開' if sid else '新規', rel, agent, handle or sid or '',
          *(v for v in options[:2] if v), flush=True)
    if args.dry_run:
        return
    if not orca_ok():
        sys.exit('Orcaを利用できないため停止')
    if not handle and (sid or agent == 'agy'):
        probe = [shutil.which(agent)] + (['resume'] if agent == 'codex' else []) + ['--help']
        help_text = subprocess.run(probe, check=True, encoding='utf-8', errors='replace', capture_output=True,
                                   timeout=15)
        needed = {'claude': ['--resume'], 'codex': ['SESSION_ID', '--cd'], 'agy': ['--conversation', '--prompt-interactive']}
        if not all(flag in help_text.stdout + help_text.stderr for flag in needed[agent]):
            sys.exit(f'{agent}の起動オプションを確認できないため停止')
    reserve()
    if handle:
        deliver(handle, text)
    else:
        launch(agent, rel, sid, dirs[sid] if sid else None, text, options)


class Policy:
    def select_agent(self, args, rel, query, text, requested):
        return requested or 'claude'

    def launch_options(self, args, rel, agent, query):
        if agent != 'codex':
            return ()
        family, effort = codex_of(query, agent)
        return (self.model(family) if family else None, effort)

    def fixed_target(self, query):
        return None

    def prepare(self, args, rel, query):
        pass

    def model(self, name):
        return name

    def use_history(self, rel):
        return True

    def reuse(self, args, rel, agent, text, active, reserve):
        return False


def go(args, policy=None):
    policy = policy or Policy()
    if args.stdin and args.query:
        sys.exit('原文は標準入力か引数の片方だけに指定する')
    query = (sys.stdin.buffer.read().decode('utf-8') if args.stdin else ' '.join(args.query)).strip()
    if not dispatch_ready():
        sys.exit('pjの共通受付が未反映のため起動を停止')
    if not query or any(mark in query for mark in ('（振り分け済み：', '（振り分け：「')):
        sys.exit('空または受付済みの起動依頼')
    r = router()
    suffix = r.GENERIC_LAUNCH.search(query)
    prefix = re.search(r.PROVIDER, query, re.I)
    provider = (suffix and suffix['cli']) or (prefix and prefix[0])
    agent = args.agent or ('agy' if provider and provider.lower().startswith(('agy', 'antigravity'))
                           else 'codex' if provider and provider.lower().startswith('codex') else 'claude')
    entries = r.pj_recommend.load_or_build()
    paths = known_paths(entries)
    explicit = r.explicit_targets(query, entries)
    if args.to:
        target = Path(norm(args.to))
        if target.is_absolute() and target.is_relative_to(PROJECTS):
            target = target.relative_to(PROJECTS)
        rel = target.as_posix()
        if rel not in paths:
            sys.exit('--toが未登録です' + chr(10) + '次に、pjの索引でAGENTS.mdのあるProjects配下の相対パスを確認してください')
        if explicit and rel not in explicit:
            sys.exit('--toが原文の明示先と矛盾します' + chr(10) + '次に、--toと原文の行き先を照合してください ' + ', '.join(explicit))
    elif len(explicit) == 1:
        rel = explicit[0]
    elif not explicit and (fixed := policy.fixed_target(r.match_text(query))):
        rel, args.new = fixed, True
    else:
        rel, cands = route(query)
        if not rel:
            print('決まらない')
            for p in explicit or cands:
                print('候補のプロジェクト', p)
            print('次に、pjの索引で行き先を確認し、--to <Projectsからの相対パス> --dry-runで検証してください', file=sys.stderr)
            sys.exit(2)
    if rel not in paths or not (Path(PROJECTS) / rel).is_dir():
        sys.exit('行き先が未登録または存在しないため停止')
    policy.prepare(args, rel, query)
    body = Path(args.prompt_file).read_text(encoding='utf-8-sig') if args.prompt_file else None
    text = r.request_text(query, rel, body)
    requested = agent if args.agent or provider else None
    agent = policy.select_agent(args, rel, query, text, requested)
    if args.dry_run:
        return dispatch(args, query, rel, agent, text, None, policy)
    # 同じ受付の別経路も直列化。送信前に記録し、結果不明のまま再送しない。
    state = Path(HOME) / '.local/state/pj'
    state.mkdir(mode=0o700, parents=True, exist_ok=True)
    # 受付IDの無いpjから原文が再度来ても、同じ受付の短期記録に当てる。
    def digest(fields):
        return hashlib.sha256(json.dumps(fields).encode()).hexdigest()

    key = digest(['query', r.normalize(query), bool(args.new or NEW_RE.search(query)), args.latest,
                  [requested, body] if query == rel else None])
    rid = digest(['id', args.request_id]) if args.request_id else key
    # 排他用の接続を分け、受付記録を確定してから起動する。異常終了時もOSが解放する。
    with closing(sqlite3.connect(state / 'dispatch-lock.sqlite', timeout=120)) as lock, closing(
            sqlite3.connect(state / 'dispatch.sqlite')) as db:
        lock.execute('begin immediate')
        db.execute('create table if not exists receipts (id text primary key, until real, status text)')
        db.execute('delete from receipts where until < ?', (time.time(),))
        previous = db.execute('select status from receipts where id in (?,?) order by until desc',
                              (rid, key if not args.request_id or not args.new else rid)).fetchone()
        db.commit()
        if previous:
            if args.request_id and not db.execute('select 1 from receipts where id=?', (rid,)).fetchone():
                db.execute('insert into receipts values(?,?,?)', (rid, time.time() + 30 * 86400, previous[0]))
                db.commit()
            print(previous[0])
            if previous[0].startswith('結果未確認'):
                sys.exit(1)
            return

        def reserve():
            for k, duration in {rid: 30 * 86400, key: 300}.items():
                db.execute('insert or replace into receipts values(?,?,?)',
                           (k, time.time() + duration, f'結果未確認 {rel} {agent}。再送停止'))
            db.commit()

        dispatch(args, query, rel, agent, text, reserve, policy)
        db.execute('update receipts set status=? where id in (?,?)', (f'受付済み {rel} {agent}', key, rid))
        db.commit()


def add_go(sub):
    gg = sub.add_parser('go')
    gg.add_argument('--days', type=int, default=90)
    gg.add_argument('--new', action='store_true')
    gg.add_argument('--to', help='登録済みのProjects配下の相対パスまたは絶対パス')
    gg.add_argument('--dry-run', action='store_true')
    gg.add_argument('--agent', choices=['claude', 'codex', 'agy'])
    gg.add_argument('--request-id')
    gg.add_argument('--prompt-file')
    gg.add_argument('--latest', action='store_true')
    gg.add_argument('--stdin', action='store_true')
    gg.add_argument('query', nargs='*')


def run(args, policy=None):
    try:
        go(args, policy)
    except SystemExit as exc:
        if not exc.code or exc.code == 2 or '次に、' in str(exc.code):
            raise
        hint = '次に、Orcaの作業場と受付状況を確認し、未送信の場合だけ原因を解消して--dry-runで検証してください'
        if isinstance(exc.code, str):
            sys.exit(exc.code + chr(10) + hint)
        print(hint, file=sys.stderr)
        raise
    except (sqlite3.Error, subprocess.SubprocessError, OSError, ValueError, KeyError) as exc:
        sys.exit(f'受付を停止（{type(exc).__name__}）' + chr(10) + '次に、再送せずOrcaの作業場と受付状況を確認してください')


if __name__ == '__main__':
    if WIN:
        for stream in (sys.stdout, sys.stderr):
            stream.reconfigure(encoding='utf-8', newline=chr(10))
    parser = argparse.ArgumentParser()
    add_go(parser.add_subparsers(required=True))
    run(parser.parse_args())
