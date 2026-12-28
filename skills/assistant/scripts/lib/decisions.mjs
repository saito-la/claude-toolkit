// 確定した作業稿を読むだけ。判断を正本や期限の照合に逆流させない。
import { createHash } from 'node:crypto';
import { canonSection, TODO_SECTIONS, refsOf, deadlineEntry, overdueReview } from '../today-refs.mjs';
import { itemNumbers } from './forecast.mjs';
import { ymdIn } from './ymd.mjs';
import { minutesOf, stripLinks } from './today-actions.mjs';
import { unmark } from './ledger-row.mjs';

export const hash = value => createHash('sha256').update(JSON.stringify(value)).digest('hex');
const normalize = s => s.normalize('NFC').trim().replace(/^\s*-\s*\[[ !]\]\s*/, '').replace(/\s+/gu, ' ');
const clean = s => normalize(stripLinks(s).replace(/^(?:-|\d+\.)\s*/, '')
  .replace(/^【(?:本日必須|最優先|期限超過)】/, '').replace(/（約?[\d時間分]+）/g, ''));
const unique = a => [...new Set(a)].sort();
// 行の固定の印は本文の一部として鍵に入る。先月と同じ文面で立て直した行は別の印を持つので、先月の「不要」が効かない
export const ledgerKey = (path, row) => 'ledger:' + path + ':' + hash(normalize(row));
const dayAfter = (date, days) => new Date(Date.parse(date) + days * 86400000).toISOString().slice(0, 10);

function sources(input, rows) {
  const messages = new Map();
  const state = input.mailState || {};
  for (const m of [...input.gmail?.messages || [], ...input.drafts?.items || [],
    ...input.sent?.messages || [], ...state.ledgerRows || []]) {
    if (m.id && m.threadId) messages.set(m.id, m.threadId);
  }
  const calendar = [...input.calendar?.events || [], ...input.calendar?.upcoming || []];
  return line => {
    const keys = [], labels = [], news = [], dates = [];
    const refs = refsOf(line);
    const mail = [...line.matchAll(/#(?:all\/|drafts\?compose=)([a-zA-Z0-9_-]+)/g)].map(m => m[1]);
    for (const { path, n } of refs) {
      const raw = rows[path + ':' + n];
      labels.push(path + ' ' + n + '行');
      if (raw) keys.push(ledgerKey(path, raw));
      else keys.push('text:' + hash([path, clean(line)]));
      for (const r of state.ledgerRows || []) if (r.path === path && r.line === n) mail.push(r.id);
      for (const pool of [input.ledgers?.upcoming, input.ledgers?.overdue]) {
        for (const r of pool || []) if (r.path === path && r.line === n && r.deadline?.kind === 'external')
          dates.push(r.deadline.ymd);
      }
    }
    for (const id of mail) {
      const thread = messages.get(id) || (Object.hasOwn(state.threads || {}, id) ? id : null);
      if (thread) keys.push('thread:' + thread);
      else if (!refs.length) keys.push('message:' + id);
      news.push(...(state.threads?.[thread]?.inbox || []));
      if (line.includes('#all/' + id)) news.push(id);
    }
    const explicit = line.match(/<!-- event:([a-zA-Z0-9_-]+) -->/)?.[1];
    const matches = calendar.filter(e => e.eventId && (explicit ? e.eventId === explicit :
      !keys.length && e.title && line.includes(e.title) && e.start && line.includes(e.start)));
    if (matches.length === 1) {
      keys.push('event:' + matches[0].eventId);
      labels.push(matches[0].title);
    }
    for (const m of line.matchAll(/\[([^\]]+)\]\(https?:\/\/[^)]+\)/g)) labels.push(m[1]);
    const memo = line.match(/<!-- memo:(capture|recent):(\d+):(\d+) -->/);
    const text = memo && input.kyo?.[memo[1]]?.blocks.find(b => b.order === +memo[2])?.lines[+memo[3]-1]?.text;
    if (text) {
      keys.push('memo:' + hash(normalize(text)));
      labels.push('作業用の文書 ' + memo[2] + '番 ' + memo[3] + '行');
    }
    if (!keys.length) keys.push('text:' + hash(clean(line)));
    const start = ymdIn(line.match(/<!-- start:([\d/-]+) -->/)?.[1]);
    return { keys: unique(keys), news: unique(news), dates, start, labels: unique(labels) };
  };
}

