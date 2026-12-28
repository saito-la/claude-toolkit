import { test } from 'node:test';
import assert from 'node:assert/strict';
import { addedRows, likeness, markOf, trace, unmark } from '../skills/assistant/scripts/lib/ledger-row.mjs';
import { ledgerKey } from '../skills/assistant/scripts/lib/decisions.mjs';

const id = ' <!-- id:k7f3m2q9 -->';
test('印を読み、外す。似た書き方の注記は印とみなさない', () => {
  assert.equal(markOf('- [ ] 見積を頼む' + id), 'k7f3m2q9');
  assert.equal(unmark('- [ ] 見積を頼む' + id), '- [ ] 見積を頼む');
  for (const s of ['<!-- id:20301231 -->', '<!-- event:abc -->', undefined]) assert.equal(markOf(s), null);
});
test('同じ文面で立て直した行は、印が違えば別の行として扱う', () => {
  assert.notEqual(ledgerKey('a.md', '- [ ] 月次の報告' + id), ledgerKey('a.md', '- [ ] 月次の報告'));
  assert.equal(ledgerKey('a.md', '- [!] 月次の報告' + id), ledgerKey('a.md', '- [ ] 月次の報告' + id));
});
test('印のある行は、書き直しても、退避しても追える', () => {
  const row = '- [ ] 見積を頼む' + id;
  assert.equal(trace(row, ['# 題', '- [!] 見積を頼む' + id]).state, 'open');
  const edited = trace(row, ['- [ ] 全く別の文に改めた' + id]);
  assert.deepEqual([edited.state, edited.by], ['edited', 'mark']);
  const closed = trace(row, [], ['- [x] 先方が辞退' + id + ' 済み：確認']);
  assert.deepEqual([closed.state, closed.by, closed.archived], ['closed', 'mark', true]);
  // 一部だけ片付けて残りを台帳に残したときは、残っている側を採る
  assert.equal(trace(row, ['- [ ] 残りの見積' + id], ['- [x] 見積を頼む' + id]).state, 'edited');
});
test('印の無い行は本文で追い、近い文面は候補にとどめる', () => {
  const row = '- [ ] 田中さんに会場の見積を頼む。期限 2030/2/1';
  const exact = trace(row, [], [row.replace('[ ]', '[x]') + ' 済み：2/1に送付']);
  assert.deepEqual([exact.state, exact.by], ['closed', 'text']);
  const near = trace(row, ['- [ ] 田中さんに会場の見積を頼む。期限 2030/2/8'], [], [row]);
  assert.deepEqual([near.state, near.by], ['edited', 'near']);
  // 前からあった似た行を、書き直した行と取り違えない
  const other = '- [ ] 鈴木さんに会場の見積を頼む。期限 2030/2/1';
  assert.equal(trace(row, [other], [], [row, other]).state, 'unknown');
  assert.equal(trace(row, [row, row]).state, 'unknown');
  assert.equal(trace(row, ['# 題'], []).state, 'unknown');
});
test('退避先は、後から足された行だけを見る', () => {
  assert.deepEqual(addedRows(['a', 'b'], ['a', 'b', 'b', 'c']), ['b', 'c']);
  assert.ok(likeness('- [ ] 会場を予約する', '- [x] 会場を予約する 済み：3/1') === 1);
});
