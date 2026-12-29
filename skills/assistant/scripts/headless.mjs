#!/usr/bin/env node
/**
 * 無人の入口。定期実行（launchd など）から朝の一式（init）を走らせ、その日の init が全部終わったかを確かめる。
 *
 *   node <エンジン>/scripts/headless.mjs init [--dry-run]   # インスタンスのフォルダで実行する。定期実行が呼ぶ
 *   node <エンジン>/scripts/headless.mjs update [--dry-run] # 当日の無人init完了後。朝の工程と完了記録には触れない
 *   node <エンジン>/scripts/headless.mjs status             # ロックと今日の進み具合。init・update の手順が最初に流す
 *   node <エンジン>/scripts/headless.mjs sync [--dry-run]   # インスタンスと台帳のリポジトリを追随する。update の手順が流す
 *
 * init の順。today.md を書く手順はふだんの「init」と同じ1本で、入口が持つのは排他・同期・起動・確かめ・記録だけ。
 *   1. ロックを取る（data/headless.lock。mkdir で取り、PID と開始時刻を書く。PID が終わっていれば古いロックとして外す）
 *   2. 今日の完了の記録（data/steps.json の init。lib/steps.mjs）があれば、何もせず 0 で終わる
 *   3. インスタンスと台帳のリポジトリを fetch し、fast-forward で追随する（sync。止まる条件は syncRepos の冒頭）。
 *      止まるのはインスタンスの問題だけ。台帳のリポジトリは追随できなくても止めず、作業コピーのまま読んで報告に書く
 *   4. Apple Notes の取り込み（features.appleNotes の Mac）を、claude を起こす前に notes-to-doc.mjs --apply で済ませる。
 *      冷えた Notes の最初の検索は1分を超え、開始時のフックの打ち切りに収まらないため、ここで長く待つ（NOTES_TIMEOUT）。
 *      失敗しても init は続ける（Notes は次の回に残る）が、完了の確かめで落ちる
 *   5. claude -p で init を走らせる。無人の印は環境変数 ASSISTANT_HEADLESS（値はこのロックの id）。
 *      道具は allowedTools() に列挙したものだけで、dontAsk により列挙に無いものは聞かずに拒まれる
 *   6. 確かめる：today.md が今日の日付で origin にあり（push 済み）、check-today.mjs・check-names.mjs を通り、
 *      Notes の取り込みと後半の工程（記録用の文書へ移す・締切のタスク・2w）の今日の控えがある。通ったときだけ今日の完了を記録する
 *   7. ロックを外す
 * update は、書き換える前の一覧の一式を data/held/ に写し、通らなければ元に戻す（lib/held.mjs）。
 * 打ち切りは timeoutMinutes（設定の headless）。claude を自分のプロセスグループで起動し、打ち切りと、入口が止められたときは
 * グループごと止めてからロックを外す。
 * commit・push はしない（init の手順だけが持つ。担い手を2つにしない）。途中で止まった日は、次に呼ばれたときに init を
 * 最初から流し直す。手順は、origin に今日の today.md があれば作り直さずに後半へ進み、後半の各スクリプトは何度流しても
 * 同じ結果になる（docs/daily-and-update.md「7. 無人の入口」）。
 *
 * 終了コード：0 今日の init が全部終わった（すでに終わっていた日を含む）／1 失敗／2 使い方の誤り／3 別の入口が走っている。
 * status は 0（進めてよい）か 3（別の入口が走っている）、sync は 0（追随した）・1（止まった）・3。
 * --dry-run は claude を呼ばない。ロックを取らず、merge も記録もせず、ロック・同期（fetch は行う）・Notes の読み取り
 * （書き込まない）・完了の判定・組み立てたコマンドを表示する。
 */
import { spawn, spawnSync, execFile } from 'child_process';
import { closeSync, existsSync, lstatSync, mkdirSync, openSync, readFileSync, renameSync, rmSync, statSync, writeFileSync } from 'fs';
import { hostname, tmpdir } from 'os';
import { dirname, join } from 'path';
import { fileURLToPath } from 'url';
import { promisify } from 'util';
import { instance, HOME, PROJECTS } from './lib/instance.mjs';
import { ledgerPaths } from './ledgers.mjs';
import { markStep, stepsOn, localYmd } from './lib/steps.mjs';
import { checkedSource, viewFile, viewName } from './lib/today-actions.mjs';
import { hold, release } from './lib/held.mjs';
import { board } from './lib/decisions.mjs';

const HERE = dirname(fileURLToPath(import.meta.url));
const ENGINE = dirname(HERE);
const DOC = join(ENGINE, 'docs', 'daily-and-update.md');
const execFileP = promisify(execFile);