export function board(source, visible, input = {}, rows = {}) {
  const day = ymdIn(source.split('\n')[0]);
  if (!day || input.today && input.today !== day) throw Error('日付の不一致');
  const initial = new Set([...visible.split('<details>')[0].matchAll(/^(\d+)\. /gm)].map(m => +m[1]));
  const lookup = sources(input, rows);
  const groups = new Map(), deadlines = [], reasons = new Map(), labels = new Map(), entries = [];
  let section, current;
  for (const line of source.split(/\r?\n/)) {
    if (line.startsWith('## ')) {
      section = canonSection(line.slice(3).trim());
      current = null;
      continue;
    }
    if (section === '掲載判定') {
      const [label, ...numbers] = line.split(/ +/);
      for (const n of numbers) labels.set(+n, label);
    }
    if (section === '今日の見立て' || section === '今日着手する')
      for (const n of itemNumbers(line)) reasons.set(n, clean(line));
    if (/^(\d+\.|-) /.test(line)) entries.push({ section, text: line });
    const entry = deadlineEntry(section, line);
    if (entry) {
      const year = +day.slice(0, 4) + Number(entry.md < day.slice(5));
      deadlines.push({ date: year + '-' + entry.md, time: entry.time, text: clean(entry.target),
        numbers: itemNumbers(entry.target), sources: lookup(entry.target).labels });
    }
    if (!TODO_SECTIONS.includes(section)) continue;
    const m = line.match(/^(\d+)\. /);
    if (m) {
      current = { no: +m[1], section, line, children: [] };
      groups.set(current.no, current);
    } else if (current && /^\s+(?:-|\d+\.) /.test(line)) current.children.push(line.trim());
  }
  for (const r of overdueReview(input, entries)) {
    deadlines.push({ date: r.deadline.ymd, text: clean(r.text), numbers: [], overdue: true,
      missing: r.missing, sources: [r.path + ' ' + r.line + '行'] });
  }
  const items = [];
  for (const { no, section, line, children } of groups.values()) {
    const src = lookup(line);
    const dates = unique([...src.dates, ...deadlines.filter(d => d.numbers.includes(no)).map(d => d.date)]);
    const title = clean(line.replace(/<!-- .*? -->/g, ''));
    // 今日外せない件と、期限を過ぎただけの件は、画面で分けて出す。urgent はどちらかに当たるもの
    const must = line.includes('【本日必須】'), overdue = line.includes('【期限超過】');
    const urgent = must || overdue;
    const priority = line.includes('【最優先】');
    const steps = children.length ? children : [line];
    for (const step of steps) {
      const action = children.length ? clean(step) : title;
      const id = hash([src.keys, children.length ? action : '']);
      const who = (action + ' ' + title).match(/([^\s、。（）]{1,12}(?:さん|先生|御中))(?:に|へ|と|から)/)?.[1];
      items.push({ no, id, title, action, section, dates, urgent, must, overdue, priority, who,
        initial: initial.has(no), minutes: minutesOf(step), reason: reasons.get(no),
        label: labels.get(no), sources: src.labels, keys: src.keys, news: src.news, start: src.start });
    }
  }
  const ids = new Set();
  for (const item of items) {
    if (ids.has(item.id)) throw Error('行動の識別子が重複 ' + item.no);
    ids.add(item.id);
  }
  return { day, items, deadlines, summary: visible.match(/^持ち時間 .+$/m)?.[0], edition: hash([source, items, deadlines]) };
}

// 一覧から外す操作。done（済んだ）と drop（不要）は朝の処理が台帳にも反映する。other（担当ではない）は drop と同じに扱う
// 古い記録で、hide は画面から外すだけの古い記録
const OFF = ['done','drop','other','hide','later'];
const VERDICT = { done: 'done', drop: 'drop', other: 'drop' };
const lasting = records => {
  const undone = new Set(records.filter(r => r.op === 'undo').map(r => r.target));
  const last = new Map();
  for (const r of records) if (!undone.has(r.key) && [...OFF,'top'].includes(r.op)) last.set(r.id, r);
  return [...last.values()];
};

