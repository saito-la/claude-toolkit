#!/usr/bin/env node
/**
 * deadline-tasks.mjs — today.md に載った外部の期日を、Google Tasks のタスクとして予定表に載せる
 *
 * 外部から決められた期日だけを載せる（docs/design.md「期日を予定表に載せる」）。何を today.md に載せるかは
 * today.md を書くときに判断済みなので、ここでは選び直さない。タスクは持ち主にしか見えず、共有・公開している
 * 予定表には出ない。2w Schedule には doc-2w.mjs がこのタスクを「締切」の行として各日の先頭に入れる。
 *
 * Usage（インスタンスのフォルダで実行する）:
 *   node deadline-tasks.mjs                   # dry-run（足すタスクを表示するだけ）
 *   node deadline-tasks.mjs --apply
 *   node deadline-tasks.mjs --reopen [--apply] # 完了済みのうち today.md がまだ指しているものを未完了に戻す
 *
 * 足すもの：
 *   - 「直近の締切」「先の締切」の行
 *   - 番号付きの項目が参照する台帳の外部の期日（data/candidates.json の ledgers.upcoming）。締切の節からの番号参照は重ねて数えない
 *   - 同じ期日・同じ台帳の行のタスクが既にあれば足さない（完了済みも含む。使い手が予定表で完了にしたものを戻さない）
 * 一覧からの消失は完了の証拠にならない。鍵は同じ台帳・同じ日の複数の行をまとめるため、
 * 1行の完了からもタスク全体の完了は判断できない。完了は使い手が予定表で付ける。
 * --reopen は、締切の節しか見ていなかった版（2026-11-08〜11-18）が「やること」へ移った行を完了にしたものを戻すためにある。
 * 使い手が予定表で完了にしたタスクとは区別できないので、dry-run の一覧（完了にした時刻つき）を見て使い手が決める。
 *
 * 設定は deadlineTasks（credential が無ければ何もしない）。README.md「3. 設定」。
 * --apply で最後まで通ったら data/steps.json に控える（lib/steps.mjs。--reopen は控えない）。
 */
import { readFileSync, existsSync } from 'fs';
import { instance } from './lib/instance.mjs';
import { refsOf, deadlineEntry, TODO_SECTIONS, canonSection } from './today-refs.mjs';
import { itemNumbers, numberedItems } from './lib/forecast.mjs';
import { tasksToken, findList, listTasks, insertTask, reopenTask, dueOf, keyOf, KEY_PREFIX } from './lib/tasks.mjs';
import { markStep } from './lib/steps.mjs';

const INST = instance();
const CFG = INST.cfg.deadlineTasks;
const APPLY = process.argv.includes('--apply');
const REOPEN = process.argv.includes('--reopen');

if (!CFG?.credential) {
  console.log('deadlineTasks.credential が無いので、締切をタスクに載せない（README.md「3. 設定」）');
  process.exit(0);
}

const today = new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Tokyo', year: 'numeric', month: '2-digit', day: '2-digit' }).format(new Date());
const daysBetween = (a, b) => Math.round((Date.parse(b) - Date.parse(a)) / 86_400_000);
// 年の無い M/D には、今日から前後半年で最も近い年を補う（collect.mjs と同じ読み方）
function ymdOf(mo, d) {
  const ty = Number(today.slice(0, 4));
  return [ty - 1, ty, ty + 1].map((y) => `${y}-${String(mo).padStart(2, '0')}-${String(d).padStart(2, '0')}`)
    .sort((a, b) => Math.abs(daysBetween(today, a)) - Math.abs(daysBetween(today, b)))[0];
}
const clean = (t) => t.replace(/\[([^\]]*)\]\([^)]*\)/g, '').replace(/‹[^›]*›/g, '').replace(/\*\*/g, '').replace(/\s+/g, ' ').trim();
// 「やること」の行から題名を作る。番号・【期限超過】などの札・見積（約10分）・句点を外す
const titleOfTodo = (line) => clean(line).replace(/^(\d+\.|-)\s*/, '').replace(/【[^】]*】/g, '').replace(/（約[^）]*）/g, '').replace(/。$/, '').trim();