// 無人の init に許す道具。エンジンのスクリプトは名前で1つずつ挙げる。mail-autopilot.mjs（メールに触る）・dispatch.mjs
// （別の作業場を開く）・doc-remove.mjs と doc-migrate.mjs（使い手の承認を取ってから流す）・auth-google.mjs・new-instance.mjs は入れない
const SCRIPTS = ['collect', 'evidence', 'check-today', 'check-names', 'close-items', 'linkify-today', 'doc-done', 'doc-log', 'deadline-tasks', 'doc-2w', 'predictions'];
// Gmail の MCP サーバー（設定の headless.gmailMcp）から許す道具。読む・下書きを作るまでで、予約送信とアーカイブは許さない
const GMAIL_TOOLS = ['search_emails', 'read_email', 'list_drafts', 'create_draft'];
// Claude Code の組み込みの道具。Agent（旧名 Task）は Sonnet のサブエージェントに使う
const BUILTIN = ['Read', 'Glob', 'Grep', 'Edit', 'Write', 'Agent', 'Task', 'TodoWrite', 'ToolSearch'];
// 確かめる工程の控えの名前と、控えを書くスクリプト
const STEPS = { notes: 'notes-to-doc.mjs', log: 'doc-log.mjs', tasks: 'deadline-tasks.mjs', '2w': 'doc-2w.mjs' };
const NOTES_TIMEOUT = 300; // 秒。Notes の応答を待つ長さ（冷えた最初の検索に2026-11-29 は87秒）