// 使い手が不要とした行動（新しい順）。同じ種類の行動を立て直さないための材料
export const unneeded = (records, since) => lasting(records)
  .filter(r => VERDICT[r.op] === 'drop' && r.action && r.day >= since).sort((a, b) => b.time.localeCompare(a.time));

// 画面で done・drop とした行動のうち、台帳の行が今も未処理のもの。rowsOf(path) は台帳の行の並びを返す。
// 台帳を閉じるか直すと本文が変わって鍵が合わなくなるので、反映済みの控えは要らない。
export function verdicts(records, rowsOf) {
  const out = [];
  for (const r of lasting(records)) {
    if (!VERDICT[r.op]) continue;
    for (const key of r.keys || []) {
      const path = key.match(/^ledger:(.+):[0-9a-f]{64}$/)?.[1];
      if (!path) continue;
      const at = rowsOf(path).findIndex(row => /^\s*- \[[ !]\]\s/.test(row) && ledgerKey(path, row) === key);
      if (at >= 0) out.push({ op: VERDICT[r.op], time: r.time, action: r.action, title: r.title, path, line: at + 1, row: rowsOf(path)[at].trim() });
    }
  }
  return out;
}

const plain = s => unmark(s).replace(/\[([^\]]*)\]\([^)]*\)/g, '$1').replace(/\*\*/g, '').replace(/\s+/g, ' ').trim();

// 画面から AI に頼んだ用件（op: errand）と、その結果（op: errand-end。target が頼んだ記録）。結果の記録は後から付くので、
// 取り消しと並びでは、頼んだ時点の操作として扱う。結果が無ければ処理中。done は片付いた、stuck は本人の判断が要る。
// done でも keep があれば、答えただけか台帳の行をそのまま残した用件で、行動は一覧に残す。
export function errands(records) {
  const undone = new Set(records.filter(r => r.op === 'undo').map(r => r.target));
  const ends = new Map(records.filter(r => r.op === 'errand-end').map(r => [r.target, r]));
  return new Map(records.filter(r => r.op === 'errand' && !undone.has(r.key))
    .map(r => [r.key, { ...r, end: ends.get(r.key), state: ends.get(r.key)?.state || 'running' }]));
}

// 画面で足した行動。外すまで翌日以降も出す。台帳の行は、朝の一覧に載ればそちらへ寄せ、閉じていれば翌日から出さない。
function additions(data, active, day, open) {
  const known = new Set(data.items.map(i => i.id));
  const moved = new Map(), added = [];
  let live;
  for (const r of active) {
    if (r.op !== 'add' || known.has(r.id)) continue;
    const same = r.ledger && data.items.find(i => i.keys.includes(r.ledger));
    if (same) { moved.set(r.id, same.id); continue; }
    if (r.ledger && r.day !== day && open && !(live ??= open()).has(r.ledger)) continue;
    known.add(r.id);
    const title = plain(r.text);
    added.push({ no: null, id: r.id, title, action: title, section: '追記', added: true, initial: true,
      dates: [], urgent: false, priority: false, minutes: null, news: [], keys: r.ledger ? [r.ledger] : [],
      sources: [r.ledger ? r.path + ' ' + r.line + '行' : '画面で追記'], text: r.text, path: r.path, line: r.line });
  }
  return { added, known, moved };
}

// その日だけの並び。top・add は先頭へ、up・down は隣と入れ替える。並びに無い行の up は末尾に足し、末尾の down は並びから外す。
function orderOf(active, day, { known, moved }) {
  const pins = [];
  for (const r of active) {
    const id = moved.get(r.id) || r.id;
    if (r.day !== day || !known.has(id)) continue;
    const at = pins.indexOf(id);
    if (['top','add','errand',...OFF].includes(r.op)) {
      if (at >= 0) pins.splice(at, 1);
      if (['top','add'].includes(r.op)) pins.unshift(id);
    } else if (r.op === 'up') {
      if (at < 0) pins.push(id);
      else if (at > 0) pins.splice(at - 1, 2, id, pins[at - 1]);
    } else if (r.op === 'down' && at >= 0) {
      if (at === pins.length - 1) pins.pop();
      else pins.splice(at, 2, pins[at + 1], id);
    }
  }
  return pins;
}

