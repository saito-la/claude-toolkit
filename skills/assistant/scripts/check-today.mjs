#!/usr/bin/env node
/**
 * today.md の各項目が、まだ済んでいないかを一次データで点検する。
 *
 *   node <エンジン>/scripts/check-today.mjs [today.md] [--fix]   # インスタンスのフォルダで実行する
 *
 * 手順の正本は ../docs/design.md「1件ずつの完了確認」。ここはその機械で拾える部分だけを受け持つ。
 *   1. 「やること」「2分で済むこと」の各項目に出所（台帳のパスと行、Gmail・Outlook のメールのリンク、作業用の文書、時刻）があるか。
 *      出所の無い項目は、済んだかどうかを誰も確かめられない
 *   2. 「`<台帳>` N行」の参照先が、今も未処理の行（`- [ ]`・`- [!]`）か。閉じた・消えた・ずれた行を拾う
 *   3. Gmail のリンクを付けた項目について、リンク先より後に同じスレッドで使い手が送った通（👍 などのリアクションと
 *      予約送信を含む）や、相手からの続報が無いか。送っていれば済んでいる可能性が高い。
 *      項目の本文にその送信・続報の時刻（HH:MM）を書いてあれば、確かめ済みとして扱う
 *   4. 台帳の未処理行のうち期限がこれから来るもの（candidates.json の ledgers.upcoming）が、today.md のどこかで
 *      参照されているか。遠い期限も落とさない（docs/design.md「期限の扱い」。2026-10-24 決定）。
 *      自分で決めた日付（目安、kind が self。ledgers.aims）は点検しない（2026-11-08 方針）
 *   6. 業務量：「やること」「2分で済むこと」の見積の合計が上限（candidates.json の capacity）に収まるか
 *   7. 意識しておく案件：節が「やること」（「2分で済むこと」があればその節）の直下にあり、keep-in-mind.md の全案件が載っているか
 *   5. 今日の一覧の書き方（../docs/design.md「今日の一覧の書き方」）：1 action（「やること」「2分で済むこと」の項目の下の行、
 *      「直近の締切」「先の締切」の各行）が80文字以内（リンクを除く）か、「未確認」「送信済み」の類の語が無いか、
 *      「やること N」への参照だけの行が無いか。「他人ボール」の節の各行も80文字以内・「未確認」等なし
 *   6. 台帳の未処理行が引く Gmail の受信のうち、受信トレイに残っていて使い手宛（To）に届いてその後同じスレッドで使い手が送っていないもの
 *      （candidates.json の ledgers.ballReturned）が、today.md のどこかで参照されているか。期限の無い行が
 *      受信トレイ（台帳に行があるので通としては書かない）からも「やること」（期限が無いので上がらない）からも落ちるのを止める
 *   8. 返事が抜けてはならないメールボックス（設定の mailFiles の cover。部署の代表アドレス）の、まだ誰も返していない通
 *      （candidates.json の mailFiles の各 pending。lib/mail-files.mjs の pendingOf）が、today.md のどこかでリンクされているか。
 *      ファイルのメールが読めなかった（found: false）ときも止める。読めないまま「抜けは無い」と通さないため
 * 送信がスレッドの外（別の件名・口頭）で行われた場合は拾えない。機械で通っても完了確認の代わりにはならない。
 * 問題があれば終了コード1を返す。
 */
import { readFileSync, writeFileSync, existsSync } from 'fs';
import { refsOf, deadlineEntry, overdueReview, TODO_SECTIONS, QUICK, INBOX, DRAFTS, FORECAST, canonSection } from './today-refs.mjs';
import { itemNumbers, parseForecast, REASON_KINDS } from './lib/forecast.mjs';
import { instance, PROJECTS } from './lib/instance.mjs';
import { accessToken as tokenOf } from './lib/google.mjs';
import { header, myAddresses, kindOf } from './lib/gmail-kind.mjs';
import { mentions } from './lib/mail-files.mjs';
import { ymdIn } from './lib/ymd.mjs';
import { markOf, unmark } from './lib/ledger-row.mjs';

import { sourceFile, viewFile, displayOf, checkedSource, stripLinks, minutesOf } from './lib/today-actions.mjs';
const INST = instance();
const render = process.argv.includes('--render');
const explicit = process.argv.slice(2).find((a) => !a.startsWith('--'));
if (render && (!INST.cfg.features.actionsOnly || explicit || process.argv.includes('--fix')))
  throw new Error('--renderはactionsOnlyの作業稿の点検専用。ファイル指定・--fixとは併用しない');
const target = explicit || sourceFile(INST);
const GMAIL = INST.cfg.gmail;
const accessToken = () => tokenOf(GMAIL.credential);