const pad = (n) => String(n).padStart(2, '0');
const clock = (d = new Date()) => `${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
const say = (msg) => console.log(`[${clock()}] ${msg}`);
const sleepSync = (ms) => Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, ms);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
// Windows のパスは \ 区切りで、git が返すパスは / 区切りなので、区切りを / にそろえてから比べる
const fwd = (p) => p.replace(/\\/g, '/');
const tilde = (p) => (fwd(p).startsWith(`${fwd(HOME)}/`) ? `~${fwd(p).slice(fwd(HOME).length)}` : p);
const tail = (text, n = 15) => text.trim().split('\n').slice(-n).map((l) => `    ${l}`).join('\n');

const argv = process.argv.slice(2);
const checkLaunch = argv[0] === 'check-launch';
const SUB = argv[checkLaunch ? 1 : 0];
const DRY = argv.includes('--dry-run');
const updating = SUB === 'update';
if (checkLaunch ? argv.length !== 2 || !['init', 'update'].includes(SUB)
    : !['init', 'update', 'status', 'sync'].includes(SUB) || argv.slice(1).some(arg => arg !== '--dry-run')) {
  console.error('使い方: node headless.mjs init|update [--dry-run] | check-launch init|update | status | sync [--dry-run]');
  process.exit(2);
}
const INST = instance();
const CFG = INST.cfg;
const H = CFG.headless;

// ── git ─────────────────────────────────────────────────
const GIT_ENV = { ...process.env, GIT_TERMINAL_PROMPT: '0' }; // 資格情報を問う画面で無人の処理が止まらないように
const gitRaw = (cwd, ...args) => {
  const r = spawnSync('git', args, { cwd, encoding: 'utf8', env: GIT_ENV });
  return r.status === 0 ? r.stdout : null;
};
const git = (cwd, ...args) => gitRaw(cwd, ...args)?.trim() ?? null;
// パスの一覧は -z で読む。trim() は porcelain の1行目の先頭の空白（' M path'）を消して桁をずらし、引用符は日本語のパスを "\346..." に変えるため
const gitPathsZ = (cwd, ...args) => gitRaw(cwd, ...args, '-z')?.split('\0').filter(Boolean);
const dirtyPaths = (top) => {
  const recs = gitPathsZ(top, 'status', '--porcelain', '--untracked-files=no');
  if (!recs) return null;
  const out = [];
  for (let i = 0; i < recs.length; i++) {
    out.push(recs[i].slice(3));
    if (/[RC]/.test(recs[i].slice(0, 2))) out.push(recs[++i]); // 改名・複写は元のパスが次の項目に続く
  }
  return out;
};
const topCache = new Map();
const gitTop = (dir) => {
  if (!topCache.has(dir)) topCache.set(dir, git(dir, 'rev-parse', '--show-toplevel'));
  return topCache.get(dir);
};

// ── ロック ───────────────────────────────────────────────
const LOCK = INST.file('data', 'headless.lock');
const OWNER = join(LOCK, 'owner.json');
const alive = (pid) => {
  try { process.kill(pid, 0); return true; } catch (e) { return e.code === 'EPERM'; }
};
// 無い→null。owner.json が読めないのは mkdir と書き込みの間（作られて1分以内なら取り込み中とみなす）か、書く前に落ちたもの
function lockState() {
  if (!existsSync(LOCK)) return null;
  try {
    const o = JSON.parse(readFileSync(OWNER, 'utf8'));
    // 入口だけが強制終了されても、claude が残って書いている間は、終わったとみなさない
    return { ...o, live: alive(o.pid) || !!o.child && alive(o.child) };
  } catch {
    let age = Infinity;
    try { age = Date.now() - statSync(LOCK).mtimeMs; } catch {}
    return { pid: null, started: '不明', id: null, live: age < 60_000 };
  }
}
// 古いロックを外す。外す直前に読み直し、別の入口が取り直したものは外さない
function dropStale(seen) {
  const now = lockState();
  if (!now || now.live || now.id !== seen.id) return false;
  rmSync(LOCK, { recursive: true, force: true });
  return true;
}
function takeLock() {
  mkdirSync(dirname(LOCK), { recursive: true });
  for (let i = 0; i < 3; i++) {
    try {
      mkdirSync(LOCK);
    } catch (e) {
      if (e.code !== 'EEXIST') throw e;
      const s = lockState();
      if (!s || s.live) { if (s) return { held: s }; continue; }
      if (dropStale(s)) say(`古いロックを外した（PID ${s.pid ?? '不明'} は終わっている。${s.started} から）`);
      continue;
    }
    const owner = { task: SUB, pid: process.pid, started: `${localYmd()} ${clock()}`, host: hostname(), id: `${process.pid}-${Date.now()}` };
    writeFileSync(OWNER, JSON.stringify(owner));
    return owner;
  }
  return { held: lockState() ?? { pid: null, started: '不明' } };
}
function releaseLock(owner) {
  const s = lockState();
  if (s && s.id === owner.id) rmSync(LOCK, { recursive: true, force: true });
}
// このプロセスが、ロックを持つ入口から起動された claude の中で動いているか
const insideHolder = (s) => !!s?.id && process.env.ASSISTANT_HEADLESS === s.id;

// ── today.md ─────────────────────────────────────────────
// 見出しの日付の読み方は deadline-tasks.mjs と同じ
const dateOf = (text) => text?.match(/^# .*?(\d{4}-\d{2}-\d{2})/m)?.[1] ?? null;

/** { git, tracked, fetched, local, upstream, pushed }。today.md を git に入れるインスタンスでは origin の版を見る */
function todayState() {
  let localText = null;
  try { localText = readFileSync(viewFile(INST), 'utf8'); } catch {}
  const st = { git: !!gitTop(INST.dir), tracked: false, fetched: false, local: dateOf(localText), upstream: null, pushed: false };
  if (!CFG.features.todayFile || !st.git || git(INST.dir, 'ls-files', '--error-unmatch', 'today.md') === null) return st;
  st.tracked = true;
  st.fetched = git(INST.dir, 'fetch', '-q') !== null;
  const up = git(INST.dir, 'show', '@{u}:./today.md');
  st.upstream = dateOf(up);
  st.pushed = up !== null && localText !== null && up === localText.trim();
  return st;
}
const describeToday = (t) => (t.tracked
  ? `origin の today.md：${t.upstream ?? '読めない'}${t.fetched ? '' : '（fetch に失敗。前回 fetch した時点の版）'}・手元：${t.local ?? '無い'}${t.pushed ? '（同じ）' : '（origin と違う）'}`
  : `${viewName(INST)}：${t.local ?? '無い'}（git に入れていないので手元の版を見る）`);

// ── 同期 ─────────────────────────────────────────────────
// 台帳を探す範囲は collect.mjs と同じ（ledgers.mjs の ledgerPaths）
const ledgerRepos = () => [...new Set(ledgerPaths(CFG.ledgers.roots, CFG.ledgers.exclude).map((p) => gitTop(dirname(p))).filter(Boolean))];

async function pool(items, n, fn) {
  const out = new Array(items.length);
  let next = 0;
  await Promise.all(Array.from({ length: Math.min(n, items.length) }, async () => {
    while (next < items.length) { const k = next++; out[k] = await fn(items[k]); }
  }));
  return out;
}

/**
 * インスタンスと台帳のリポジトリを fetch し、fast-forward で追随する。返すのは { ok, lines, held }。
 * 追随できない条件：
 *   - fetch の失敗
 *   - 手元と origin の両方に相手に無い commit がある（分岐）
 *   - 手元の未コミットの変更と、取り込む変更が同じファイルに触れる
 *   - インスタンスのリポジトリに未コミットの変更か未 push の commit がある（ほかのセッションが書いている途中かもしれず、
 *     init が commit・push すると巻き込む）
 * インスタンスで当たれば止まり（ok: false）、どのリポジトリも merge しない。台帳のリポジトリで当たれば、そのリポジトリだけ
 * 追随せずに held へ入れ、作業コピーのまま読んで続ける。台帳1件の作業コピーの状態で朝の init が丸ごと止まっていたため
 * （2026-12-13・12-14 と2日続いた）。追随しなかった台帳への書き戻しは close-items.mjs が自分で見分けて保留する。
 * 台帳のリポジトリの、取り込む変更と重ならない未コミットの変更は追随を止める理由にしない。init が台帳に書くのは
 * close-items.mjs だけで、それは台帳と退避先の2ファイルだけを commit し、台帳そのものに未コミットの変更があれば触らない。
 * 上流の無いリポジトリは追随しない（止めない）。
 */
async function syncRepos({ apply }) {
  const instTop = gitTop(INST.dir);
  const repos = [...new Set([instTop, ...ledgerRepos()].filter(Boolean))];
  const fetched = await pool(repos, 8, async (top) => {
    try { await execFileP('git', ['fetch', '-q'], { cwd: top, env: GIT_ENV, timeout: 120_000 }); return null; }
    catch (e) { return String(e.stderr || e.message).trim().split('\n')[0]; }
  });
  const lines = [];
  const stops = [];
  const held = [];
  const merges = [];
  repos.forEach((top, k) => {
    const name = tilde(top);
    const stop = top === instTop
      ? (why) => { stops.push(`${name}：${why}`); lines.push(`  ✖ ${name}：${why}`); }
      : (why) => { held.push(`${name}：${why}`); lines.push(`  ⚠ ${name}：${why}。追随せず、作業コピーのまま読む`); };
    if (!git(top, 'rev-parse', '--abbrev-ref', '--symbolic-full-name', '@{u}')) { lines.push(`  ・ ${name}：上流が無いので追随しない`); return; }
    if (fetched[k]) return stop(`fetch に失敗（${fetched[k]}）`);
    const target = git(top, 'rev-parse', '--verify', '@{u}');
    const counts = target && git(top, 'rev-list', '--left-right', '--count', 'HEAD...' + target);
    if (!counts) return stop('上流との差を確認できない');
    const [ahead, behind] = counts.split(/\s+/).map(Number);
    const dirty = dirtyPaths(top);
    if (!dirty) return stop('手元の変更を確認できない');
    if (top === instTop) {
      if (dirty.length) return stop(`インスタンスに未コミットの変更がある（${dirty.slice(0, 3).join(', ')}）`);
      if (ahead) return stop(`インスタンスに未 push の commit が ${ahead} 件ある`);
    }
    if (!behind) return;
    if (ahead) return stop(`分岐している（手元だけに ${ahead} 件、origin だけに ${behind} 件）`);
    // 改名は削除と追加に分ける。未追跡・除外ファイルは上流が新設する場所だけを調べる。
    const incoming = gitPathsZ(top, 'diff', '--no-renames', '--name-status', 'HEAD', target);
    if (!incoming || incoming.length % 2) return stop('取り込む変更を確認できない');
    const changed = new Set(dirty);
    const overlap = [];
    for (let i = 0; i < incoming.length; i += 2) {
      const path = incoming[i + 1];
      if (changed.has(path)) overlap.push(path);
      else if (incoming[i] === 'A') {
        try {
          if (lstatSync(join(top, path), { throwIfNoEntry: false })) overlap.push(path);
        } catch (e) {
          return stop(`追加先を確認できない（${JSON.stringify(path)}、${e.code}）。一括退避禁止`);
        }
      }
    }
    if (overlap.length) return stop(`手元と上流の変更が重なる（${overlap.map(p => JSON.stringify(p)).join(', ')}）。一括退避禁止。対象だけを照合し、復旧手順（daily-and-update.md 7.1）に従う`);
    merges.push({ top, name, behind, target });
  });
  lines.unshift(`  ${repos.length} 個のリポジトリを fetch した（インスタンス ${instTop ? tilde(instTop) : 'は git ではない'}）`);
  if (stops.length) return { ok: false, held, lines: [...lines, `  → インスタンスが止まる条件に当たったので、どのリポジトリも動かさない`] };
  for (const m of merges) {
    if (!apply) { lines.push(`  ↓ ${m.name}：${m.behind} コミット遅れ（追随する）`); continue; }
    if (git(m.top, 'merge', '-q', '--ff-only', '--no-autostash', '--no-overwrite-ignore', m.target) === null) {
      if (m.top === instTop) return { ok: false, held, lines: [...lines, `  ✖ ${m.name}：fast-forward できなかった。一括退避せず停止する`] };
      held.push(`${m.name}：fast-forward できなかった`);
      lines.push(`  ⚠ ${m.name}：fast-forward できなかった。一括退避せず、作業コピーのまま読む`);
      continue;
    }
    lines.push(`  ↓ ${m.name}：${m.behind} コミット追随した`);
  }
  if (!merges.length && !held.length) lines.push('  すべて origin と同じ位置');
  return { ok: true, held, lines };
}

// ── claude の呼び方 ───────────────────────────────────────
function allowedTools() {
  // 手順書は ~/.claude/skills/assistant/scripts/… と書き、開始時のフックは実体のパスを出すので、両方の書き方を許す。
  // Windows では実体のパスが \ 区切りになるので、/ 区切りの形も許す（2026-11-29、311C4W991 で ~ の形が組み立てられず、
  // 許可が C:\Users\…\scripts/collect.mjs の混ざった形だけになっていた）
  const dirs = new Set([join(HOME, '.claude', 'skills', 'assistant', 'scripts'), HERE]);
  const prefixes = new Set();
  for (const d of dirs) for (const form of new Set([d, fwd(d), tilde(d)])) {
    for (const s of SCRIPTS) {
      if (updating && ['doc-done', 'doc-log', 'deadline-tasks', 'doc-2w', 'predictions'].includes(s)) continue;
      prefixes.add(`node ${form}/${s}.mjs`);
    }
    prefixes.add(`node ${form}/headless.mjs status`);
  }
  const sessions = CFG.features.sessions ? CFG.sessions.command : null;
  if (sessions) for (const c of [sessions, sessions.replace(/(^|\s)~\//g, `$1${HOME}/`)]) prefixes.add(c);
  const mcp = H.gmailMcp ? GMAIL_TOOLS.map((t) => `mcp__${H.gmailMcp}__${t}`) : [];
  return [...BUILTIN, ...[...prefixes].map((p) => `Bash(${p}:*)`), 'Bash(git:*)', 'Bash(date:*)', ...mcp];
}

// 設定の headless.gmailMcp の MCP サーバーの定義を、Claude Code の設定（~/.claude.json の mcpServers）から引く
function mcpConfig() {
  if (!H.gmailMcp) return null;
  const file = join(process.env.CLAUDE_CONFIG_DIR || HOME, '.claude.json');
  let conf;
  try { conf = JSON.parse(readFileSync(file, 'utf8')); } catch (e) { throw new Error(`${file} を読めない（headless.gmailMcp の MCP サーバーを引く）: ${e.message}`); }
  const server = conf.mcpServers?.[H.gmailMcp];
  if (!server) throw new Error(`${file} の mcpServers に ${H.gmailMcp} が無い（assistant.json の headless.gmailMcp）`);
  return { mcpServers: { [H.gmailMcp]: server } };
}

// 一時置き場（os.tmpdir() と、Mac・Linux の /tmp）も --add-dir に入れる。作業ディレクトリの外のファイルを `< file` で読む
// Bash は、サブエージェントでは dontAsk に拒まれる（2026-12-04 に確かめた）。モデルが一時ファイルをどこに置いても手順が止まらないようにする
const TMP_DIRS = [...new Set([tmpdir(), ...(process.platform === 'win32' ? [] : ['/tmp', '/private/tmp'])])];

function claudeArgs() {
  const mcp = mcpConfig();
  if (typeof H.model !== 'string' || !H.model.trim() || H.model.startsWith('-')) throw new Error('headless.model が不正');
  if (H.effort != null && !['low', 'medium', 'high', 'xhigh', 'max'].includes(H.effort)) throw new Error('headless.effort が不正');
  return ['-p', '--model', H.model, ...(H.effort ? ['--effort', H.effort] : []), '--output-format', 'json',
    '--strict-mcp-config', ...(mcp ? ['--mcp-config', JSON.stringify(mcp)] : []),
    // project だけを読む：インスタンスの開始時のフック（Notes の取り込みと collect）は効き、使い手の設定・フック・許可は読まない
    '--setting-sources', 'project', '--no-session-persistence', '--permission-mode', 'dontAsk',
    '--add-dir', PROJECTS, ENGINE, ...TMP_DIRS,
    // 組み込みの /init（CLAUDE.md を作るスキル）と取り違えないよう、スキルの道具は使わせない
    '--disallowedTools', 'Skill',
    '--allowedTools', ...allowedTools()];
}

// project だけを読むセッションでは、使い手のスキル（~/.claude/skills/assistant）と AGENTS.md が読まれない（2026-11-29 に確かめた）。
// 「init」だけでは手順に届かないので、SKILL.md の場所を書いて渡す
const basePrompt = [
  SUB,
  '',
  `秘書の仕組みの${SUB}を無人の入口 ${join(HERE, 'headless.mjs')} から走らせている。Claude Code の組み込みの /init ではない。`,
  `このセッションでは使い手のスキルと AGENTS.md が自動では読まれないので、最初に ${join(ENGINE, 'SKILL.md')} と、このフォルダに AGENTS.md があればそれを読み、SKILL.md の「${SUB}」のとおりに進める。無人のときの違いは ${DOC}「7. 無人の入口」。`,
  ...(updating ? ['6節のupdateだけを行う。排他と同期は入口で実施済み。朝の工程の再実行、見立ての記録、画面を開く操作はしない。'] : []),
  '人に問いかけて待たない。使い手の承認が要る操作と、相手に届く操作（送信・予約送信・共有）はせず、報告に書く。',
];
let PROMPT = basePrompt.join('\n');
// 追随できなかった台帳を依頼文に足す。today.md の読み手が、古い版から作った行があると分かるように
const withHeld = (held) => (held.length
  ? [...basePrompt, '', '同期で次の台帳のリポジトリは origin に追随できず、作業コピーのまま読んでいる（そこから作った行は古い版によることがある）。today.md の「更新：」の行の直後に「⚠ 追随できなかった台帳：<リポジトリ>（<理由>）」を1行で書き、報告にも書く。直し方は SKILL.md の手順書「7.1」の復旧手順：', ...held.map((h) => `- ${h}`)].join('\n')
  : basePrompt.join('\n'));

const shq = (s) => (/^[\w@%+=:,./~-]+$/.test(s) ? s : `'${String(s).replace(/'/g, `'"'"'`)}'`);