// ── today.md を読む ─────────────────────────────────────
import { checkedSource } from './lib/today-actions.mjs';
const text = checkedSource(INST);
const head = text.match(/^# .*?(\d{4}-\d{2}-\d{2})/m)?.[1];
if (head !== today) {
  console.error(`❌ today.md の日付（${head ?? '読めない'}）が今日（${today}）でない。今日の today.md を作ってから流す`);
  process.exit(1);
}

// 台帳の行 → 外部の期日。candidates.json が今日のものでなければ null（行を期日に引けない）
let duesOfLine = null;
const candPath = INST.file('data', 'candidates.json');
if (existsSync(candPath)) {
  const c = JSON.parse(readFileSync(candPath, 'utf8'));
  if (c.today === today) {
    duesOfLine = new Map();
    for (const r of [...(c.ledgers?.overdue ?? []), ...(c.ledgers?.upcoming ?? [])]) {
      if (r.deadline?.kind !== 'external') continue;
      const key = `${r.path}:${r.line}`;
      if (!duesOfLine.has(key)) duesOfLine.set(key, new Set());
      duesOfLine.get(key).add(r.deadline.ymd);
    }
  }
}
if (!duesOfLine) console.log(`⚠ data/candidates.json が今日（${today}）のものでない。「やること」の期日は足さない`);

const datesOf = (r) => [...(duesOfLine?.get(`${r.path}:${r.n}`) ?? [])];
const wanted = [];
const fromTodos = [];
const named = new Set();
const add = (w) => {
  // 同じ台帳・同じ期日の行が2つ以上あれば1件のタスクにまとめる
  const same = wanted.find((x) => x.key === w.key);
  if (!same) wanted.push(w);
  else if (!same.title.includes(w.title)) same.title += ` ／ ${w.title}`;
};
const liveKeys = new Set(); // today.md のどこかが指している鍵
const refPaths = new Set(); // today.md のどこかが指している台帳
const lines = text.split('\n');
const byNo = new Map(numberedItems(lines, canonSection, TODO_SECTIONS).map((i) => [i.n, lines[i.line - 1]]));
let section = '';
for (const line of lines) {
  const h = line.match(/^## (.+)$/);
  if (h) { section = canonSection(h[1].trim()); continue; }
  const refs = refsOf(line);
  for (const r of refs) {
    refPaths.add(r.path);
    for (const due of datesOf(r)) {
      const key = `${r.path}@${due}`;
      liveKeys.add(key);
      if (TODO_SECTIONS.includes(section) && due >= today) fromTodos.push({ due, title: titleOfTodo(line), key, ref: r });
    }
  }
  const entry = deadlineEntry(section, line);
  if (!entry) continue;
  const { md, time, target } = entry;
  let action = clean(target);
  // 番号だけの締切は、台帳から既に拾う期日を除き、参照先の項目名で登録する。
  if (/^（No\.\d+）$/.test(target)) {
    const row = byNo.get(itemNumbers(target)[0]);
    if (!row) throw new Error('締切の参照先が無い: ' + target);
    const sources = refsOf(row);
    if (sources.some((r) => datesOf(r).some((due) => due.slice(5) === md))) continue;
    if (!duesOfLine && sources.length) continue;
    action = titleOfTodo(row);
  }
  const ref = refs[0];
  // 台帳に年付きで書いた期日があればその年を採る（半年より先の M/D を前の年に読まないため）
  const fromLedger = ref && datesOf(ref).find((d) => d.slice(5) === md);
  const due = fromLedger ?? ymdOf(...md.split('-').map(Number));
  // 鍵は台帳のパスと期日。行番号は台帳の編集でずれ、文言は毎日書き直されるので鍵にしない
  const key = ref ? `${ref.path}@${due}` : `${due} ${action.slice(0, 30)}`;
  liveKeys.add(key);
  if (ref) named.add(`${ref.path}:${ref.n}@${due}`);
  add({ due, title: time ? `${action}（${time}）` : action, key, ref });
}
// 同じ行でも期日ごとに行動が違う。締切の節に行動が明記されていればその題名を優先する。
for (const w of fromTodos) {
  if (!named.has(`${w.ref.path}:${w.ref.n}@${w.due}`)) add(w);
}
// 鍵が today.md のどこかに残っているか。candidates.json が古ければ、台帳がどこかで参照されていれば残っているとみなす
const isLive = (key) => liveKeys.has(key) || (!duesOfLine && refPaths.has(key.split('@')[0]));

// ── タスクと突き合わせる ─────────────────────────────────
const token = await tasksToken(CFG.credential);
const listId = await findList(token, CFG.list, { create: APPLY && !REOPEN });
const tasks = listId ? await listTasks(token, listId) : [];
const ours = tasks.filter(keyOf);

if (REOPEN) {
  const toReopen = ours.filter((t) => t.status === 'completed' && dueOf(t) >= today && isLive(keyOf(t)));
  console.log(`📌 完了済みのうち today.md がまだ指しているもの ${toReopen.length} 件`);
  for (const t of toReopen) console.log(`  ↺ ${dueOf(t)} ${t.title}（完了 ${t.completed ?? '?'}）`);
  if (!toReopen.length) process.exit(0);
  if (!APPLY) { console.log('\n（dry-run。戻すには --reopen --apply）'); process.exit(0); }
  for (const t of toReopen) await reopenTask(token, listId, t.id);
  console.log(`✅ ${toReopen.length} 件を未完了に戻した`);
  process.exit(0);
}

const byKey = new Map(ours.map((t) => [keyOf(t), t]));
const toAdd = wanted.filter((w) => !byKey.has(w.key) && w.due >= today);

console.log(`📌 載せる期日 ${wanted.length} 件 / タスクリスト「${CFG.list}」${listId ? `${tasks.length} 件` : '（まだ無い）'}`);
for (const w of toAdd) console.log(`  + ${w.due} ${w.title}`);
if (!toAdd.length) { console.log('✅ 変更なし'); if (APPLY) markStep('tasks'); process.exit(0); }
if (!APPLY) { console.log('\n（dry-run。書き込むには --apply）'); process.exit(0); }

for (const w of toAdd) {
  const notes = [
    w.ref ? `台帳：${w.ref.path}:${w.ref.n}` : null,
    `${KEY_PREFIX}${w.key}`,
    '（assistant の deadline-tasks.mjs が today.md から作った）',
  ].filter(Boolean).join('\n');
  await insertTask(token, listId, { title: w.title, notes, due: w.due });
}
markStep('tasks');
console.log(`✅ タスクを ${toAdd.length} 件足した`);
