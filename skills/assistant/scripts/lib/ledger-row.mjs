/**
 * 台帳の行を、文面が変わっても追うための部品。固定の印の書式と、行の行方の決め方の正本はここ。
 *
 * 固定の印は行末の `<!-- id:k7f3m2q9 -->`（英小文字と数字で8字、先頭は英字）。使い手の環境の道具が commit のときに
 * 付けるもので、付けない環境では無いまま動く（conventions/action-items-convention.md「行の固定の印」）。
 *
 * 印の無い行は文面の近さで探すが、それは人に見せる候補（by が near）で、済んだことの根拠にしない。
 */
const MARK = /\s*<!-- id:([a-z][0-9a-z]{7}) -->/g;
export const markOf = (row) => [...(row || '').matchAll(MARK)][0]?.[1] ?? null;
export const unmark = (row) => row.replace(MARK, '');

const OPEN = /^\s*- \[[ !]\]\s+\S/;
const CLOSED = /^\s*- \[[xX]\]\s+\S/;
export const isOpen = (row) => OPEN.test(row);
export const bodyOf = (row) => unmark(row).normalize('NFC').replace(/^\s*- \[.\]\s*/, '').replace(/\s+/gu, ' ').trim();

const pairs = (s) => {
  const t = [...s.replace(/[\s*]/g, '')];
  return new Set(t.slice(1).map((c, i) => t[i] + c));
};
/** a の文字の組のうち b にもある割合。済みの根拠や補足を書き足した行は1に近いまま */
export function likeness(a, b) {
  const x = pairs(bodyOf(a)), y = pairs(bodyOf(b));
  return x.size ? [...x].filter((p) => y.has(p)).length / x.size : 0;
}
export const NEAR = 0.6;

/** after のうち before に無い行。同じ行が複数あれば数の差だけ返す */
export function addedRows(before, after) {
  const left = new Map();
  for (const r of before) left.set(r, (left.get(r) || 0) + 1);
  return after.filter((r) => { const n = left.get(r) || 0; if (n) left.set(r, n - 1); return !n; });
}

/**
 * 未処理だった行 pinned の今。rows は台帳の今の行、archived は退避先に「その後で足された」行だけを渡す
 * （前からある行を渡すと、先月に閉じた同じ文面の行を、今日閉じたと読む）。known は pinned と同じ時点の台帳の行。
 *   { state: 'open' | 'edited' | 'closed' | 'unknown', by: 'mark' | 'text' | 'near', row, line, archived }
 */
export function trace(pinned, rows, archived = [], known = []) {
  const id = markOf(pinned), body = bodyOf(pinned);
  const before = new Set(known), old = new Set(known.map(bodyOf));
  const closedNow = (r) => CLOSED.test(r) && !before.has(r);
  const hit = (list, test, state, by, inArchive = false) => {
    const at = list.flatMap((r, i) => (test(r) ? [i] : []));
    return at.length === 1 ? { state, by, row: list[at[0]], line: at[0] + 1, archived: inArchive } : null;
  };
  if (id) {
    const open = hit(rows, (r) => isOpen(r) && markOf(r) === id, 'open', 'mark');
    if (open) return bodyOf(open.row) === body ? open : { ...open, state: 'edited' };
    const closed = hit(rows, (r) => closedNow(r) && markOf(r) === id, 'closed', 'mark') ||
      hit(archived, (r) => CLOSED.test(r) && markOf(r) === id, 'closed', 'mark', true);
    if (closed) return closed;
  }
  const same = rows.flatMap((r, i) => (isOpen(r) && bodyOf(r) === body && (!id || !markOf(r)) ? [i] : []));
  if (same.length === 1) return { state: 'open', by: 'text', row: rows[same[0]], line: same[0] + 1, archived: false };
  if (same.length) return { state: 'unknown', reason: '同じ本文が複数ある' };
  // 済みの行は、元の文に「済み：」と根拠を足して閉じる
  const kept = (r) => closedNow(r) && (!id || !markOf(r)) && (bodyOf(r) === body || bodyOf(r).startsWith(body + ' ') || bodyOf(r).startsWith(body + '（'));
  const closed = hit(rows, kept, 'closed', 'text') || hit(archived, kept, 'closed', 'text', true);
  if (closed) return closed;
  const best = [...rows.map((r, i) => ({ r, i, a: false })), ...archived.map((r, i) => ({ r, i, a: true }))]
    .filter(({ r, a }) => !old.has(bodyOf(r)) && (isOpen(r) ? !a : closedNow(r)))
    .map((x) => ({ ...x, score: likeness(pinned, x.r) })).filter((x) => x.score >= NEAR)
    .sort((x, y) => y.score - x.score)[0];
  if (best) return { state: isOpen(best.r) ? 'edited' : 'closed', by: 'near', row: best.r, line: best.i + 1, archived: best.a };
  return { state: 'unknown', reason: '台帳にも退避先にも見当たらない' };
}
