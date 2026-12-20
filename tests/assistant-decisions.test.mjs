import { test } from 'node:test';
import assert from 'node:assert/strict';
import { board, ledgerKey, project } from '../skills/assistant/scripts/lib/decisions.mjs';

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
