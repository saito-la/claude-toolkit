#!/usr/bin/env node
/**
 * 今日の見立て（today.md の先頭の節）の根拠の材料・記録・答え合わせ・当たり率の集計。
 * 設定の features.forecast が true の使い手だけが使う。仕様の正本は ../docs/design.md「今日の見立て」「記録と答え合わせ」。
 *
 *   node <エンジン>/scripts/predictions.mjs signals              # 見立ての根拠に使う入力を出す（init で today.md を書く前）
 *   node <エンジン>/scripts/predictions.mjs record [--force]     # today.md の見立てを predictions/YYYY-MM-DD.md に控える（init で today.md を書いた後）
 *   node <エンジン>/scripts/predictions.mjs check [--date D]     # 控えの未回答の日を、実績と突き合わせて答え合わせを書く（init の最初）
 *   node <エンジン>/scripts/predictions.mjs report [--month YYYY-MM | --all]   # 理由の種類ごとの当たり率
 *
 * 出力はインスタンスのフォルダの predictions/（YYYY-MM-DD.md と accuracy.csv）だけ。エンジンのフォルダには書かない。
 * 見立ては朝の時点の情報で決めたものを比べるので、record は既にある日の控えを書き換えない（update で today.md を直しても控えは動かない。--force のときだけ）。
 * 実績は機械で読める痕跡だけを使い、使い手に聞かない：閉じた台帳の行（data/closed.csv。close-items.mjs が書く）、送信済み
 * （data/candidates.json の sent）、プロジェクトの commit（使い手の著者名）、やったことの控え（data/done-YYYYMMDD.txt。doc-done.mjs が書く）、
 * セッションの記録（設定の sessions.command）。使い手が「今日着手する」の節を書いた日は、それを正解データとして最優先に使う。
 */
import { readFileSync, writeFileSync, existsSync, mkdirSync, readdirSync, rmSync } from 'fs';
import { execFileSync, execSync } from 'child_process';
import { basename, join } from 'path';
import { instance, requireFeature, PROJECTS } from './lib/instance.mjs';
import { refsOf, projectOf, TODO_SECTIONS, canonSection, FORECAST } from './today-refs.mjs';
import { parseForecast, numberedItems, itemNumbers, REASON_KINDS } from './lib/forecast.mjs';
import { appendRows, readRows } from './lib/csv.mjs';
import { slashDate, ymdIn } from './lib/ymd.mjs';

import { sourceFile, viewFile } from './lib/today-actions.mjs';
import { decisionLog } from './lib/decision-log.mjs';
const INST = instance();
requireFeature('forecast', '今日の見立て');
const argv = process.argv.slice(2);
const cmd = argv[0];
const opt = (name) => { const i = argv.indexOf(name); return i === -1 ? null : argv[i + 1]; };
const jstDay = (ms = Date.now()) => new Date(ms).toLocaleDateString('sv-SE', { timeZone: 'Asia/Tokyo' });
const addDays = (ymd, n) => jstDay(Date.parse(`${ymd}T12:00:00+09:00`) + n * 86_400_000);
const TODAY = jstDay();
const PRED_DIR = INST.file('predictions');
const predFile = (ymd) => join(PRED_DIR, `${ymd}.md`);
const ACCURACY = join(PRED_DIR, 'accuracy.csv');
const ACC_COLS = ['date', 'no', 'mode', 'reason', 'result', 'evidence', 'gold', 'summary'];
const UNANSWERED = '（翌朝の init が書く）';
const SEP = ' ｜ ';

const readCand = () => { try { return JSON.parse(readFileSync(INST.file('data', 'candidates.json'), 'utf8')); } catch { return null; } };
const stripLinks = (t) => t.replace(/\[([^\]]*)\]\([^)]*\)/g, '').replace(/‹[^›]*›/g, '').replace(/https?:\/\/\S+/g, '').trim();