let running = null; // 走っている claude（入口が止められたときにグループごと止める）
function signalGroup(child, sig) {
  try {
    if (process.platform === 'win32') spawnSync('taskkill', ['/PID', String(child.pid), '/T', '/F']);
    else process.kill(-child.pid, sig);
  } catch { /* もう居ない */ }
}

async function runClaude(owner, args) {
  const outFile = INST.file('data', updating ? 'headless-update.json' : 'headless-claude.json');
  const fd = openSync(outFile, 'w');
  const child = spawn('claude', args, {
    cwd: INST.dir,
    env: { ...process.env, ASSISTANT_HEADLESS: owner.id },
    detached: process.platform !== 'win32', // 自分のプロセスグループで動かし、打ち切りのときにグループごと止める
    stdio: ['pipe', fd, 'inherit'],
  });
  closeSync(fd);
  running = child;
  writeFileSync(OWNER + '.tmp', JSON.stringify({ ...owner, child: child.pid }));
  renameSync(OWNER + '.tmp', OWNER);
  child.stdin.end(PROMPT);
  const t0 = Date.now();
  let timedOut = false;
  let killer = null;
  const timer = setTimeout(() => {
    timedOut = true;
    say(`${H.timeoutMinutes} 分を超えたので claude をプロセスグループごと止める`);
    signalGroup(child, 'SIGTERM');
    killer = setTimeout(() => signalGroup(child, 'SIGKILL'), 10_000);
  }, H.timeoutMinutes * 60_000);
  const code = await new Promise((res) => {
    child.on('error', (e) => res(`起動できない（${e.code || e.message}）`));
    child.on('exit', (c, sig) => res(c ?? sig));
  });
  clearTimeout(timer);
  // claude が残した子（MCP のサーバー、サブエージェントの道具など）を止める
  signalGroup(child, 'SIGTERM');
  await sleep(2000);
  signalGroup(child, 'SIGKILL');
  clearTimeout(killer);
  running = null;
  let out = null;
  try { out = JSON.parse(readFileSync(outFile, 'utf8')); } catch {}
  return { code, timedOut, minutes: Math.round((Date.now() - t0) / 60_000), out, raw: out ? '' : (() => { try { return readFileSync(outFile, 'utf8').slice(0, 500); } catch { return ''; } })() };
}

