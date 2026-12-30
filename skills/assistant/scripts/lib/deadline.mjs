// 台帳の行から期限を読む部品。朝の収集（collect.mjs）と、日中の画面が同じ読み方をするために分けてある。期限の書き方の決まりは docs/design.md「期限の扱い」。
/**
 * 日付らしいトークンを拾い、位置と年月日を持たせる。素朴に \d+/\d+ を拾うと金額（2500/3500ドル）・
 * 連番（23/24 連続登壇）・部分日付（2026/4/13 の 26/4）まで日付扱いになるため、月1-12・日1-31 に制限し、
 * 前後に数字と / が続かないことを条件にする。
 * 上から順に拾い、先に拾った範囲と重なるものは捨てる（2026/7/31 の中の 7/31、2026-07-31 の中の 2026-07）。
 * 日の無いものは、上旬を10日・中旬を20日とし、それ以外（下旬・末・中・月だけ）は月末として扱う。
 */
const dayOfPart = (s) => (s === '上旬' ? 10 : s === '中旬' ? 20 : null);
const DATE_TOKEN_RES = [
  [/(\d{4})-(\d{1,2})-(\d{1,2})(?!\d)/g, (m) => [+m[1], +m[2], +m[3]]],                  // 2026-07-31 / 2026-7-31
  [/(\d{4})\/(\d{1,2})\/(\d{1,2})/g, (m) => [+m[1], +m[2], +m[3]]],                    // 2026/7/31
  [/(?<!\d)(\d{4})-(1[0-2]|0?[1-9])(?!-?\d)(?:-?(上旬|中旬|下旬|中|末))?/g,               // 2026-11 / 2026-09中旬
    (m) => [+m[1], +m[2], dayOfPart(m[3])]],
  [/(?:(\d{4})年)?(?<!\d)(\d{1,2})月(?:(\d{1,2})日|(上旬|中旬|下旬|末|中))?/g,           // 2027年4月 / 10月下旬 / 8月31日
    (m) => [m[1] ? +m[1] : null, +m[2], m[3] ? +m[3] : dayOfPart(m[4])]],
  [/(?<![\d/])(1[0-2]|0?[1-9])\/(3[01]|[12]\d|0?[1-9])(?![\d/])/g, (m) => [null, +m[1], +m[2]]], // 7/31
];
// 期限語。日付トークンと同じ項目に共起したときだけ「期限」と見なす
// 「目安」（旧来の「目標日」「目標：」も同じ）は自分で決めた日付で、期限ではない（docs/design.md「期限の扱い」の「期日と目安の区別」）。
// 日付と共起したら kind: 'self' として読むが、期限超過にも期限の点検にも入れない
const DEADLINE_RE = /〆切?|締切|期限|必着|ASAP|までに|目安|目標日|目標[：:]/;
const SELF_GOAL_RE = /^(?:目安|目標)/;
// 期日の語だけ
const EXTERNAL_DEADLINE_RE = /〆切?|締切|期限|必着|ASAP|までに/;
// 期限語を含むが期限を示さない言い回し。期限語を探す前に伏せる（「期限の扱い」は docs/design.md の節の名前）
// 「終わったら期限を1年進める」は、毎年の用事の行の直し方で、近くの「毎年12月」を今年の期日にしてしまう
const NOT_DEADLINE_RE = /期限(?:超過|切れ|の扱い|の記載(?:な|無)し|は?(?:な|無)し|[はを]付けていない|を引き直|を ?\d+ ?(?:年|[かヶカケ]月|週間?|日)(?:ずつ|分)? ?進め)/g;
// 期限語からこの文字数以内にある日付を、その期限語の期限とする
const DEADLINE_REACH = 12;

function dateTokensOf(text) {
  const out = [];
  for (const [re, parts] of DATE_TOKEN_RES) {
    for (const m of text.matchAll(re)) {
      const s = m.index, e = s + m[0].length;
      if (out.some((t) => s < t.e && e > t.s)) continue;
      out.push({ token: m[0], s, e, parts: parts(m) });
    }
  }
  return out.sort((a, b) => a.s - b.s);
}

export const daysBetween = (from, to) => Math.round((Date.parse(to) - Date.parse(from)) / 86_400_000);