// open は、今も未処理の台帳の行の鍵（ledgerKey）の集合を返す関数。前日までに足した台帳の行があるときだけ呼ぶ。
export function project(data, records, day, open) {
  const undone = new Set(records.filter(r => r.op === 'undo').map(r => r.target));
  const asked = errands(records);
  const active = records.filter(r => !undone.has(r.key) && ([...OFF,'add','errand'].includes(r.op) ||
    r.op === 'top' || ['up','down'].includes(r.op) && r.day === day));
  const extra = additions(data, active, day, open);
  const pins = orderOf(active, day, extra);
  // 案件のセッションを開いた記録（op: work）。並びにも取り消しにも入れない
  const work = new Map(records.filter(r => r.op === 'work').map(r => [extra.moved.get(r.id) || r.id, r.time]));
  const items = [], warnings = [], shown = new Set();
  let live;
  for (const item of [...extra.added, ...data.items]) {
    // 先頭へ上げた・足し直した行は、前に外していても再び出す
    const history = active.filter(r => (extra.moved.get(r.id) || r.id) === item.id && !['up','down'].includes(r.op));
    const last = history.at(-1);
    const due = item.dates[0];
    const near = due && due <= dayAfter(day, 3);
    const errand = last?.op === 'errand' ? asked.get(last.key) : null;
    // 止まった用件は、案件のセッションで片付けば台帳の行が消えるか変わる。残っていなければ片付いたとみなす
    const rows = errand?.state === 'stuck' && open ? item.keys.filter(k => k.startsWith('ledger:')) : [];
    const settled = rows.length > 0 && !rows.some(k => (live ??= open()).has(k));
    const off = last && (OFF.includes(last.op) || errand?.state === 'done' && !errand.end.keep || settled);
    const returned = off && (item.news.some(id => !last.news.includes(id)) ||
      [item.start, ...item.dates].some(d => d && last.day < d && d <= day) ||
      item.urgent && !last.urgent && day > last.day);
    const hidden = off && !returned && (last.op !== 'later' || day < last.until);
    if (hidden) {
      // 今日片付いた用件は、結果を読めるように残す。やることには数えない
      if (errand && last.day === day) { items.push({ ...item, now: false, initial: false, errand: { ...errand, state: 'done' } }); continue; }
      if (errand) continue;
      if ((near || item.urgent) && !VERDICT[last.op]) warnings.push(item);
      continue;
    }
    const ask = history.length >= 3 && history.slice(-3).every(r => r.op === 'later');
    const pin = pins.indexOf(item.id) + 1;
    // 時間が短いだけの作業は入れない。複数の手順がある場合は最初の一手を示す。
    const unblocks = item.minutes > 0 && item.minutes <= 2 &&
      ['判断','督促','依頼'].includes(item.label) && /返す|回答|伝える|送る|依頼|頼む|承認/.test(item.action);
    // 頼んだ直後は次の行へ進めるよう「今決める」から外し、止まったら戻す
    const now = errand?.state === 'stuck' || errand?.state !== 'running' && !!(ask || pin || item.added) ||
      errand?.state !== 'running' && (item.no == null || !shown.has(item.no)) && !!(item.urgent || item.priority || due && due <= day || unblocks);
    shown.add(item.no);
    items.push({ ...item, ask, now, ...(pin ? { pin, initial: true } : {}),
      ...(errand && !off ? { errand } : {}),
      ...(work.has(item.id) ? { work: work.get(item.id) } : {}) });
  }
  items.sort((a, b) => (a.pin || Infinity) === (b.pin || Infinity) ? 0 : (a.pin || Infinity) - (b.pin || Infinity));
  // 前日までの done・other は台帳に反映済みのことがあるので、取り消せるのは当日だけ
  // 止まった用件は何も変えていないので飛ばす。処理中の用件が直前なら、その前の操作を取り消さないよう undo を出さない
  const last = active.findLast(r => (r.day === day || !['top','errand',...Object.keys(VERDICT)].includes(r.op)) && asked.get(r.key)?.state !== 'stuck');
  // 結果は裏で付くので版に含めない。含めると、本人の操作が古い版として断られる
  const own = records.filter(r => r.op !== 'errand-end');
  return { ...data, items, warnings, undo: asked.get(last?.key)?.state === 'running' ? undefined : last?.key,
    version: hash([data.edition, own.length, own.at(-1)?.key, day]) };
}