// ── Apple Notes ─────────────────────────────────────────
// 読み書きは lib/notes.mjs（AssistantNotes.app。許可の扱いは同ファイルの冒頭）
function importNotes(apply) {
  const args = [join(HERE, 'notes-to-doc.mjs'), '--timeout', String(NOTES_TIMEOUT), ...(apply ? ['--apply'] : [])];
  const r = spawnSync(process.execPath, args, { cwd: INST.dir, encoding: 'utf8', timeout: (NOTES_TIMEOUT * 3 + 60) * 1000 });
  const out = tail(`${r.stdout || ''}${r.stderr || ''}`, 20);
  return `${out}\n  → ${r.status === 0 ? '通った' : `失敗（終了コード ${r.status ?? r.error?.code}）。Notes は次の回に残る`}`;
}

// ── 確かめ ───────────────────────────────────────────────
const notesOn = () => CFG.features.appleNotes && process.platform === 'darwin';
const requiredSteps = () => [notesOn() && 'notes', CFG.logDoc?.id && 'log', CFG.deadlineTasks?.credential && 'tasks', '2w'].filter(Boolean);

/** 今日の init が全部終わったか。返すのは当たらなかった点の並び（空なら終わっている） */
function verify(today) {
  const problems = [];
  const t = todayState();
  if (t.tracked) {
    if (!t.fetched) problems.push('fetch に失敗し、origin の today.md を確かめられない');
    else if (t.upstream !== today) problems.push(`origin の today.md の日付が ${t.upstream ?? '読めない'}（今日は ${today}）`);
    else if (!t.pushed) problems.push('手元の today.md が origin と違う（push していないか、push の後に書き換えた）');
  } else if (t.local !== today) problems.push(`${viewName(INST)} の日付が ${t.local ?? '読めない'}（今日は ${today}）`);
  if (problems.length) return problems; // 今日の today.md が無ければ、点検と控えは見ても意味が無い
  for (const s of ['check-today', 'check-names']) {
    const r = spawnSync(process.execPath, [join(HERE, `${s}.mjs`)], { cwd: INST.dir, encoding: 'utf8' });
    if (r.status !== 0) problems.push(`${s}.mjs が通らない（終了コード ${r.status}）\n${tail(`${r.stdout || ''}${r.stderr || ''}`)}`);
  }
  if (updating) {
    // 判断の画面が読めない一覧には切り替えない
    const json = (name) => JSON.parse(readFileSync(INST.file('data', name), 'utf8'));
    if (!CFG.features.todayFile) try { board(checkedSource(INST), readFileSync(viewFile(INST), 'utf8'), json('candidates.json'), json('today-refs.json').rows); }
    catch (e) { problems.push(`判断の画面で読めない：${e.message}`); }
    return problems;
  }
  const st = stepsOn(today);
  for (const k of requiredSteps()) if (!st[k]) problems.push(`今日の ${STEPS[k]} --apply が最後まで通った控えが無い`);
  if (st.tasks && st['2w'] && st.tasks > st['2w']) problems.push('doc-2w.mjs を deadline-tasks.mjs より先に流した（今日足したタスクが 2w に入っていない）');
  return problems;
}

