/**
 * インスタンスのフォルダを探し、設定 assistant.json を既定値と合わせて読む。正本。
 *
 * エンジン（このリポジトリ）はコードと手順書だけを持ち、自分のフォルダには何も書かない。
 * today.md・data/・設定・生活パターンなど、使い手ごとのものはすべてインスタンスのフォルダに置く。
 *
 * インスタンスのフォルダは次の順で決める。
 *   1. 環境変数 ASSISTANT_INSTANCE
 *   2. 作業ディレクトリから上へたどって最初に assistant.json があるフォルダ。それが git の作業場（worktree）の中なら、
 *      本体の同じ位置のフォルダ（本体にも assistant.json があるとき）
 * どちらでも見つからなければ、名前を出して止まる。
 *
 * 作業場を本体へ読み替えるのは、Orca や pj が開く作業場で回すと today.md・data/（git に入れない）が作業場に書かれ、
 * 作業場を片付けると消え、次の作業場では前回の today.md が無く毎回すべてを確かめ直していたため（2026-11-06 に 005 で発覚、
 * 2026-11-12 に直した）。設定（assistant.json・overview.md）も本体のものを読む。
 *
 * 設定の項目と既定値の正本は README.md「設定」。項目を足すときは、今の設定のままで動く既定値を
 * DEFAULTS に足す（使い手が設定を直さなくても改良が届くように）。既定値を置けない項目は need() で
 * 起動時に名前を出して止める。
 */
import './win-exit.mjs'; // Windows で fetch の後の process.exit が 127 で落ちるのを避ける（同ファイルの冒頭）
import { readFileSync, existsSync } from 'fs';
import { execFileSync } from 'child_process';
import { homedir } from 'os';
import { basename, dirname, join, relative, resolve } from 'path';

// PowerShell では HOME が未定義のことがあるので os.homedir() を使う
export const HOME = homedir();
export const PROJECTS = join(HOME, 'Projects');
export const CONFIG_NAME = 'assistant.json';

export const DEFAULTS = {
  name: null, // インスタンスの呼び名。依頼文と開始時の文脈に使う。無ければフォルダの名前
  credentialDir: '~/.config/gdrive-mcp',
  oauthClient: 'credentials.json',
  workDoc: { name: '作業用の文書' },
  logDoc: { name: 'Log' },
  calendars: [],
  workplaceTitles: [], // 「(オフィス)」の接尾辞を持たない勤務場所の記載（event-kind.mjs）
  gmail: null,
  mailFiles: [],
  ledgers: { roots: ['.'], exclude: [] },
  decisions: { log: null }, // 一覧を見る画面が書く判断の記録（jsonl）。evidence.mjs と predictions.mjs が読む
  features: { appleNotes: false, done: false, sessions: false, checkNames: false, pjLinks: false, workload: false, mailAutopilot: false, forecast: false, mailSections: false, actionsOnly: false, fitToday: false, todayFile: true, doneDoc: true },
  appleNotes: { title: 'Capture' },
  sessions: { command: null }, // features.sessions のときのセッション記録の集計の道具（ctx・gaps を持つもの）
  checkNames: { sources: [], wikiEntities: null },
  pjLinks: { link: null, open: null },
  attendanceNotices: [], // 勤務先への連絡の規則。各規則の既定値は notices.mjs の RULE_DEFAULTS
  holidays: { calendarId: 'ja.japanese#holiday@group.v.calendar.google.com', credential: null }, // credential が無ければ calendars の最初の Google の予定表のもの
  deadlineTasks: { credential: null, list: '締切' }, // 外部の期日を載せる Google Tasks。credential が無ければ使わない
  capacity: { dayMinutes: 1080, days: 2 }, // 「やること」の量の上限＝今日の残りの空き（dayMinutes まで）＋dayMinutes×(days-1)（docs/design.md「業務量」）
  // today.md の構成（docs/design.md「構成」）。forecastMax＝「今日の見立て」の各群の上限、inboxMax・draftsMax＝「受信トレイ」「下書き」の節の項目数の上限
  todayLayout: { forecastMax: 7, inboxMax: 10, draftsMax: 10 },
  prepPattern: '講義|講演|レクチャー|発表|セミナー|座長|演者|lecture',
  meetingBriefs: [], // 会議の資料の要約の置き場（`*` を含んでよい）。当日の日付で始まる md を集める（collect.mjs）
  archiveScript: '~/.claude/scripts/archive-action-items.py',
  // 無人の入口（scripts/headless.mjs）。gmailMcp は Claude Code に登録した Gmail の MCP サーバーの名前（無ければ MCP をつながない）
  headless: { gmailMcp: null, model: 'opus', effort: null, timeoutMinutes: 55 },
  // 受信メールの自動処理（scripts/mail-autopilot.mjs）。marks は一部だけ書けば残りは既定の名前（mail-autopilot.mjs の DEFAULT_MARKS）
  mailAutopilot: {
    mailboxes: null, // メールボックスの並び。各要素は { label, type: 'gmail', credential, account } か { label, type: 'outlook', mailctl }。rules・sinceDays・limit で個別に上書きできる
    owner: null, // 判断のプロンプトに渡す使い手の説明（役職・業務・宛先の傾向）
    rules: 'mail-rules.json', // 使い手が承認した規則（インスタンスからの相対）
    guidance: 'mail-guidance.md', // 判断の方針（インスタンスからの相対。無くてよい）
    marks: {},
    chat: { webhookEnv: null, hideSensitive: true }, // webhookEnv が無ければ Chat に送らない
    model: { model: 'sonnet', effort: 'medium' },
    sinceDays: 14,
    limit: 20,
  },
};

