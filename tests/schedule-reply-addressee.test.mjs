import { test } from 'node:test';
import assert from 'node:assert/strict';
import { classify } from '../skills/schedule-reply/scripts/lib/classify.mjs';

const cfg = { displayName: '山田太郎', addressee: { names: ['山田', '太郎'] } };
const self = ['taro@example.org'];
const URL_ = 'https://chouseisan.com/s?h=0123456789abcdef';
const mail = ({ to = 'other@example.org', cc = 'Taro <taro@example.org>', head = '', tail = '' } = {}) => ({
  from: 'Office <office@example.org>', to, cc, subject: '打ち合わせについて',
  body: `${head}\n\nお世話になっております。\n下記よりご都合をご入力ください。\n${URL_}\n\n${tail}`,
});
const run = (m, opts = {}) => classify(m, cfg, { self, ...opts });

test('Cc だけで宛名が他の人なら答えない（署名に本人の名前があっても）', () => {
  const c = run(mail({ head: '佐藤一郎先生\n鈴木次郎先生', tail: '山田太郎\n研究支援部' }));
  assert.equal(c.matched, false);
  assert.equal(c.notAddressed, true);
});
test('メーリングリスト宛て（To・Cc に自分のアドレスが無い）は、ここでは答えず viaList で呼び出し側に渡す', () => {
  const m = mail({ to: 'ml@example.org', cc: 'office@example.org', head: '委員の先生方' });
  const c = run(m);
  assert.equal(c.notAddressed, true);
  assert.equal(c.viaList, true);
  assert.equal(run(m, { addressed: true }).matched, true);
});
test('自分が Cc に名指しされた通と、自分のアドレスが分からないときは viaList にしない', () => {
  assert.equal(run(mail({ head: '佐藤先生' })).viaList, false);
  assert.equal(classify(mail({ to: 'ml@example.org', cc: '' }), cfg, {}).viaList, false);
});
test('To に自分のアドレスがあれば答える（表記の大文字小文字は問わない）', () => {
  assert.equal(run(mail({ to: 'a@example.org, "山田" <Taro@Example.org>', cc: '' })).matched, true);
});
test('config.addressee.addresses のアドレスも自分とみなす', () => {
  const c = classify(mail({ to: 'yamada@example.com', cc: '' }), { ...cfg, addressee: { addresses: ['yamada@example.com'] } }, { self });
  assert.equal(c.matched, true);
});
test('Cc でも宛名に名前があれば答える', () => {
  for (const head of ['佐藤先生\n山田先生', '佐藤先生、山田太郎先生', '山田 太郎 様', '太郎先生', '<div>佐藤様</div><div>山田様<br></div>']) {
    assert.equal(run(mail({ head })).matched, true, head);
  }
});
test('同姓の別人・cc の行・文中の名前は宛名とみなさない', () => {
  for (const head of ['山田花子先生', '佐藤先生\n（cc：山田先生）', '佐藤先生\n山田先生には別途ご連絡します', '佐藤先生\n山田先生にも出ていただきます。']) {
    assert.equal(run(mail({ head })).notAddressed, true, head);
  }
});
test('--addressed（本人が答えると決めた）なら宛先を問わない', () => {
  assert.equal(run(mail({ head: '佐藤先生' }), { addressed: true }).matched, true);
});
test('除外と通知の判定は --addressed でも変わらない', () => {
  const ex = { ...cfg, exclude: { senders: ['office@example.org'] } };
  assert.equal(classify(mail(), ex, { self, addressed: true }).excluded, true);
});
test('自分のアドレスを読めないときは厳しい側に倒れる', () => {
  assert.equal(classify(mail({ to: 'taro@example.org', cc: '' }), cfg, {}).notAddressed, true);
});
test('HTML だけの返信で、引用の中の URL と宛名には反応しない', () => {
  const body = '<html><head><style>p{}</style></head><body dir="auto">佐藤様<div><br></div><div>了解しました。</div>'
    + '<div>2030/12/09 9:19、佐藤 &lt;sato@example.org&gt;のメール:</div><blockquote type="cite"><div>山田先生</div>'
    + `<div>ご都合をご入力ください。</div><a href="${URL_}">${URL_}</a></blockquote></body></html>`;
  const c = run({ ...mail(), body });
  assert.equal(c.matched, false);
  assert.match(c.reason, /引用/);
});
test('HTML だけの依頼は、リンク先の URL と宛名を読む', () => {
  const body = `<div>山田先生</div><p>ご都合をご入力ください。<a href="${URL_}">こちら</a></p>`;
  const c = run({ ...mail(), body });
  assert.equal(c.matched, true);
  assert.equal(c.url, URL_);
});
test('平文の <https://…> の URL も読む', () => {
  assert.equal(run({ ...mail(), body: `山田先生\nご入力ください\n<${URL_}>` }).url, URL_);
});