// ── サブコマンド ──────────────────────────────────────────
function lockLine(s) {
  if (!s) return 'ロック：無い';
  if (insideHolder(s)) return `ロック：無人の入口が持っている（PID ${s.pid}、${s.started} から）。このセッションはその入口から起動された（無人）`;
  if (s.live) return `ロック：無人の ${s.task || 'init'} が走っている（PID ${s.pid}、${s.started} から）`;
  return `ロック：古いもの（PID ${s.pid ?? '不明'} は終わっている。${s.started} から）`;
}
const stepsLine = (today) => {
  const st = stepsOn(today);
  const names = [...requiredSteps(), 'init'];
  return `今日（${today}）の控え：${names.map((k) => `${k} ${st[k] ? st[k].slice(11, 16) : '未'}`).join('・')}`;
};

function statusCmd() {
  const today = localYmd();
  let s = lockState();
  if (s && !s.live && dropStale(s)) { console.log(`${lockLine(s)}。外した`); s = null; }
  else console.log(lockLine(s));
  // 途中で落ちた回の写しを戻す。ほかの入口が作ったばかりの写しに触れないよう、ロックを取ってから行う
  if (!s?.live && existsSync(INST.file('data', 'held'))) {
    const owner = takeLock();
    if (!owner.held) try { putBack(); } finally { releaseLock(owner); }
  }
  console.log(stepsLine(today));
  const t = todayState();
  console.log(describeToday(t));
  if (insideHolder(s) && s.task !== 'update' && (t.tracked ? t.upstream : t.local) === today) {
    console.log(`→ 今日の ${viewName(INST)} は作ってある。前の回の続きなので、作り直さず init の後半（記録用の文書へ移す・締切のタスク・2w）から進める（${DOC}「4. init の手順」）`);
  }
  if (s?.live && !insideHolder(s)) {
    console.log('→ 無人の処理が終わるまで待つ。このセッションでは init・update を進めない');
    process.exit(3);
  }
}

