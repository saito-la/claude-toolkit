/**
 * today.md の「今日の見立て」の節を読む。check-today.mjs（書式の点検）と predictions.mjs（記録・答え合わせ）が共用する。
 * 書式の正本は ../../docs/design.md「今日の見立て」。
 *
 *   ## 今日の見立て
 *   着手する見込み（この順）:
 *   1. 〇〇を進める（No.1）。理由［最優先］：最優先課題で、空きの先頭に置いた。
 *   今日は着手できなくても、今日中に決めておくこと:
 *   - 〇〇の骨子（No.8）。理由［締切］：4日後が期限で、明日以降の午前に当てる。
 *
 * 項目は行頭が `N.` か `-` の行。理由の種類は `理由［種類］：` の角括弧の中（REASON_KINDS のどれか）。
 * 項目への参照は `（No.5）`・`（No.5・6）`（today.md の項目の通し番号。節をまたいで一意）。
 * 「着手できなくても」「決めておく」を含む、項目でない行から先の項目は「決めておくこと」の群。
 */

// 理由の種類。答え合わせで種類ごとの当たり率を出すので、増やすときは設計の記述（design.md）も直す
export const REASON_KINDS = ['最優先', '締切', '期限超過', '予定直結', 'ボール戻り', '相手が止まっている', '傾向', 'その他'];

const ITEM_RE = /^(\d+\.|-)\s+(.*)$/;

/** 見立て・着手順・締切などから今日の一覧を指す番号。 */
export function itemNumbers(text) {
  return [...text.matchAll(/（No\.(\d+(?:[・、,]\d+)*)）/g)].flatMap((m) => m[1].split(/[・、,]/).map(Number));
}

/** today.md の全行から、見立ての節を読む。{ found, heading, line, items:[{group,line,text,kind,nums}] } */
export function parseForecast(lines, forecastTitle = '今日の見立て') {
  const at = lines.findIndex((l) => l.startsWith('## ') && l.slice(3).trim().startsWith(forecastTitle));
  if (at === -1) return { found: false, items: [] };
  const items = [];
  let group = 'start';
  for (let i = at + 1; i < lines.length && !lines[i].startsWith('## '); i++) {
    const text = lines[i];
    if (!ITEM_RE.test(text)) {
      if (/着手できなくても|決めておく/.test(text)) group = 'decide';
      continue;
    }
    const body = text.replace(ITEM_RE, '$2');
    items.push({
      group, line: i + 1, text: body,
      kind: (body.match(/理由［([^］]+)］/) || [])[1] || null,
      nums: itemNumbers(body),
    });
  }
  return { found: true, line: at + 1, items };
}

/** today.md の番号付きの項目（受信トレイ・下書き・やること・2分で済むこと）。{ n, section, line, text } */
export function numberedItems(lines, canonSection, todoSections) {
  let section = '';
  const out = [];
  lines.forEach((text, i) => {
    const h = text.match(/^## (.+)$/);
    if (h) { section = canonSection(h[1].trim()); return; }
    const m = text.match(/^(\d+)\. (.*)$/);
    if (m && todoSections.includes(section)) out.push({ n: Number(m[1]), section, line: i + 1, text: m[2] });
  });
  return out;
}
