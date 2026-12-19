// 全候補の照合に使う作業稿と、本人に表示する行動を分ける。
import { readFileSync } from 'node:fs';
import { TODO_SECTIONS, canonSection } from '../today-refs.mjs';

export const sourceFile = inst => inst.cfg.features.actionsOnly
  ? inst.file('data', 'today-source.md') : inst.file('today.md');

export function actionsOf(text) {
  const lines = text.split(/\r?\n/);
  const day = lines[0].match(/^# .*?(\d{4}-\d\d-\d\d)/)?.[1];
  if (!day) throw new Error('作業稿の先頭に日付がない');
  const out = [lines[0]];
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
    if (!started) out.push('', '## ' + section, '');
    started = true;
    out.push(line);
  }
  if (!reviewed) throw new Error('作業稿に「掲載判定」がない');
  for (const n of numbers) if (!labels.has(n)) throw new Error('本人の行動と判断した根拠がない: ' + n);
  for (const n of labels) if (!numbers.has(n)) throw new Error('掲載判定に対応する項目がない: ' + n);
  return out.join('\n') + '\n';
}

// 再点検・締切登録で別の日や編集中の作業稿を使わない。
export function checkedSource(inst) {
  const text = readFileSync(sourceFile(inst), 'utf8');
  if (inst.cfg.features.actionsOnly && actionsOf(text) !== readFileSync(inst.file('today.md'), 'utf8'))
    throw new Error('作業稿とtoday.mdが一致しない。差分を確認してcheck-today.mjs --renderをやり直す');
  return text;
}