// 年の無い日付には、今日から前後半年の範囲で最も近い年を補う。
// 半年以上前に過ぎた年なしの期限は先の日付として読まれるので、台帳には年付きで書く（docs/design.md「期限の扱い」）
function ymdOf([y, mo, d], today) {
  const at = (yy) => `${yy}-${String(mo).padStart(2, '0')}-${String(d ?? new Date(Date.UTC(yy, mo, 0)).getUTCDate()).padStart(2, '0')}`;
  if (y) return at(y);
  const ty = Number(today.slice(0, 4));
  return [ty - 1, ty, ty + 1].map(at).sort((a, b) => Math.abs(daysBetween(today, a)) - Math.abs(daysBetween(today, b)))[0];
}

/**
 * 期限語に隣接する日付を期限として返す。「X までに」は日付が前に来るので前だけを見る。
 * 外部の期日は日付ごとに残す。目安だけの行は従来どおり最後の目安を採る。
 * overdueDays は今日から期限を引いた日数で、正が超過、0 が今日、負が残り日数。
 * kind は external（外部から設定された期限）か self（「目安」「目標日」「目標：」で書いた、自分で決めた日付）。
 */
function pick(masked, tokens, today) {
  const picks = [];
  for (const w of masked.matchAll(new RegExp(DEADLINE_RE, 'g'))) {
    const ws = w.index, we = ws + w[0].length;
    let best = null;
    for (const t of tokens) {
      if (w[0] === 'までに' && t.s >= we) continue;
      const dist = t.e <= ws ? ws - t.e : t.s >= we ? t.s - we : 0;
      // 「依頼 4/1・期限 4/5」のように同距離なら、区切りをまたがない日付を優先する。
      const gap = t.e <= ws ? masked.slice(t.e, ws) : masked.slice(we, t.s);
      const separated = /[・、。；]/.test(gap);
      // 「…3/9。期限は 3/2」のように、近くても前の文にある日付より、同じ文の日付を採る
      const apart = /。/.test(gap);
      if (dist <= DEADLINE_REACH && (!best || (apart !== best.apart ? best.apart
        : dist < best.dist || (dist === best.dist && best.separated && !separated)))) {
        best = { ...t, dist, separated, apart };
      }
    }
    if (!best) continue;
    // 既に期日があり、その理由を括弧内で「…の期限が X のため」と補った日付は行動の期日にしない。
    if (picks.some((p) => p.kind === 'external') && /[（(][^（）()。]*の$/.test(masked.slice(0, ws))
        && /^が\s*$/.test(masked.slice(we, best.s)) && /^\s*のため/.test(masked.slice(best.e))) continue;
    picks.push({ token: best.token, at: best.s, ymd: ymdOf(best.parts, today), kind: SELF_GOAL_RE.test(w[0]) ? 'self' : 'external' });
  }
  // 目安が指した日付は、近くの期限語が同じ日付を指しても期日にしない（「期限を見直す（目安 11/13）」）
  const selfAt = new Set(picks.filter((p) => p.kind === 'self').map((p) => p.at));
  for (let i = picks.length - 1; i >= 0; i--) if (picks[i].kind === 'external' && selfAt.has(picks[i].at)) picks.splice(i, 1);
  const ext = picks.filter((p) => p.kind === 'external');
  const selected = ext.length ? ext : picks.sort((a, b) => b.ymd.localeCompare(a.ymd)).slice(0, 1);
  const unique = new Map(selected.map(({ token, ymd, kind }) =>
    [ymd, { token, ymd, kind, overdueDays: daysBetween(ymd, today) }]));
  return [...unique.values()].sort((a, b) => a.ymd.localeCompare(b.ymd));
}

/** 行の日付と期限。deadlines は期日の早い順で、外部の期日が無ければ目安を1つだけ。word は期限語があるか */
export function readDeadlines(text, today) {
  const tokens = dateTokensOf(text);
  // 位置を保ったまま伏せる（期限語と日付の距離を測るため）
  const masked = text.replace(NOT_DEADLINE_RE, (s) => '＿'.repeat(s.length));
  const word = DEADLINE_RE.test(masked);
  return { tokens, word, deadlines: word && tokens.length ? pick(masked, tokens, today) : [] };
}

/** 外部の期日を書いた行か。止まっている台帳を読み続ける条件に使う（目安だけの台帳は起こさない） */
export const hasDueDate = (text) => EXTERNAL_DEADLINE_RE.test(text.replace(NOT_DEADLINE_RE, '')) && dateTokensOf(text).length > 0;