export const expandHome = (p) => (typeof p === 'string' && (p === '~' || p.startsWith('~/')) ? join(HOME, p.slice(1)) : p);

function findDir() {
  if (process.env.ASSISTANT_INSTANCE) return resolve(expandHome(process.env.ASSISTANT_INSTANCE));
  for (let d = process.cwd(); ; d = dirname(d)) {
    if (existsSync(join(d, CONFIG_NAME))) return mainCheckoutOf(d);
    if (dirname(d) === d) return null;
  }
}

// d が git の作業場（worktree）の中なら、本体の同じ位置のフォルダを返す。本体に assistant.json が無い・git が無いときは d のまま
function mainCheckoutOf(d) {
  let out;
  try {
    out = execFileSync('git', ['-C', d, 'rev-parse', '--path-format=absolute', '--git-dir', '--git-common-dir', '--show-toplevel'],
      { encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'] }).trim().split(/\r?\n/);
  } catch { return d; }
  const [gitDir, commonDir, top] = out.map((p) => resolve(p));
  if (!top || gitDir === commonDir) return d; // 本体そのもの
  // 本体は共有の管理フォルダ（<本体>/.git）の1つ上。インスタンスがリポジトリの下位にあっても同じ位置を指す
  const main = join(dirname(commonDir), relative(top, d));
  return existsSync(join(main, CONFIG_NAME)) ? main : d;
}

// 1段目の項目がオブジェクトなら既定値と重ね、それ以外は設定の値で置き換える
function merge(cfg) {
  const out = { ...DEFAULTS };
  for (const [k, v] of Object.entries(cfg)) {
    const d = DEFAULTS[k];
    out[k] = d && v && typeof d === 'object' && typeof v === 'object' && !Array.isArray(d) ? { ...d, ...v } : v;
  }
  return out;
}

let cached = null;

/** { dir, cfg, file(rel), cred(name) }。dir はインスタンスのフォルダの絶対パス */
export function instance() {
  if (cached) return cached;
  const dir = findDir();
  if (!dir) {
    throw new Error(`インスタンスのフォルダが見つからない。${CONFIG_NAME} のあるフォルダで実行するか、ASSISTANT_INSTANCE にそのフォルダを入れる`);
  }
  const cfg = merge(JSON.parse(readFileSync(join(dir, CONFIG_NAME), 'utf8')));
  if (cfg.features.fitToday && !(cfg.features.actionsOnly && cfg.features.workload))
    throw new Error('fitTodayにはactionsOnlyとworkloadが必要');
  if (!cfg.features.todayFile && !cfg.features.actionsOnly)
    throw new Error('todayFileをfalseにするにはactionsOnlyが必要');
  cfg.name ??= basename(dir);
  cached = {
    dir,
    cfg,
    file: (...rel) => join(dir, ...rel),
    cred: (name) => join(expandHome(cfg.credentialDir), name),
  };
  return cached;
}

/** 既定値を置けない設定を取る。無ければ名前を出して止まる */
export function need(path) {
  const { dir, cfg } = instance();
  const v = path.split('.').reduce((o, k) => (o == null ? undefined : o[k]), cfg);
  if (v === undefined || v === null || v === '') {
    throw new Error(`${join(dir, CONFIG_NAME)} に ${path} が無い（README.md「設定」）`);
  }
  return v;
}

/** 使わない設定の機能なら、そう言って終える。終了コード 0（手順を人ごとに分けないため、呼ばれても壊れない） */
export function requireFeature(name, what) {
  if (instance().cfg.features[name]) return;
  console.log(`この使い手の設定では ${what} を使わない（${CONFIG_NAME} の features.${name}）。何もせずに終える`);
  process.exit(0);
}