/** 項目の1行から出所の鍵を引く。ledger=path:n、gmail=ID（threadId に引ければ thread=ID）、project=相対パス */
function keysOf(text, threadOf) {
  const keys = new Set();
  for (const r of refsOf(text)) { keys.add(`ledger=${r.path}:${r.n}`); keys.add(`project=${projectOf(r.path)}`); }
  for (const m of text.matchAll(/#(?:all\/|drafts\?compose=)([0-9a-f]{16})/g)) keys.add(threadOf(m[1]) ? `thread=${threadOf(m[1])}` : `gmail=${m[1]}`);
  for (const m of text.matchAll(/\(pj:\/\/open\?([^)\s]+)\)/g)) { const d = new URLSearchParams(m[1]).get('d'); if (d) keys.add(`project=${d}`); }
  return keys;
}

/** candidates.json の mailState などから、Gmail の通の ID → threadId を引く関数 */
function threadResolver(cand) {
  const map = new Map();
  for (const m of cand?.gmail?.messages || []) map.set(m.id, m.threadId);
  for (const d of cand?.drafts?.items || []) map.set(d.id, d.threadId);
  for (const m of cand?.sent?.messages || []) map.set(m.id, m.threadId);
  for (const r of cand?.mailState?.ledgerRows || []) map.set(r.id, r.threadId);
  return (id) => map.get(id) || null;
}

// ───────────────────────────── signals ─────────────────────────────
function signals() {
  const cand = readCand();
  if (!cand) { console.error('data/candidates.json が無い。先に collect.mjs を流す'); process.exit(1); }
  const today = cand.today;
  const near = addDays(today, 1);
  const out = [];
  const say = (s) => out.push(s);
  say(`見立ての根拠に使う入力（${today}。理由の種類は ${REASON_KINDS.join('・')}）`);

  const tp = cand.topPriority;
  say(`\n[最優先] ${tp?.found ? `${tp.sections.length} 節` : 'なし'}`);
  for (const s of tp?.sections || []) say(`  - ${s.title || s.heading || '(題名なし)'}${s.hasCondition ? '（条件付き。今日満たすか確かめる）' : ''}`);

  const due = (cand.ledgers?.upcoming || []).filter((u) => u.deadline?.kind !== 'self' && u.deadline.ymd <= near);
  say(`\n[締切] 今日・明日が期日の行 ${due.length} 件`);
  for (const u of due) say(`  - ${u.deadline.ymd} ${u.path}:${u.line} ${stripLinks(u.text).slice(0, 50)}`);
  const over = (cand.ledgers?.overdue || []).filter((o) => o.deadline?.kind !== 'self');
  say(`[期限超過] ${over.length} 件（外部の期日だけ）`);
  for (const o of over.slice(0, 8)) say(`  - ${o.deadline.ymd} ${o.path}:${o.line} ${stripLinks(o.text).slice(0, 50)}`);
  if (over.length > 8) say(`  - ほか ${over.length - 8} 件`);

  const appts = (cand.calendar?.timed || []).filter((e) => e.kind === 'appointment');
  say(`\n[予定直結] 今日の予定 ${appts.length} 件・明後日までの予定のうち準備の要るもの`);
  for (const e of appts) say(`  - 今日 ${e.start}-${e.end} ${e.title}`);
  const soon = (cand.calendar?.upcoming || []).filter((e) => e.date <= addDays(today, 2));
  for (const e of soon) say(`  - ${e.date.slice(5)} ${e.start || '終日'} ${e.title}${e.prep ? '（話す側の可能性。準備の行があるか）' : ''}`);

  const back = (cand.waiting?.items || []).filter((w) => w.replies?.length);
  say(`\n[ボール戻り] 返事待ちで返事が届いた ${back.length} 件`);
  for (const w of back) say(`  - ${stripLinks(w.text || '').slice(0, 50)}`);
  const ret = cand.ledgers?.ballReturned || [];
  say(`[相手が止まっている] 返していない受信（使い手宛）を引く台帳の行 ${ret.length} 件`);
  for (const b of ret.slice(0, 8)) say(`  - ${b.path}:${b.line} ${String(b.mail.subject).slice(0, 30)}`);

  // 傾向：直近14日に使い手が実際に手を付けたプロジェクト（やったことの控えと閉じた行）
  const since = addDays(today, -14);
  const count = new Map();
  const dataDir = INST.file('data');
  if (existsSync(dataDir)) {
    for (const f of readdirSync(dataDir).filter((x) => /^done-\d{8}\.txt$/.test(x))) {
      const ymd = `${f.slice(5, 9)}-${f.slice(9, 11)}-${f.slice(11, 13)}`;
      if (ymd < since) continue;
      for (const line of readFileSync(join(dataDir, f), 'utf8').split('\n')) {
        const m = line.match(/^・([^：:]+)[：:]/);
        if (m) for (const n of m[1].split(/,\s*|、/)) count.set(n.trim(), (count.get(n.trim()) || 0) + 1);
      }
    }
  }
  for (const r of readRows(INST.file('data', 'closed.csv'))) if (r.date >= since) { const n = basename(projectOf(r.path)); count.set(n, (count.get(n) || 0) + 1); }
  const top = [...count].sort((a, b) => b[1] - a[1]).slice(0, 8);
  say(`\n[傾向] 直近14日に手を付けたプロジェクト（回数順）：${top.length ? top.map(([n, c]) => `${n} ${c}`).join('、') : 'まだ記録なし'}`);
  const acc = readRows(ACCURACY).filter((r) => r.mode === '着手');
  if (acc.length) {
    const by = rateBy(acc);
    say(`[理由の種類ごとの当たり率（記録 ${acc.length} 件）] ${by.map((b) => `${b.reason} ${b.rate == null ? '-' : Math.round(b.rate * 100) + '%'}（${b.n}）`).join('、')}`);
  }
  say('\n上は材料で、見立てそのものではない。件数は着手する見込み・決めておくことそれぞれ最大 ' + INST.cfg.todayLayout.forecastMax + ' 件、理由は種類つきで書く（design.md「今日の見立て」）。');
  console.log(out.join('\n'));
}

// ───────────────────────────── record ─────────────────────────────
function record() {
  const target = sourceFile(INST);
  const lines = readFileSync(target, 'utf8').split('\n');
  const ymd = ymdIn(lines[0]);
  if (!ymd) { console.error('today.md の1行目に日付が無い'); process.exit(1); }
  const file = predFile(ymd);
  if (existsSync(file) && !argv.includes('--force')) { console.log(`predictions/${ymd}.md は既にある。朝の見立てを比べるので書き換えない（--force で書き直す）`); return; }
  const fc = parseForecast(lines);
  if (!fc.found || !fc.items.length) { console.error('today.md に「今日の見立て」の項目が無い'); process.exit(1); }
  const cand = readCand();
  if (cand && cand.today !== ymd) console.log(`⚠ data/candidates.json は ${cand.today} のもの。Gmail の threadId を引けない通は ID のまま控える`);
  const threadOf = threadResolver(cand);
  const byNo = new Map(numberedItems(lines, canonSection, TODO_SECTIONS).map((i) => [i.n, i]));

  const rows = fc.items.map((x, i) => {
    const keys = new Set(keysOf(x.text, threadOf));
    for (const n of x.nums) if (byNo.has(n)) for (const k of keysOf(byNo.get(n).text, threadOf)) keys.add(k);
    const [head, ...rest] = x.text.split(/理由［[^］]+］：/);
    const summary = stripLinks(head).replace(/（No\.[^）]*）/g, '').replace(/[。\s]+$/, '').trim();
    return [`${i + 1}. ${x.group === 'start' ? '着手' : '決めておく'}`, x.kind || 'その他', summary, stripLinks(rest.join('')).trim(), [...keys].join(' ')].join(SEP);
  });
  const text = `# 今日の見立ての記録 ${slashDate(ymd)}

作成日：${slashDate(ymd)}
改訂日：${slashDate(ymd)}

朝の today.md の「今日の見立て」の控え。翌朝の init が実績と突き合わせて、下の「答え合わせ」を書く。1行は「番号. 群 ｜ 理由の種類 ｜ 要旨 ｜ 理由 ｜ 出所の鍵」。出所の鍵は ledger=台帳:行、thread=Gmail のスレッド、project=プロジェクトで、答え合わせが実績と照らす。

## 見立て

${rows.join('\n')}

## 答え合わせ

${UNANSWERED}
`;
  mkdirSync(PRED_DIR, { recursive: true });
  writeFileSync(file, text);
  console.log(`✅ predictions/${ymd}.md に見立て ${rows.length} 件を控えた`);
}

// ───────────────────────────── check ─────────────────────────────
const parsePrediction = (ymd) => {
  const text = readFileSync(predFile(ymd), 'utf8');
  const items = [];
  const sec = text.split(/^## 見立て\s*$/m)[1]?.split(/^## /m)[0] || '';
  for (const l of sec.split('\n')) {
    const p = l.split(SEP);
    const m = p[0]?.match(/^(\d+)\. (着手|決めておく)$/);
    if (m && p.length >= 5) items.push({ no: Number(m[1]), mode: m[2], reason: p[1], summary: p[2], why: p[3], keys: new Set(p[4].split(/\s+/).filter(Boolean)) });
  }
  return { text, items, answered: !text.includes(UNANSWERED) };
};

const gitOut = (cwd, ...a) => { try { return execFileSync('git', a, { cwd, encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'], timeout: 30_000 }).trim(); } catch { return ''; } };

/** その日の最後の today.md から「今日着手する」の節を読む（使い手が付けた着手順。正解データ） */
function goldOf(ymd, threadOf) {
  const end = new Date(Date.parse(`${addDays(ymd, 1)}T00:00:00+09:00`)).toISOString();
  // today.md を作らない設定では、次に作り直すまで残る控えを読む（init は作り直す前に答え合わせをする）
  const rev = INST.cfg.features.todayFile && gitOut(INST.dir, 'log', '--until', end, '-1', '--format=%H', '--', 'today.md');
  let text = rev ? gitOut(INST.dir, 'show', `${rev}:today.md`) : '';
  if (!text && existsSync(viewFile(INST))) text = readFileSync(viewFile(INST), 'utf8');
  // 使い手が朝に書いた Plan: の控え（collect.mjs が data/plan-YYYYMMDD.txt に残す）。出所の鍵の無い行は、要旨の文字の近さで見立てと照らす
  const planFile = INST.file('data', `plan-${ymd.replace(/-/g, '')}.txt`);
  const planLines = existsSync(planFile) ? readFileSync(planFile, 'utf8').split('\n').filter((l) => l.trim()) : [];
  const fromPlan = () => (planLines.length ? planLines.map((t) => ({ text: stripLinks(t), keys: keysOf(t, threadOf) })) : null);
  if (!text || !(text.split('\n')[0] || '').includes(ymd)) return fromPlan();
  const lines = text.split('\n');
  const at = lines.findIndex((l) => l.startsWith('## ') && l.slice(3).trim().startsWith('今日着手する'));
  if (at === -1) return fromPlan();
  const byNo = new Map(numberedItems(lines, canonSection, TODO_SECTIONS).map((i) => [i.n, i.text]));
  const items = [];
  for (let i = at + 1; i < lines.length && !lines[i].startsWith('## '); i++) {
    if (!/^(\d+\.|-)\s/.test(lines[i])) continue;
    const body = lines[i].replace(/^(\d+\.|-)\s+/, '');
    const targets = itemNumbers(body).map((n) => byNo.get(n)).filter(Boolean);
    for (const t of targets.length ? targets : [body]) items.push({ text: stripLinks(t), keys: keysOf(t, threadOf) });
  }
  return items.length ? items : fromPlan();
}

// 文字の2字組の近さ（Jaccard）。Plan: の行と見立ての要旨を、出所の鍵が無いときに照らす
const grams = (t) => { const x = t.replace(/[\s、。（）()「」・：:]/g, ''); return new Set(Array.from({ length: Math.max(0, x.length - 1) }, (_, i) => x.slice(i, i + 2))); };
function similar(a, b) {
  const A = grams(a), B = grams(b);
  if (!A.size || !B.size) return 0;
  let n = 0;
  for (const g of A) if (B.has(g)) n++;
  return n / (A.size + B.size - n);
}
const SIM = 0.2;

// 使い手が画面で「済んだ」とした台帳の行。台帳を閉じるのは翌朝なので、closed.csv の日付では当日の実績にならない
function doneOnScreen(ymd) {
  if (!INST.cfg.decisions.log) return [];
  let log;
  try { log = decisionLog(INST); } catch (e) { console.log(`⚠ 画面の判断の記録を読めない（${e.message}）`); return []; }
  const undone = new Set(log.filter((r) => r.op === 'undo').map((r) => r.target));
  return log.filter((r) => r.op === 'done' && r.day === ymd && !undone.has(r.key)).flatMap((r) => (r.sources || [])
    .map((s) => s.match(/^(\S+\.md) (\d+)行$/)).filter(Boolean)
    .map((m) => ({ date: ymd, path: m[1], line: m[2], evidence: `画面で済んだとした「${r.action}」` })));
}

function actualsOf(ymd, cand, projects) {
  const startMs = Date.parse(`${ymd}T00:00:00+09:00`);
  const endMs = startMs + 86_400_000;
  const closed = readRows(INST.file('data', 'closed.csv')).filter((r) => r.date === ymd);
  closed.push(...doneOnScreen(ymd));
  const sent = (cand?.sent?.messages || []).filter((m) => {
    const t = Date.parse(m.date);
    return !m.scheduled && t >= startMs && t < endMs;
  });
  const doneFile = INST.file('data', `done-${ymd.replace(/-/g, '')}.txt`);
  const doneLines = existsSync(doneFile) ? readFileSync(doneFile, 'utf8').split('\n').filter((l) => l.trim()) : [];
  const touched = new Map(); // project -> 痕跡の種類
  const note = (p, k) => touched.set(p, [...new Set([...(touched.get(p) || []), k])]);
  for (const p of projects) {
    const dir = join(PROJECTS, p);
    if (existsSync(dir)) {
      const email = gitOut(dir, 'config', 'user.email');
      const a = ['log', '--all', '--since', new Date(startMs).toISOString(), '--until', new Date(endMs).toISOString(), '--format=%h', '-n', '1'];
      if (email) a.push(`--author=${email}`);
      a.push('--', '.');
      if (gitOut(dir, ...a)) note(p, 'commit');
    }
    if (doneLines.some((l) => l.includes(basename(p)))) note(p, 'done');
  }
  // セッション：作業ログの無いプロジェクトの依頼の文とセッション数（設定 sessions.command の gaps）。名前が出ていれば痕跡とみなす
  let sessionText = '';
  if (INST.cfg.features.sessions && INST.cfg.sessions?.command) {
    try { sessionText = execSync(`${INST.cfg.sessions.command} gaps --date ${ymd}`, { encoding: 'utf8', timeout: 90_000, stdio: ['ignore', 'pipe', 'ignore'] }); } catch { /* 無ければ使わない */ }
    for (const p of projects) if (sessionText.includes(basename(p))) note(p, 'session');
  }
  return { closed, sent, doneLines, touched, sessionText };
}

function evidenceFor(item, act, threadOf) {
  const ev = [];
  const closedKeys = new Set(act.closed.map((r) => `${r.path}:${r.line}`));
  const closedFiles = new Set(act.closed.map((r) => r.path));
  const sentThreads = new Set(act.sent.map((m) => m.threadId));
  let any = false;
  for (const k of item.keys) {
    any = true;
    const [kind, v] = [k.slice(0, k.indexOf('=')), k.slice(k.indexOf('=') + 1)];
    if (kind === 'ledger') {
      if (closedKeys.has(v)) ev.push('閉じた');
      else if (closedFiles.has(v.replace(/:\d+$/, ''))) ev.push('同じ台帳の別の行を閉じた');
    } else if (kind === 'thread') { if (sentThreads.has(v)) ev.push('送った'); }
    else if (kind === 'gmail') { const t = threadOf(v); if (t && sentThreads.has(t)) ev.push('送った'); }
    else if (kind === 'project') for (const e of act.touched.get(v) || []) ev.push({ commit: 'commit', done: 'やったこと', session: 'セッション' }[e]);
  }
  let uniq = [...new Set(ev)];
  if (uniq.includes('閉じた')) uniq = uniq.filter((e) => e !== '同じ台帳の別の行を閉じた');
  const level = uniq.some((e) => e === '閉じた' || e === '送った') ? '完了' : uniq.length ? '着手' : any ? '外れ' : '未判定';
  return { evidence: uniq, level };
}

function check() {
  const cand = readCand();
  const threadOf = threadResolver(cand);
  let dates;
  if (opt('--date')) dates = [opt('--date')];
  else {
    dates = existsSync(PRED_DIR)
      ? readdirSync(PRED_DIR).filter((f) => /^\d{4}-\d{2}-\d{2}\.md$/.test(f)).map((f) => f.slice(0, 10)).filter((d) => d < TODAY && d >= addDays(TODAY, -7) && !parsePrediction(d).answered).sort()
      : [];
  }
  if (!dates.length) { console.log('答え合わせが要る見立ては無い'); return; }
  for (const ymd of dates) {
    if (!existsSync(predFile(ymd))) { console.log(`predictions/${ymd}.md が無い`); continue; }
    const pred = parsePrediction(ymd);
    if (pred.answered && !argv.includes('--force')) { console.log(`${ymd}：答え合わせ済み（--force で書き直す）`); continue; }
    if (!cand || addDays(cand.today, 0) <= ymd) { console.log(`⚠ ${ymd}：data/candidates.json が当日以前のもの。送信済みを引けないので collect.mjs を流し直してから`); continue; }
    if (addDays(cand.today, -7) > ymd) console.log(`⚠ ${ymd}：送信済みの照会範囲（直近7日）を過ぎている。送信は数えない`);
    const projects = [...new Set(pred.items.flatMap((i) => [...i.keys].filter((k) => k.startsWith('project=')).map((k) => k.slice(8))))];
    const act = actualsOf(ymd, cand, projects);
    const gold = goldOf(ymd, threadOf);
    const goldKeys = new Set((gold || []).flatMap((g) => [...g.keys].filter((k) => !k.startsWith('project='))));

    const results = pred.items.map((it) => {
      const e = evidenceFor(it, act, threadOf);
      let inGold = '';
      if (gold) inGold = [...it.keys].some((k) => goldKeys.has(k)) || gold.some((g) => !g.keys.size && similar(g.text, it.summary) >= SIM) ? 'はい' : 'いいえ';
      // 正解データ（今日着手する）があれば、その含まれ方で当たりを決める。無ければ機械で読める実績
      let level = e.level;
      if (gold && it.mode === '着手' && level !== '未判定') level = inGold === 'はい' ? (e.level === '完了' ? '完了' : '着手') : '外れ';
      return { ...it, level, evidence: e.evidence, inGold };
    });

    // 見立てに無かったが実際にやったこと
    const predKeys = new Set(pred.items.flatMap((i) => [...i.keys]));
    const predProjectNames = new Set(projects.map((p) => basename(p)));
    const extra = [];
    for (const r of act.closed) if (!predKeys.has(`ledger=${r.path}:${r.line}`) && !projects.includes(projectOf(r.path))) extra.push({ kind: '閉じた行', text: `${r.path}:${r.line} ${r.evidence.slice(0, 40)}` });
    const seenThreads = new Set();
    for (const m of act.sent) {
      if (predKeys.has(`thread=${m.threadId}`) || seenThreads.has(m.threadId)) continue;
      seenThreads.add(m.threadId);
      extra.push({ kind: '送信', text: `${String(m.to || '').replace(/<[^>]*>/g, '').slice(0, 24)}へ「${String(m.subject).slice(0, 36)}」` });
    }
    for (const l of act.doneLines) {
      const m = l.match(/^・([^：:]+)[：:](.*)$/);
      if (m && !m[1].split(/,\s*|、/).some((n) => predProjectNames.has(n.trim()))) extra.push({ kind: 'やったこと', text: l.slice(1, 60) });
    }
    for (const g of gold || []) if (g.keys.size ? ![...g.keys].some((k) => predKeys.has(k)) : !pred.items.some((i) => similar(g.text, i.summary) >= SIM)) extra.push({ kind: '今日着手する（使い手の順）', text: g.text.slice(0, 60) });

    // 書く
    const start = results.filter((r) => r.mode === '着手');
    const judged = start.filter((r) => r.level !== '未判定');
    const hits = judged.filter((r) => r.level !== '外れ');
    const nDone = start.filter((r) => r.level === '完了').length;
    const nStarted = start.filter((r) => r.level === '着手').length;
    const body = [
      `答え合わせ日：${slashDate(TODAY)}。正解データ（今日着手する）：${gold ? `あり（${gold.length} 件）` : 'なし。機械で読める実績で判定'}。`,
      `着手する見込み ${start.length} 件のうち、当たり ${hits.length} 件（完了 ${nDone}・着手 ${nStarted}）、外れ ${judged.length - hits.length} 件、未判定 ${start.length - judged.length} 件。`,
      '',
      ...results.map((r) => `- ${r.no}. ${r.level}［${r.reason}］${r.summary}${r.evidence.length ? `：${r.evidence.join('・')}` : ''}${r.inGold ? `（今日着手する：${r.inGold}）` : ''}`),
      '',
      `見立てに無かったが実際にやったこと：${extra.length ? '' : 'なし'}`,
      ...extra.slice(0, 15).map((x) => `- ［${x.kind}］${x.text}`),
      ...(extra.length > 15 ? [`- ほか ${extra.length - 15} 件`] : []),
    ].join('\n');
    const newText = pred.text.replace(/^## 答え合わせ[\s\S]*$/m, `## 答え合わせ\n\n${body}\n`).replace(/^改訂日：.*$/m, `改訂日：${slashDate(TODAY)}`);
    writeFileSync(predFile(ymd), newText);

    // 積む。同じ日を書き直すときは、その日の行を除いてから足す
    const kept = readRows(ACCURACY).filter((r) => r.date !== ymd);
    const rowsOut = [
      ...results.map((r) => ({ date: ymd, no: r.no, mode: r.mode, reason: r.reason, result: r.level, evidence: r.evidence.join('・'), gold: r.inGold, summary: r.summary })),
      ...extra.map((x) => ({ date: ymd, no: '', mode: '', reason: '', result: '見立て外', evidence: x.kind, gold: '', summary: x.text })),
    ];
    writeAll(kept, rowsOut);
    console.log(`✅ ${ymd}：着手する見込み ${start.length} 件、当たり ${hits.length}、外れ ${judged.length - hits.length}、未判定 ${start.length - judged.length}、見立て外 ${extra.length} 件。predictions/${ymd}.md に書いた`);
  }
}

// accuracy.csv を、残す行と新しい行で書き直す（BOM と見出しは appendRows が付ける）
function writeAll(kept, add) {
  mkdirSync(PRED_DIR, { recursive: true });
  rmSync(ACCURACY, { force: true });
  appendRows(ACCURACY, ACC_COLS, [...kept, ...add]);
}

// ───────────────────────────── report ─────────────────────────────
function rateBy(rows) {
  const by = new Map();
  for (const r of rows) {
    if (r.result === '未判定') continue;
    const b = by.get(r.reason) || { reason: r.reason, n: 0, done: 0, started: 0, miss: 0 };
    b.n++;
    if (r.result === '完了') b.done++; else if (r.result === '着手') b.started++; else b.miss++;
    by.set(r.reason, b);
  }
  return [...by.values()].map((b) => ({ ...b, rate: b.n ? (b.done + b.started) / b.n : null })).sort((a, b) => b.n - a.n);
}

function report() {
  const all = readRows(ACCURACY);
  if (!all.length) { console.log('predictions/accuracy.csv がまだ無い（答え合わせが1日も済んでいない）'); return; }
  const month = argv.includes('--all') ? null : (opt('--month') || addDays(`${TODAY.slice(0, 7)}-01`, -1).slice(0, 7));
  const rows = all.filter((r) => !month || r.date.startsWith(month));
  const start = rows.filter((r) => r.mode === '着手');
  const by = rateBy(start);
  const total = by.reduce((n, b) => n + b.n, 0);
  const hit = by.reduce((n, b) => n + b.done + b.started, 0);
  console.log(`見立ての当たり率（${month || '全期間'}。着手する見込みの判定済み ${total} 件、${new Set(rows.map((r) => r.date)).size} 日）`);
  console.log(`全体：${total ? Math.round((hit / total) * 100) : '-'}%（${hit}/${total}）`);
  for (const b of by) {
    const verdict = b.n < 5 ? '件数が少なく、重みは変えない' : b.rate >= 0.6 ? '当たる。重く見る' : b.rate <= 0.3 ? '外れる。軽く見る' : '中間。今のまま';
    console.log(`- ${b.reason}：${Math.round(b.rate * 100)}%（${b.n} 件。完了 ${b.done}・着手 ${b.started}・外れ ${b.miss}）${verdict}`);
  }
  const goldRows = start.filter((r) => r.gold);
  if (goldRows.length) console.log(`今日着手する（正解データ）がある日の当たり ${goldRows.filter((r) => r.gold === 'はい').length}/${goldRows.length}`);
  const extra = rows.filter((r) => r.result === '見立て外');
  const kinds = new Map();
  for (const r of extra) kinds.set(r.evidence, (kinds.get(r.evidence) || 0) + 1);
  console.log(`見立てに無かったが実際にやったこと ${extra.length} 件（${[...kinds].map(([k, n]) => `${k} ${n}`).join('、') || 'なし'}）。多い種類は、見立ての根拠に足りない入力のしるし`);
  console.log('重みは使い手のインスタンスの overview.md「見立ての重み」に、種類ごとの扱い（重く・今のまま・軽く）を書き直す（design.md「記録と答え合わせ」）。');
}

const run = { signals, record, check, report }[cmd];
if (!run) { console.error('使い方: predictions.mjs signals | record [--force] | check [--date D] | report [--month YYYY-MM | --all]'); process.exit(2); }
run();
