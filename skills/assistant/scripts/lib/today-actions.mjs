// 全候補の照合に使う作業稿と、本人に表示する行動を分ける。
import { itemNumbers } from './forecast.mjs';
import { ymdIn } from './ymd.mjs';
import { readFileSync } from 'node:fs';
import { TODO_SECTIONS, canonSection } from '../today-refs.mjs';

export const sourceFile = inst => inst.cfg.features.actionsOnly
  ? inst.file('data', 'today-source.md') : inst.file('today.md');

// 点検を通った一覧。features.todayFile が false なら today.md を作らず、生成端末の data/ にだけ控える（判断の画面・再点検・次回の照合が読む）。
export const viewFile = inst => inst.cfg.features.todayFile
  ? inst.file('today.md') : inst.file('data', 'today-view.md');
export const viewName = inst => inst.cfg.features.todayFile ? 'today.md' : '今日の一覧';

export const stripLinks = (t) => t.replace(/\[([^\]]*)\]\([^)]*\)/g, '').replace(/https?:\/\/\S+/g, '').replace(/‹[^›]*›/g, '').trim();
export const minutesOf = (t) => {
  const m = stripLinks(t).match(/(?:約|[（(])\s*(?:(\d+)\s*時間\s*(?:(\d+)\s*分)?|(\d+)\s*分)/);
  return m ? Number(m[1] || 0) * 60 + Number(m[2] || m[3] || 0) : null;
};

// 作業稿と同じ日の収集結果だけで、点検時にも同じ表示を復元する。
export function displayOf(inst, source, minutes) {
  if (!inst.cfg.features.fitToday) return actionsOf(source);
  const input = JSON.parse(readFileSync(inst.file('data', 'candidates.json'), 'utf8'));
  if (!input) throw new Error('持ち時間の収集結果が必要');
  return actionsOf(source, minutes == null ? input : { ...input, capacity: { freeMinutes: minutes } });
}

function duration(n) {
  return (n >= 60 ? Math.floor(n / 60) + '時間' : '') + (n % 60 || !n ? n % 60 + '分' : '');
}

function fit(out, tasks, capacity) {
  const requested = new Set(itemNumbers(out.join(' ')));
  const required = tasks.filter(t => requested.has(t.number) || /【(?:本日必須|最優先|期限超過)】/.test(stripLinks(t.lines[0])));
  const chosen = new Set(required);
  let used = required.reduce((n, t) => n + t.minutes, 0);
  let deferred = 0;
  for (const t of tasks) {
    if (chosen.has(t)) continue;
    if (used + t.minutes <= capacity) {
      chosen.add(t);
      used += t.minutes;
    } else deferred += t.minutes;
  }
  const summary = '持ち時間 ' + duration(capacity) + ' ／ 今日 ' + chosen.size + '件・' + duration(used);
  const plan = out.indexOf('');
  out.splice(plan < 0 ? out.length : plan, 0, '',
    summary + (used > capacity ? '（必須分だけで' + duration(used - capacity) + '超過）' : ''));
  function append(visible) {
    let section, previous;
    for (const t of tasks) {
      if (chosen.has(t) !== visible) continue;
      if (section !== t.section) out.push('', '## ' + t.section, '');
      // Markdownの連番補正で、飛び番が別の項目の番号にならないようにする。
      else if (t.number !== previous + 1) out.push('', '<!-- -->', '');
      out.push(...t.lines);
      section = t.section;
      previous = t.number;
    }
  }
  append(true);
  if (chosen.size < tasks.length) {
    out.push('', '<details>', '<summary>ほかの候補 ' + (tasks.length - chosen.size) + '件・' + duration(deferred) + '</summary>');
    append(false);
    out.push('', '</details>');
  }
}

export function actionsOf(text, input = null) {
  const lines = text.split(/\r?\n/);
  const day = lines[0].startsWith('# ') && ymdIn(lines[0]);
  if (!day) throw new Error('作業稿の先頭に日付がない');
  const out = [lines[0]];
  const tasks = [];
  const capacity = input?.capacity?.freeMinutes;
  const limit = input?.capacity?.dayMinutes ?? capacity;
  if (input !== null && (input.today !== day || !Number.isSafeInteger(capacity) || capacity < 0 ||
      !Number.isSafeInteger(limit) || limit < 0))
    throw new Error('作業稿と同日の持ち時間が必要');
  const labels = new Set();
  const numbers = new Set();
  let section = '', started = false, reviewed = false;
  for (const line of lines.slice(1)) {
    const h = line.match(/^## (.+)$/);
    if (h) {
      section = canonSection(h[1].trim());
      started = false;
      if (section === '掲載判定') reviewed = true;
      continue;
    }
    if (!line.trim()) continue;
    if (!section && line.startsWith('更新：')) out.push(line);
    if (section === '掲載判定') {
      if (!/^(依頼|引受|本人作業|判断|督促) +\d+(?: +\d+)*$/.test(line))
        throw new Error('掲載判定は「判断 2 4」の形式で記入する');
      for (const n of line.split(/ +/).slice(1).map(Number)) {
        if (labels.has(n)) throw new Error('掲載判定が重複: ' + n);
        labels.add(n);
      }
      continue;
    }
    const plan = section === '今日着手する';
    if (!plan && !TODO_SECTIONS.includes(section)) continue;
    const main = line.match(/^(\d+)\. /);
    const child = /^\s+(?:-|\d+\.) /.test(line);
    if (!main && !child && !(plan && /^- /.test(line))) {
      if (/^- /.test(line)) throw new Error('本人の行動には通し番号を付ける');
      continue; // 集計や欄外のメモ
    }
    if (child && !started) throw new Error('親項目のない箇条書き');
    if (!plan && main) {
      if (Number(main[1]) !== numbers.size + 1) throw new Error('本人の行動は1からの通し番号で記載する');
      numbers.add(Number(main[1]));
    }
    const body = line.replace(/\[[^\]]*\]\([^)]*\)|‹[^›]*›|（(?:約)?[\d時間分]+）/g, '').trim();
    if (/(?:を待つ|待ち|対応中|確認中|作業中|返信不要|共有のみ|対応不要|に任せた|済み)[。．]*$/.test(body)
        || /(?:返事|回答|連絡|通知|資料|見積書)(?:が届いたら|が来たら|を受け取ったら|があり次第)/.test(body))
      throw new Error('待ち・経過だけの行は掲載対象外: ' + body.slice(0, 40));
    const start = body.match(/(?:(\d{4})[/-])?(\d{1,2})[/-](\d{1,2})以降に/);
    if (start && [start[1] || day.slice(0, 4), ...start.slice(2).map(n => n.padStart(2, '0'))].join('-') > day)
      throw new Error('着手日が先の行は掲載対象外: ' + body.slice(0, 40));
    if (input && !plan) {
      if (main) {
        const minutes = minutesOf(line);
        if (!Number.isSafeInteger(minutes) || minutes <= 0) throw new Error('見積を確認する No.' + main[1]);
        tasks.push({ number: Number(main[1]), section, minutes, lines: [] });
      }
      tasks.at(-1).lines.push(line);
      started = true;
      continue;
    }
    if (!started) out.push('', '## ' + section, '');
    started = true;
    out.push(line);
  }
  if (!reviewed) throw new Error('作業稿に「掲載判定」がない');
  for (const n of numbers) if (!labels.has(n)) throw new Error('本人の行動と判断した根拠がない: ' + n);
  for (const n of labels) if (!numbers.has(n)) throw new Error('掲載判定に対応する項目がない: ' + n);
  if (input) fit(out, tasks, Math.min(capacity, limit));
  return out.join('\n') + '\n';
}

// 再点検・締切登録で別の日や編集中の作業稿を使わない。持ち時間は、その後に別のセッションが集め直すと時刻の分だけ減るので、
// 今の収集結果ではなく、点検を通った一覧に書いた値で照合する。
export function checkedSource(inst) {
  const text = readFileSync(sourceFile(inst), 'utf8');
  const view = inst.cfg.features.actionsOnly ? readFileSync(viewFile(inst), 'utf8') : '';
  const [, h, m] = view.match(/^持ち時間 (?:(\d+)時間)?(?:(\d+)分)? ／ /m) || [];
  const minutes = h || m ? Number(h || 0) * 60 + Number(m || 0) : null;
  if (inst.cfg.features.actionsOnly && displayOf(inst, text, minutes) !== view)
    throw new Error('作業稿と' + viewName(inst) + 'が一致しない。差分を確認してcheck-today.mjs --renderをやり直す');
  return text;
}