// 節ごとに行を分ける
const source = !explicit && !render && !process.argv.includes('--fix') && INST.cfg.features.actionsOnly
  ? checkedSource(INST) : readFileSync(target, 'utf8');
const lines = source.split('\n');
const visible = INST.cfg.features.actionsOnly ? displayOf(INST, source) : null;
let section = '';
const items = [];
lines.forEach((text, i) => {
  const h = text.match(/^## (.+)$/);
  if (h) { section = canonSection(h[1].trim()); return; }
  if (/^(\d+\.|-) /.test(text)) items.push({ section, line: i + 1, text });
});

const problems = [];
const alerts = [];
const notes = [];
const flag = (it, msg) => problems.push(`  ${it.line}行（${it.section}）: ${msg}`);

// 1. 出所
const esc = (t) => t.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
// ファイルのメール（設定の mailFiles。Outlook の画面から書き出したもの）の各通の link も出所に数える。
// 2026-11-12、005 の init で、当時の design.md「Gmail inbox の節」どおり Outlook の通に link だけを添えた項目が「出所が無い」で止まった
const SOURCE = new RegExp(`pj:\\/\\/open|‹[^›]+›|action-items\\.md|\`[^\`]+\\.md\`|#all\\/[0-9a-f]+|#drafts\\?compose=[0-9a-f]+|outlook\\.office(?:365)?\\.com\\/mail\\/|${esc(INST.cfg.workDoc.name)}|\\d{1,2}:\\d{2}`);
for (const it of items.filter((x) => TODO_SECTIONS.includes(x.section))) {
  if (!SOURCE.test(it.text)) flag(it, `出所が無い。台帳のパスと行、メールのリンク、${INST.cfg.workDoc.name} のいずれかを添える`);
}

// 5. 今日の一覧の書き方。1 action は80文字以内（リンク・下書きの印を除く）
const ACTION_MAX = 80;
{
  let sec = '';
  lines.forEach((text, i) => {
    const h = text.match(/^## (.+)$/);
    if (h) { sec = canonSection(h[1].trim()); return; }
    const top = /^(\d+\.|-) /.test(text);
    const sub = /^\s+(-|\d+\.) /.test(text);
    const isAction = (TODO_SECTIONS.includes(sec) && sub) || ((sec === '直近の締切' || sec === '先の締切' || sec === '他人ボール') && (top || sub));
    if (!isAction) return;
    const it = { line: i + 1, section: sec };
    const body = stripLinks(text.replace(/^\s*(-|\d+\.)\s+/, ''));
    if (body.length > ACTION_MAX) flag(it, `1 action が${body.length}文字（${ACTION_MAX}文字以内）。短く切って行を分ける`);
    if (/未確認/.test(body)) flag(it, '「未確認」と書かず、「〜を確かめる」という action にする');
    if (/送信済み|予約送信済み|が決まった|済み$/.test(body)) flag(it, '済んだことは書かない（経緯は載せず、残る action だけを書く）');
    if (/^(.{0,12}—\s*)?(「?やること\s*\d+」?\s*(を参照|参照|と同じ|へ)?|→?\s*やること\s*\d+)[。\s]*$/.test(body)) flag(it, '「やること N」への参照だけの行は置かない');
  });
}

// 2. 台帳の行（全節）。読み方（下書きの印・pj リンク・以前の書き方）は today-refs.mjs
function resolve(p) {
  for (const base of [PROJECTS, INST.dir]) if (existsSync(`${base}/${p}`)) return `${base}/${p}`;
  return null;
}
// 参照した行の本文を、その日の today.md の初回の点検で控えておく。台帳が後から閉じられたり
// 行が足されたりすると、行番号は別の未処理の行を指したまま開いていて、開閉だけでは気づけない
// （2026-10-17、bbj の行番号が2つずれていたのに通った）。控えと本文が違えば、控えの本文を台帳から探し直す。
const SNAP = INST.file('data', 'today-refs.json');
const day = (lines[0] || '').trim();
let snap = {};
try { snap = JSON.parse(readFileSync(SNAP, 'utf8')); } catch {}
if (snap.day !== day) snap = { day, rows: {} };
// 控えた後に行末の固定の印だけが付いた行は、同じ行とみなす（印は commit のときなどに後から付く。lib/ledger-row.mjs）
const sameRow = (pinned, row) => row === pinned ||
  (row !== undefined && !markOf(pinned) && !!markOf(row) && unmark(row).trimEnd() === pinned.trimEnd());
const FIX = process.argv.includes('--fix');
const fixes = [];
for (const it of items) {
  for (const { path, n, kind } of refsOf(it.text)) {
    const file = resolve(path);
    if (!file) { flag(it, `\`${path}\` が見つからない`); continue; }
    const rows = readFileSync(file, 'utf8').split(/\r?\n/);
    const row = rows[n - 1];
    const key = `${path}:${n}`;
    const pinned = snap.rows[key];
    if (pinned !== undefined && !sameRow(pinned, row)) {
      const moved = rows.findIndex((r) => sameRow(pinned, r));
      if (moved === -1) flag(it, `\`${path}\` ${n}行に控えていた行が台帳から無くなった（閉じて退避されたか消えた）: ${pinned.trim().slice(0, 40)}`);
      else fixes.push({ it, path, kind, from: n, to: moved + 1 });
      continue;
    }
    if (row === undefined) flag(it, `\`${path}\` ${n}行が無い（行がずれたか消えた）`);
    else if (/^\s*- \[x\]/i.test(row)) flag(it, `\`${path}\` ${n}行は閉じている`);
    else if (!/^\s*- \[[ !]\]/.test(row)) flag(it, `\`${path}\` ${n}行は未処理の行ではない: ${row.trim().slice(0, 50)}`);
    else if (pinned === undefined) snap.rows[key] = row;
  }
}
// ずれた行番号。--fix なら、パスの後ろにある単独の「N行」（「同 N行」やパスを省いた番号を含む）を書き換え、
// 控えも新しい番号へ移す。列挙・範囲の中の番号（「8・9行」「64〜70行」）は別の番号を巻き込むので手で直す
// 番号が下へずれた分は大きい番号から、上へずれた分は小さい番号から直す（14→16 を先に書くと、続く 16→18 がそれを巻き込む）
fixes.sort((a, b) => (b.to > b.from) - (a.to > a.from) || (a.to > a.from ? b.from - a.from : a.from - b.from));
const movePin = (f) => {
  const [from, to] = [`${f.path}:${f.from}`, `${f.path}:${f.to}`];
  if (snap.rows[from] === undefined) return; // 同じ行を指す前の項目で移した
  snap.rows[to] = snap.rows[from];
  delete snap.rows[from];
};
// pj リンクは URL の l= の中の番号を替える（l は署名の対象外）。台帳は d と f を合わせて見分ける。範囲 a-b に掛かる番号は null を返し、手で直す
function relink(src, f) {
  let hit = false, range = false;
  const out = src.replace(/\(pj:\/\/open\?([^)\s]+)\)/g, (whole, query) => {
    const q = new URLSearchParams(query);
    if (`${q.get('d')}/${q.get('f')}` !== f.path || !q.get('l')) return whole;
    const parts = q.get('l').split(',');
    if (parts.some((p) => { const [a, b] = p.split('-').map(Number); return b && a <= f.from && f.from <= b; })) range = true;
    if (!parts.includes(String(f.from))) return whole;
    hit = true;
    return whole.replace(/([?&]l=)[^&)]*/, `$1${parts.map((p) => (p === String(f.from) ? f.to : p)).join(',')}`);
  });
  return hit && !range ? out : null;
}
for (const f of fixes) {
  const src = lines[f.it.line - 1];
  if (f.kind === 'link') {
    const out = FIX ? relink(src, f) : null;
    if (out !== null) {
      lines[f.it.line - 1] = out;
      movePin(f);
      notes.push(`  ${f.it.line}行: \`${f.path}\` ${f.from}行を ${f.to}行へ直した（リンク）`);
    } else flag(f.it, `\`${f.path}\` ${f.from}行は ${f.to}行へずれた。${FIX ? 'リンクの範囲の中なので手で直す' : '--fix で直す'}`);
    continue;
  }
  const at = src.indexOf(`\`${f.path}\``);
  const re = new RegExp(`(?<![\\d〜・、,])${f.from}(?=\\s*行)(?!\\d)`);
  const tail = at === -1 ? '' : src.slice(at);
  const m = tail.match(re);
  const standalone = m && !/^\s*〜/.test(tail.slice(m.index + String(f.from).length));
  if (FIX && standalone) {
    lines[f.it.line - 1] = src.slice(0, at) + tail.slice(0, m.index) + f.to + tail.slice(m.index + String(f.from).length);
    movePin(f);
    notes.push(`  ${f.it.line}行: \`${f.path}\` ${f.from}行を ${f.to}行へ直した`);
  } else flag(f.it, `\`${f.path}\` ${f.from}行は ${f.to}行へずれた。${standalone ? '--fix で直す' : '列挙・範囲の中なので手で直す'}`);
}
if (FIX && fixes.length) {
  writeFileSync(target, lines.join('\n'));
  if (INST.cfg.features.actionsOnly) console.log('作業稿を修正。check-today.mjs --renderで一覧を作り直す');
}
writeFileSync(SNAP, JSON.stringify(snap, null, 1));