async function syncCmd() {
  const s = lockState();
  if (s?.live && !insideHolder(s)) { console.log(`${lockLine(s)}。追随しない`); process.exit(3); }
  const r = await syncRepos({ apply: !DRY });
  console.log(r.lines.join('\n'));
  process.exit(r.ok ? 0 : 1);
}

async function dryRun(today) {
  console.log(`== 無人の入口の試運転（claude を呼ばない。ロックを取らず、merge も記録もしない）`);
  console.log(`インスタンス：${tilde(INST.dir)}（${CFG.name}）／ エンジン：${tilde(ENGINE)}`);
  const s = lockState();
  console.log(`1. ${lockLine(s)} → ${!s ? '取れる' : s.live ? '別の入口が走っているので、終了コード 3 で終わる' : '外して取る'}`);
  const done = stepsOn(today).init;
  if (updating) console.log(`2. 当日のinit完了記録：${done || '未完了のため本番は停止'}`);
  else console.log(`2. ${stepsLine(today)} → ${done ? `今日は ${done} に終わっているので、何もせず 0 で終わる` : '続ける'}`);
  console.log('3. 同期');
  const r = await syncRepos({ apply: false });
  console.log(r.lines.join('\n'));
  console.log(`   → ${r.ok ? '続ける' : 'ここで止まり、終了コード 1 で終わる'}`);
  PROMPT = withHeld(r.held);
  if (!updating && notesOn()) {
    console.log(`4. Apple Notes の取り込み（notes-to-doc.mjs --apply、Notes を待つのは ${NOTES_TIMEOUT} 秒まで）。試運転では --apply を付けずに読むだけ流す`);
    console.log(importNotes(false));
  } else console.log('4. Apple Notes の取り込み：この設定・端末では行わない');
  const v = spawnSync('claude', ['--version'], { encoding: 'utf8' });
  console.log(`5. claude を走らせる（${v.status === 0 ? v.stdout.trim() : `claude が見つからない: ${v.error?.code || v.stderr}`}。打ち切り ${H.timeoutMinutes} 分、プロセスグループごと止める）`);
  console.log(`   作業ディレクトリ：${INST.dir}`);
  console.log('   環境変数：ASSISTANT_HEADLESS=<このロックの id>');
  let args;
  try { args = claudeArgs(); } catch (e) { console.log(`   ✖ コマンドを組めない：${e.message}`); args = null; }
  if (args) {
    const at = args.indexOf('--allowedTools');
    const safe = args.slice(0, at);
    const mcp = safe.indexOf('--mcp-config');
    if (mcp >= 0) safe[mcp + 1] = '<非表示>';
    console.log(`   claude ${safe.map(shq).join(' ')} --allowedTools`);
    for (const a of args.slice(at + 1)) console.log(`       ${shq(a)}`);
  }
  console.log('   標準入力に渡す依頼文：');
  console.log(PROMPT.split('\n').map((l) => `     | ${l}`).join('\n'));
  console.log(`6. 確かめ（今の状態で判定した場合。${describeToday(todayState())}）`);
  const p = verify(today);
  console.log(p.length ? p.map((x) => `   ✖ ${x}`).join('\n') : `   ✅ ${SUB}の完了条件を満たしている`);
}

