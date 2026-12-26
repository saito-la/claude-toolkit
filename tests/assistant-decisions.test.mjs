import { test } from 'node:test';
import assert from 'node:assert/strict';
import { board, ledgerKey, project, verdicts } from '../skills/assistant/scripts/lib/decisions.mjs';

const day = '2030-02-01', next = '2030-02-02', later = '2030-02-03';
function sample({ n = 1, line = 7, text = '見直す', extra = '', mail = 'aaa', child = '' } = {}) {
  const s = '# 朝 ' + day + '\n## やること\n' + n + '. 確認（2分） ‹a.md:' + line + '› ' +
    '[資料](https://example.org/#all/' + mail + ') ' + extra + '\n' + child +
    '\n## 先の締切\n- 2/3（日） — （No.' + n + '）\n- 2/4（月） — 提出';
  return board(s, s, { gmail: { messages: [{ id: mail, threadId: 'thread' }] } }, { ['a.md:' + line]: text });
}
const original = sample();
const hide = { key: '1', id: original.items[0].id, day, news: ['aaa'], op: 'hide' };
const wait = { ...hide, op: 'later', until: later };
test('折り畳んだ行と参照のない超過を区別し、両方の期限を残す', () => {
  const s = '# 朝 ' + day + '\n## やること\n1. 読む（2分） ‹a.md:2›';
  const overdue = [2,3].map(line => ({ line, path:'a.md', text:'読む',
    deadline:{kind:'external',ymd:'2030-01-20'} }));
  const data = board(s, '<details>' + s, {ledgers:{overdue}});
  assert.equal(data.items[0].initial,false);
  assert.deepEqual(data.deadlines.map(d => d.missing),[false,true]);
});
test('本文とパスを使い、番号と空白を無視する', () => {
  assert.equal(ledgerKey('a', '- [ ] a  b'), ledgerKey('a', 'a b'));
  assert.notEqual(ledgerKey('a','x'), ledgerKey('b','x'));
  const moved = sample({ n: 9, line: 13 });
  assert.equal(project(moved,[hide],next).items.length,0);
  assert.equal(project(sample({ text: '見送る' }),[hide],next).items.length,1);
  assert.equal(project(moved,[hide],next).warnings.length,1);
  assert.equal(project(moved,[hide],next).deadlines.length,2);
});
test('同じスレッドの新着・最終着手日・期限で戻る', () => {
  const changed = sample({ mail: 'bbb' });
  assert.equal(changed.items[0].id,hide.id);
  assert.equal(project(changed,[hide],next).items.length,1);
  assert.equal(project(sample({ extra: '<!-- start:' + next + ' -->' }),[wait],next).items.length,1);
  assert.equal(project(original,[hide],later).items.length,1);
});
test('指定日の朝、連続延期と取り消し', () => {
  assert.equal(project(original,[wait],next).items.length,0);
  assert.equal(project(original,[wait],later).items.length,1);
  const log = [wait,{...wait,key:'2'},{...wait,key:'3'}];
  assert.ok(project(original,log,later).items[0].ask);
  assert.ok(!project(original,[...log,{op:'undo',target:'3'}],later).items[0].ask);
  assert.equal(project(original,[hide,{op:'undo',target:'1'}],next).items.length,1);
});
test('1つの出所の別行動を巻き込まない', () => {
  const data = sample({ child:'  - 決める（1分）\n  - 直す（1分）' });
  assert.equal(project(data,[],day).items.filter(i=>i.now).length,0);
  assert.deepEqual(project(data,[],later).items.filter(i=>i.now).map(i=>i.action),['決める']);
  const view = project(data,[{ ...hide, id:data.items[0].id }],next);
  assert.deepEqual(view.items.map(x=>x.action),['直す']);
});
test('予定とメモの鍵は行動の表現と別に持つ', () => {
  const s = '# 朝 ' + day + '\n## やること\n1. 資料を読む <!-- event:abc -->\n2. 採否を決める <!-- memo:recent:2:1 -->';
  const {items} = board(s,s,{calendar:{events:[{eventId:'abc',title:'会合'}]},
    kyo:{recent:{blocks:[{order:2,lines:[{text:'確認'}]}]}}});
  assert.deepEqual(items[0].keys,['event:abc']);
  assert.match(items[1].keys[0],/^memo:/);
});
const rec = (key, op, id, extra = {}) => ({ key, op, id, day, news: [], ...extra });
const three = () => {
  const s = '# 朝 ' + day + '\n## やること\n1. 甲 ‹a.md:1›\n2. 乙 ‹a.md:2›\n3. 丙 ‹a.md:3›';
  return board(s, s, {}, { 'a.md:1': '- [ ] 甲', 'a.md:2': '- [ ] 乙', 'a.md:3': '- [ ] 丙' });
};
const names = view => view.items.map(i => i.action).join('');
test('先頭へ上げた順はその日だけ効き、上下と取り消しで入れ替わる', () => {
  const data = three(), [a, b, c] = data.items.map(i => i.id);
  const log = [rec('1', 'top', b), rec('2', 'top', c)];
  const view = project(data, log, day);
  assert.equal(names(view), '丙乙甲');
  assert.deepEqual(view.items.map(i => [i.pin, i.now]), [[1, true], [2, true], [undefined, false]]);
  assert.equal(names(project(data, [...log, rec('3', 'up', b)], day)), '乙丙甲');
  assert.equal(names(project(data, [...log, rec('3', 'down', c)], day)), '乙丙甲');
  assert.equal(names(project(data, [...log, rec('3', 'up', a)], day)), '丙乙甲');
  assert.equal(project(data, [...log, rec('3', 'down', b)], day).items.filter(i => i.pin).length, 1);
  assert.equal(names(project(data, [...log, { op: 'undo', target: '2' }], day)), '乙甲丙');
  assert.equal(names(project(data, log, next)), '甲乙丙');
  assert.equal(project(data, log, next).undo, undefined);
});
test('外した行を先頭へ上げると戻り、外した行は順から抜ける', () => {
  const data = three(), [a, b] = data.items.map(i => i.id);
  assert.equal(names(project(data, [rec('1', 'hide', b), rec('2', 'top', b)], day)), '乙甲丙');
  const view = project(data, [rec('1', 'top', a), rec('2', 'top', b), rec('3', 'hide', b)], day);
  assert.deepEqual(view.items.map(i => i.pin), [1, undefined]);
});
test('足した文は外すまで残り、台帳の行は一覧に載れば寄せ、閉じれば翌日から出ない', () => {
  const data = three();
  const free = rec('1', 'add', 'free', { text: '電話する' });
  const key = ledgerKey('b.md', '- [ ] 丁'), row = rec('2', 'add', 'row', { text: '[丁](https://example.org)', ledger: key, path: 'b.md', line: 4 });
  assert.equal(names(project(data, [free, row], day)), '丁電話する甲乙丙');
  assert.equal(names(project(data, [free, row], next, () => new Set([key]))), '電話する丁甲乙丙');
  assert.equal(names(project(data, [free, row], next, () => new Set())), '電話する甲乙丙');
  assert.equal(names(project(data, [free, rec('3', 'hide', 'free')], next)), '甲乙丙');
  const listed = { ...row, ledger: ledgerKey('a.md', '- [ ] 丙') };
  assert.equal(names(project(data, [listed], day)), '丙甲乙');
  assert.equal(project(data, [listed], day).items.length, 3);
});
test('セッションを開いた印は残り、取り消しの対象にしない', () => {
  const data = three(), [a, b] = data.items.map(i => i.id);
  const view = project(data, [rec('1', 'top', b), rec('2', 'work', a, { time: 'T' })], day);
  assert.deepEqual([names(view), view.undo, view.items[1].work], ['乙甲丙', '1', 'T']);
});
test('済んだ・担当ではないは翌日も戻さず、台帳の行を直すまで反映の対象に出す', () => {
  const [item] = original.items;
  const row = '- [ ] 見直す', key = ledgerKey('a.md', row);
  assert.ok(item.keys.includes(key));
  const rec = (op, extra = {}) => ({ ...hide, op, keys: item.keys, action: item.action, title: item.title, ...extra });
  for (const op of ['done','other']) {
    const view = project(original, [rec(op)], next);
    assert.equal(view.items.length, 0);
    assert.equal(view.warnings.length, 0);
    assert.equal(view.undo, undefined);
    assert.equal(project(original, [rec(op)], day).undo, '1');
    assert.equal(project(sample({ mail: 'bbb' }), [rec(op)], next).items.length, 1);
    const found = verdicts([rec(op)], () => ['## 見出し', '', row]);
    assert.deepEqual(found.map(v => [v.op, v.path, v.line]), [[op, 'a.md', 3]]);
  }
  const rows = () => [row];
  assert.equal(verdicts([rec('done')], () => ['- [x] 見直す 済み：根拠']).length, 0);
  assert.equal(verdicts([rec('other')], () => [row + ' 担当外：根拠']).length, 0);
  assert.equal(verdicts([rec('done'), { op: 'undo', target: '1' }], rows).length, 0);
  assert.equal(verdicts([rec('done'), rec('top', { key: '2' })], rows).length, 0);
  assert.equal(verdicts([rec('hide'), rec('later', { key: '2' })], rows).length, 0);
});