const pendingHint = '予約中または送信要確認。該当する返信は再送を促さず、実送信を確認するまで期限を残す';
const promptsSend = (it) => /(?:返信する|送信する|再送する|返事を送る)/.test(stripLinks(it.text));

// 3. Gmail のスレッド
const ids = [...new Set(items.flatMap((it) => [...it.text.matchAll(/#all\/([0-9a-f]{16})/g)].map((m) => m[1])))];
if (ids.length && !GMAIL) notes.push('  Gmail の設定（gmail）が無いので、メールのスレッドを点検していない');
if (ids.length && GMAIL) {
  let token;
  try { token = await accessToken(); } catch (e) { problems.push(`  Gmail の認証に失敗したためスレッドを点検していない: ${e.message}`); }
  const get = async (path) => {
    const r = await fetch(`https://gmail.googleapis.com/gmail/v1/users/me/${path}`, { headers: { Authorization: `Bearer ${token}` } });
    return r.ok ? r.json() : null;
  };
  const fmt = (ms) => new Date(Number(ms)).toLocaleString('ja-JP', { timeZone: 'Asia/Tokyo', month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit' });
  const myAddrs = token ? await myAddresses(get) : [];
  for (const id of token ? ids : []) {
    const msg = await get(`messages/${id}?format=minimal`);
    if (!msg) { problems.push(`  メール ${id} を開けない`); continue; }
    const th = await get(`threads/${msg.threadId}?format=metadata&metadataHeaders=Subject&metadataHeaders=From`);
    // 判定は lib/gmail-kind.mjs。下書きは送っていないので数えない（2026-10-18、返信の下書きを予約送信と読んだ）
    const later = (th?.messages || []).filter((m) => Number(m.internalDate) > Number(msg.internalDate) && kindOf(m, myAddrs) !== '下書き');
    const pending = later.filter((m) => ['予約した', '要確認'].includes(kindOf(m, myAddrs)));
    const hhmm = (ms) => new Date(Number(ms)).toLocaleTimeString('ja-JP', { timeZone: 'Asia/Tokyo', hour: '2-digit', minute: '2-digit' });
    const recv = later.filter((m) => kindOf(m, myAddrs) === '届いた');
    for (const it of items.filter((x) => x.text.includes(id))) {
      const sent = later.filter((m) => kindOf(m, myAddrs) === '送った' && !it.text.includes(hhmm(m.internalDate)));
      if (sent.length) flag(it, `リンク先の後に送信済みがある（${sent.map((m) => `${fmt(m.internalDate)}「${header(m, 'Subject').slice(0, 30)}」`).join('、')}）。済んでいないか開いて確かめる`);
      if (pending.length) {
        if (promptsSend(it)) flag(it, pendingHint);
        else notes.push(`  ${it.line}行: ${pendingHint}`);
      }
      const unread = recv.filter((m) => !it.text.includes(hhmm(m.internalDate)));
      const who = (m) => header(m, 'From').replace(/<.*>/, '').trim() || header(m, 'From').replace(/[<>]/g, '');
      if (unread.length) notes.push(`  ${it.line}行: リンク先の後に続報がある（${unread.map((m) => `${fmt(m.internalDate)} ${who(m)}`).join('、')}）`);
    }
  }
}

if (notes.length) console.log(`ℹ 続報・直した参照（中身を読んで行を直す）:\n${notes.join('\n')}`);
// 4. これから来る期限が today.md に載っているか。candidates.json は collect.mjs の出力
try {
  const cand = JSON.parse(readFileSync(INST.file('data', 'candidates.json'), 'utf8'));
  const seen = new Set(items.filter((x) => x.section !== FORECAST).flatMap((x) => refsOf(x.text).map((r) => `${r.path}:${r.n}`)));
  // 項目がメールの代わりに台帳だけを参照していても、予約した返信をもう一度促さない。
  const reserved = new Set((cand.mailState?.ledgerRows ?? []).filter((r) => r.scheduledIds?.length)
    .map((r) => `${r.path}:${r.line}`));
  for (const it of items) {
    if (!promptsSend(it) || it.section === FORECAST || /#all\/[0-9a-f]{16}/.test(it.text)) continue;
    if (refsOf(it.text).some((r) => reserved.has(`${r.path}:${r.n}`))) flag(it, pendingHint);
  }
  // 複数の期日がある行は、参照の有無だけでは一部の欠落を見逃す。締切の番号参照もたどる。
  const byNo = new Map(items.filter((it) => TODO_SECTIONS.includes(it.section) && /^\d+\./.test(it.text))
    .map((it) => [parseInt(it.text, 10), refsOf(it.text)]));
  const listed = new Set();
  for (const it of items) {
    const entry = deadlineEntry(it.section, it.text);
    if (!entry) continue;
    const refs = [...refsOf(entry.target), ...itemNumbers(entry.target).flatMap((n) => byNo.get(n) ?? [])];
    for (const r of refs) listed.add(`${r.path}:${r.n}@${entry.md}`);
  }
  const upcoming = (cand.ledgers?.upcoming ?? []).filter((u) => u.deadline?.kind === 'external');
  if (INST.cfg.features.actionsOnly) {
    for (const r of overdueReview(cand, items)) if (r.missing)
      alerts.push('期限超過の参照なし ' + r.deadline.ymd + ' ' + r.path + ':' + r.line + ' 本人の行動または掲載対象外の理由を確認');
  }
  const counts = new Map();
  for (const u of [...upcoming, ...(cand.ledgers?.overdue ?? [])]) {
    const key = `${u.path}:${u.line}`;
    counts.set(key, (counts.get(key) ?? 0) + 1);
  }
  for (const u of upcoming) {
    const key = `${u.path}:${u.line}`;
    if (!seen.has(key) || (counts.get(key) > 1 && !listed.has(`${key}@${u.deadline.ymd.slice(5)}`))) {
      problems.push(`  期限 ${u.deadline.ymd} の行が today.md に無い: ${u.path} ${u.line}行 ${u.text.replace(/\*\*/g, '').slice(0, 40)}`);
    }
  }
  // 6. 返していない受信を引く台帳の行（ledgers.ballReturned）。同じ台帳の行に ID が複数あれば1回だけ言う
  const told = new Set();
  for (const b of cand.ledgers?.ballReturned || []) {
    const key = `${b.path}:${b.line}`;
    if (seen.has(key) || told.has(key)) continue;
    told.add(key);
    problems.push(`  返していない受信（${b.mail.from.replace(/<.*>/, '').replace(/"/g, '').trim()}「${b.mail.subject.slice(0, 24)}」）を引く行が today.md に無い: ${b.path} ${b.line}行 ${b.text.replace(/\*\*/g, '').slice(0, 40)}`);
  }
  // 8. 返事が抜けてはならないメールボックスの通（cover）。読めなかったメールボックスも止める
  const whole = lines.join('\n');
  for (const cfg of INST.cfg.mailFiles.filter((m) => m.cover)) {
    const f = (cand.mailFiles || []).find((m) => m.label === cfg.label);
    if (!f?.found) { problems.push(`  ${cfg.label} のメールを読めていない（collect.mjs の警告）。返事の抜けを点検できないので、書き出しと受け渡しを直してから作り直す`); continue; }
    for (const m of f.pending || []) {
      if (!mentions(whole, m)) problems.push(`  ${cfg.label} 宛でまだ誰も返していない通が today.md に無い: ${m.date} ${(m.from || '').slice(0, 16)}「${(m.subject || '').slice(0, 30)}」 ${m.link}`);
    }
  }
} catch (e) { alerts.push('期限の漏れを点検できない ' + e.message); }

// 6. 業務量（docs/design.md「業務量」）。「やること」の各項目の見積（項目名の行の「約30分」「約1時間30分」）の合計が、
//    載せる量の上限（candidates.json の capacity。2日分）に収まっているか。【期限超過】は外せないので、
//    それだけで超えるなら注意に留める
// 7. 意識しておく案件（docs/design.md「意識しておく案件」）。節が「やること」の直下にあり、keep-in-mind.md の全案件が載っているか
try {
  const cand = JSON.parse(readFileSync(INST.file('data', 'candidates.json'), 'utf8'));
  const secs = [];
  let sec = '';
  lines.forEach((text) => { const h = text.match(/^## (.+)$/); if (h) { sec = h[1].trim(); secs.push(sec); } });
  const heads = items.filter((x) => TODO_SECTIONS.includes(x.section));
  // 見積は「約30分」「約1時間30分」と、2分で済む群の「（2分）」（docs/design.md「今日の順の付け方」）
  // 見積を書く運用は features.workload の使い手だけ（使わない使い手の today.md は見積を持たない）
  const cap = INST.cfg.features.workload ? cand.capacity?.assignableMinutes : null;
  let sum = 0, forced = 0;
  for (const it of INST.cfg.features.workload ? heads : []) {
    const m = minutesOf(it.text);
    if (m == null) { flag(it, '見積が無い。項目名の行に「約30分」「約1時間30分」の形で所要時間を書く'); continue; }
    sum += m;
    if (it.text.includes('【期限超過】')) forced += m;
  }
  if (!INST.cfg.features.fitToday && cap != null && sum > cap) {
    const msg = `  「やること」「2分で済むこと」の見積の合計 ${sum} 分が上限 ${cap} 分（${cand.capacity.days} 日分）を超えている`;
    if (forced >= cap) console.log(`ℹ${msg}（【期限超過】だけで ${forced} 分。外す相談・期日の交渉を「やること」に入れる）`);
    else problems.push(`${msg}。優先度の低い項目を外す（外した項目は台帳に残る）`);
  }
  const keep = cand.keepInMind;
  if (keep?.found && keep.items.length) {
    const i = secs.indexOf('意識しておく案件');
    if (i === -1) problems.push('  「意識しておく案件」の節が無い（keep-in-mind.md の案件を「やること」「2分で済むこと」の直下に優先順で出す）');
    else {
      const above = secs.includes(QUICK) ? QUICK : 'やること';
      if (secs[i - 1] !== above) problems.push(`  「意識しておく案件」の節を「${above}」の直下に置く`);
      const body = items.filter((x) => x.section === '意識しておく案件').map((x) => x.text).join('\n');
      for (const k of keep.items) if (!body.includes(k.title)) problems.push(`  意識しておく案件「${k.title}」が節に無い`);
    }
  }
} catch (e) { console.log(`ℹ candidates.json を読めず、業務量と意識しておく案件を点検していない: ${e.message}`); }

// 8. 構成（docs/design.md「構成」「受信トレイと下書きの節」「今日の見立て」）
{
  const FEAT = INST.cfg.features;
  const LAY = INST.cfg.todayLayout;
  const todoItems = items.filter((x) => TODO_SECTIONS.includes(x.section));
  // 番号は節をまたいで通しで一意（今日の見立ては番号で項目を指す）
  const nums = new Map();
  for (const it of todoItems) {
    const m = it.text.match(/^(\d+)\. /);
    if (!m) continue;
    const n = Number(m[1]);
    if (nums.has(n)) flag(it, `番号 ${n} が ${nums.get(n).line}行と重なる（番号は節をまたいで通しで一意にする）`);
    else nums.set(n, it);
  }
  // 項目名に加えて、直下の箇条も着手順の照合と案件の見直しに使う。
  const itemBody = (it) => {
    let end = it.line;
    while (end < lines.length && /^\s+(-|\d+\.) /.test(lines[end])) end++;
    return lines.slice(it.line - 1, end).join('\n');
  };
  const timesOf = (text) => [...text.matchAll(/(?<!\d)(?:[01]?\d|2[0-3]):[0-5]\d(?!\d)/g)].map(([time]) => time.padStart(5, '0'));
  const indexes = ['今日の予定', '直近の締切', '先の締切', '予定の重なり', '他人ボール', '今日着手する', '意識しておく案件'];
  for (const it of items.filter((x) => indexes.some((s) => x.section.startsWith(s)))) {
    const refs = new Set(itemNumbers(it.text));
    for (const n of refs) if (!nums.has(n)) flag(it, '（No.' + n + '）に当たる項目が今日の一覧に無い');
    // 同じ予定から指す複数の項目に開始時刻もあれば、同じ節の中で分かれた準備も拾う。
    if (!it.section.startsWith('今日の予定') || refs.size < 2) continue;
    const start = timesOf(it.text)[0];
    const matches = [...refs].filter((n) => nums.has(n) && timesOf(itemBody(nums.get(n))).includes(start));
    if (matches.length > 1) console.log('ℹ ' + it.line + '行の予定と開始時刻が一致（No.' + matches.join('・') + '）。同じ案件なら1項目にまとめる');
  }
  // 相手と時刻だけでは同一案件とは限らない。節をまたぐ候補だけを示し、自動でまとめない。
  const meetings = new Map();
  for (const it of nums.values()) {
    const body = stripLinks(itemBody(it)).normalize('NFKC');
    const names = [...body.matchAll(/(?:[一-龥々ァ-ヶーA-Za-z]{1,20}(?=\s*(?:さん|先生|様))|[\w.+-]+@[\w.-]+\.\w+)/g)];
    const times = timesOf(body);
    for (const [who] of names) for (const time of times) {
      const key = who + ' ' + time;
      if (!meetings.has(key)) meetings.set(key, new Set());
      meetings.get(key).add(it);
    }
  }
  for (const group of meetings.values()) {
    if (new Set([...group].map((it) => it.section)).size < 2) continue;
    const where = [...group].map((it) => it.line + '行（' + it.section + '）').join('・');
    console.log('ℹ ' + where + 'で相手と時刻が一致。同じ案件なら1項目にまとめる');
  }
  // 同じ出所（台帳の行・Gmail の通）を2つの項目に書かない。二重表記になり、片方だけが直されてずれる
  const keyOwner = new Map();
  for (const it of todoItems) {
    const keys = new Set([
      ...refsOf(it.text).map((r) => `${r.path}:${r.n}`),
      ...[...it.text.matchAll(/#all\/([0-9a-f]{16})/g)].map((m) => `gmail:${m[1]}`),
    ]);
    for (const k of keys) {
      const o = keyOwner.get(k);
      if (o && o !== it) flag(it, `${o.line}行（${o.section}）と同じ出所（${k.replace(/^gmail:/, 'メール ')}）。1つの項目にまとめる`);
      else keyOwner.set(k, it);
    }
  }

  if (FEAT.mailSections) {
    for (const [sec, max] of [[INBOX, LAY.inboxMax], [DRAFTS, LAY.draftsMax]]) {
      const n = todoItems.filter((x) => x.section === sec && /^\d+\. /.test(x.text)).length;
      if (n > max) problems.push(`  「${sec}」の項目が ${n} 件で上限 ${max} 件を超えている。重要度の低いものを外し、末尾に「ほか N 件・約〇分。受信トレイ（下書き）に残る」と1行で書く`);
    }
  }
  // 節の並び：今日の見立て → 受信トレイ → 下書き → やること → 2分で済むこと
  const order = [FORECAST, INBOX, DRAFTS, 'やること', QUICK];
  const present = lines.filter((l) => l.startsWith('## ')).map((l) => canonSection(l.slice(3).trim()));
  const ranks = present.map((t) => order.indexOf(t)).filter((r) => r !== -1);
  if (ranks.some((r, i) => i && r < ranks[i - 1])) problems.push(`  節の並びが「${order.join('」→「')}」の順になっていない`);
  if (FEAT.forecast && (!FEAT.actionsOnly || nums.size) && present[0] !== FORECAST) problems.push(`  先頭の節が「${FORECAST}」になっていない`);

  // 置き場：下書きがあれば「下書き」、なければ受信トレイに残っていれば「受信トレイ」、どちらでもなければ「やること」「2分で済むこと」
  if (FEAT.mailSections && GMAIL) {
    let token = null;
    try { token = await accessToken(); } catch (e) { problems.push(`  Gmail の認証に失敗したため、受信トレイ・下書きの置き場を点検していない: ${e.message}`); }
    if (token) {
      const get = async (path) => {
        const r = await fetch(`https://gmail.googleapis.com/gmail/v1/users/me/${path}`, { headers: { Authorization: `Bearer ${token}` } });
        return r.ok ? r.json() : null;
      };
      const ID = /(?<![0-9a-f])([0-9a-f]{16})(?![0-9a-f])/g;
      // 項目が自分のリンクで指す通（出所）と、台帳の行が引く通（文脈。同じ件の別の通や下書きが紛れうるので、ここでは注意にとどめる）
      const ownIds = (it) => [...new Set([...it.text.matchAll(/#(?:all\/|drafts\?compose=)([0-9a-f]{16})/g)].map((m) => m[1]))];
      const ledgerIds = (it) => {
        const out = new Set();
        for (const { path, n } of refsOf(it.text)) {
          const f = resolve(path);
          const row = f ? readFileSync(f, 'utf8').split(/\r?\n/)[n - 1] : null;
          if (row && /^\s*- \[[ !]\]/.test(row)) for (const m of row.matchAll(ID)) out.add(m[1]);
        }
        return [...out];
      };
      const cache = new Map();
      const stateOf = (id) => {
        if (!cache.has(id)) {
          cache.set(id, (async () => {
            const msg = await get(`messages/${id}?format=minimal`);
            if (!msg) return null;
            const th = await get(`threads/${msg.threadId}?format=minimal`);
            const lab = msg.labelIds || [];
            return { inbox: lab.includes('INBOX'), draft: lab.includes('DRAFT') || (th?.messages || []).some((m) => (m.labelIds || []).includes('DRAFT')) };
          })());
        }
        return cache.get(id);
      };
      const targets = todoItems.filter((x) => /^\d+\. /.test(x.text)).map((it) => ({ it, own: ownIds(it) }));
      const hints = [];
      for (let i = 0; i < targets.length; i += 5) {
        await Promise.all(targets.slice(i, i + 5).map(async ({ it, own }) => {
          const st = (await Promise.all(own.map(stateOf))).filter(Boolean);
          if (!st.length) {
            // 自分のリンクが無い項目は、台帳の行が引く通を参考に見る
            if (it.section === DRAFTS || it.section === INBOX) return;
            const ls = (await Promise.all(ledgerIds(it).map(stateOf))).filter(Boolean);
            if (ls.some((x) => x.draft)) hints.push(`  ${it.line}行（${it.section}）: 台帳の行が引く通に下書きがある。この項目が下書きを送る件なら「下書き」の節へ移す`);
            else if (ls.some((x) => x.inbox)) hints.push(`  ${it.line}行（${it.section}）: 台帳の行が引く通が受信トレイに残っている。この項目がそのメールへの対応なら「受信トレイ」の節へ移す`);
            return;
          }
          const draft = st.some((x) => x.draft);
          const inbox = st.some((x) => x.inbox);
          if (it.section === DRAFTS && !draft) flag(it, 'Gmail に下書きが無い（送った・捨てた）。済んでいないかを確かめ、残る action だけを「やること」へ置く');
          else if (it.section === INBOX && draft) flag(it, '下書きがある。「下書き」の節へ移す');
          else if (it.section === INBOX && !inbox) flag(it, '受信トレイに残っていない（アーカイブ済み）。済んでいないかを確かめ、残る action だけを「やること」へ置く');
          else if (it.section !== DRAFTS && it.section !== INBOX) {
            if (draft) flag(it, '下書きがある。「下書き」の節へ移す（「やること」に重ねて書かない）');
            else if (inbox) flag(it, 'メールが受信トレイに残っている。「受信トレイ」の節へ移す（「やること」に重ねて書かない）');
          }
        }));
      }
      if (hints.length) notes.push(...hints.slice(0, 8), ...(hints.length > 8 ? [`  ほか ${hints.length - 8} 件`] : []));
    }
  }

  // 「今日着手する」が番号で指した項目も Plan: の照合に含める。
  try {
    const plan = JSON.parse(readFileSync(INST.file('data', 'candidates.json'), 'utf8')).kyo?.plan;
    if (plan?.found) {
      const at = lines.findIndex((l) => l.startsWith('## ') && l.slice(3).trim().startsWith('今日着手する'));
      if (at === -1) problems.push('  作業用の文書に Plan: があるのに、「今日着手する」の節が無い。使い手の順に項目を番号で指す');
      else {
        let end = at + 1;
        while (end < lines.length && !lines[end].startsWith('## ')) end++;
        const entries = lines.slice(at + 1, end);
        const targets = entries.flatMap(itemNumbers).map((n) => nums.get(n)).filter(Boolean);
        const body = [...entries, ...targets.map(itemBody)].join('\n');
        for (const t of plan.lines) if (!body.includes(t.slice(0, 12))) problems.push(`  「今日着手する」に Plan: の行が無い: ${t.slice(0, 30)}`);
      }
    }
  } catch { /* candidates.json が無ければ見ない */ }

  // 今日の見立て：件数・理由の種類・項目への参照・記録の有無
  if (FEAT.forecast && (!FEAT.actionsOnly || nums.size)) {
    const fc = parseForecast(lines);
    if (!fc.found) problems.push(`  「${FORECAST}」の節が無い（design.md「今日の見立て」。init が作る）`);
    else {
      const at = (x) => ({ line: x.line, section: FORECAST });
      for (const group of ['start', 'decide']) {
        const g = fc.items.filter((x) => x.group === group);
        if (g.length > LAY.forecastMax) problems.push(`  「${FORECAST}」の${group === 'start' ? '着手する見込み' : '決めておくこと'}が ${g.length} 件で上限 ${LAY.forecastMax} 件を超えている`);
      }
      if (!fc.items.some((x) => x.group === 'start')) problems.push(`  「${FORECAST}」に着手する見込みの項目が無い`);
      const forecastLines = new Map();
      for (const x of fc.items) {
        for (const n of new Set(x.nums)) {
          if (forecastLines.has(n)) console.log('ℹ 見立ての' + forecastLines.get(n) + '行と' + x.line + '行は同じ番号（No.' + n + '）を指す。1行にまとめる');
          else forecastLines.set(n, x.line);
        }
        if (!x.kind) flag(at(x), '理由［種類］： が無い。種類は ' + REASON_KINDS.join('・'));
        else if (!REASON_KINDS.includes(x.kind)) flag(at(x), `理由の種類「${x.kind}」は決まりに無い。${REASON_KINDS.join('・')} のどれか`);
        for (const n of x.nums) if (!nums.has(n)) flag(at(x), `（No.${n}）に当たる項目が今日の一覧に無い`);
        if (!x.nums.length && !refsOf(x.text).length && !/#all\//.test(x.text)) flag(at(x), '項目への参照（No.N）が無い。答え合わせで実績と突き合わせられない');
      }
      const ymd = ymdIn(lines[0]);
      if (ymd && !existsSync(INST.file('predictions', `${ymd}.md`))) problems.push(`  predictions/${ymd}.md が無い。predictions.mjs record で見立てを控える（朝の時点の見立てを答え合わせに残すため）`);
    }
  }
}
if (!problems.length && render) {
  if (readFileSync(target, 'utf8') !== source) throw new Error('点検中に作業稿が変わった。再点検する');
  if (displayOf(INST, source) !== visible) throw new Error('点検中に持ち時間が変わった。再点検する');
  writeFileSync(viewFile(INST), visible);
}
for (const a of alerts) console.warn('⚠ ' + a);
if (!problems.length) {
  console.log(items.length + ' 行を点検した。' + (alerts.length ? '要確認 ' + alerts.length + ' 件' : '台帳の参照・メールのスレッド・出所に問題なし'));
  process.exit(0);
}
console.log(`⚠ 済んでいないかを確かめる必要がある項目:\n${problems.join('\n')}`);
process.exit(1);