// 通らなかった update の書きかけを、書き換える前の一覧に戻す
function putBack() {
  try { if (release(INST, false)) say(`書き換える前の${viewName(INST)}に戻した`); }
  catch (e) { say(`✖ 書き換える前の${viewName(INST)}に戻せない: ${e.message}`); }
}

async function runCmd() {
  const today = localYmd();
  if (DRY) return dryRun(today);
  const owner = takeLock();
  if (owner.held) {
    say(`別の無人処理 が走っている（PID ${owner.held.pid}、${owner.held.started} から）。何もせずに終える`);
    return 3;
  }
  const onSignal = (sig) => {
    say(`${sig} を受けたので、claude を止めてロックを外す`);
    if (running) { signalGroup(running, 'SIGTERM'); sleepSync(3000); signalGroup(running, 'SIGKILL'); }
    putBack();
    releaseLock(owner);
    process.exit(1);
  };
  for (const sig of ['SIGTERM', 'SIGINT', 'SIGHUP', 'SIGALRM']) { try { process.on(sig, () => onSignal(sig)); } catch {} }
  putBack(); // 前の回が途中で落ちて残した写し
  try {
    say(`無人の ${SUB} を始める（${CFG.name}、${tilde(INST.dir)}）`);
    const done = stepsOn(today).init;
    if (updating && !done) throw new Error('今日の無人initが未完了のためupdateを中止');
    if (!updating && done) { say(`今日の init は ${done} に終わっている。何もせずに終える`); return 0; }
    const args = claudeArgs(); // 設定の誤り（MCP サーバーが無いなど）は、同期より前に止める
    const r = await syncRepos({ apply: true });
    say(`同期\n${r.lines.join('\n')}`);
    if (!r.ok) { say('同期できないので止まる'); return 1; }
    PROMPT = withHeld(r.held);
    if (updating && todayState().local !== today) throw new Error('今日の' + viewName(INST) + 'が無いためupdateを中止');
    if (updating) hold(INST);
    if (!updating && notesOn()) say(`Apple Notes の取り込み\n${importNotes(true)}`);
    say(`claude（${H.model} / ${H.effort ?? "既定"}）で ${SUB} を走らせる。打ち切り ${H.timeoutMinutes} 分`);
    const c = await runClaude(owner, args);
    const o = c.out;
    say(`claude が終わった（終了コード ${c.code}、${c.minutes} 分${c.timedOut ? '、打ち切った' : ''}${o ? `、${o.num_turns ?? '?'} ターン${o.is_error ? '、エラー' : ''}` : ''}）`);
    console.log(o ? String(o.result ?? '').trim() : `出力を JSON として読めない: ${c.raw}`);
    if (updating && (c.timedOut || c.code !== 0 || o?.is_error !== false || o.subtype !== 'success')) {
      throw new Error('updateの正常終了を確認できない');
    }
    const problems = verify(today);
    if (problems.length) {
      say(`今日の ${SUB} は終わっていない（次に呼ばれたら最初から流し直す）\n${problems.map((x) => `  ✖ ${x}`).join('\n')}`);
      return 1;
    }
    if (updating) { release(INST, true); say(`updateの終了と${viewName(INST)}を確認した`); return 0; }
    markStep('init');
    say('✅ 今日の init が全部終わったことを確かめ、記録した');
    return 0;
  } finally {
    putBack();
    releaseLock(owner);
  }
}

try {
  if (checkLaunch) {
    const args = claudeArgs();
    console.log(SUB, 'claude', ...args.slice(0, args.indexOf('--output-format')));
  } else if (SUB === 'status') statusCmd();
  else if (SUB === 'sync') await syncCmd();
  else process.exitCode = await runCmd();
} catch (e) {
  console.error(`✖ ${e.message}`);
  process.exitCode = 1;
}
