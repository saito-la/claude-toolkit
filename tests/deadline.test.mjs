import test from 'node:test';
import assert from 'node:assert/strict';
import { readDeadlines } from '../skills/assistant/scripts/lib/deadline.mjs';

test('期限の語に近い日付を期日とし、前の文の日付より同じ文の日付を採る', () => {
  const ymd = (t) => readDeadlines(t, '2030-03-02').deadlines.map((d) => d.ymd);
  assert.deepEqual(['期限 2030-3-2', '期限 2030-03-02T10:00', '期限 2030/3/9。期限は 2030/3/2', '3/9までに送る。期限は 3/2', '期限が切れる前に知らせる'].map(ymd),
    [['2030-03-02'], ['2030-03-02'], ['2030-03-02', '2030-03-09'], ['2030-03-02', '2030-03-09'], []]);
});

test('毎年の用事の「終わったら期限を1年進める」を、今年の期日と読まない', () => {
  const ymd = (t) => readDeadlines(t, '2030-12-31').deadlines.map((d) => d.ymd);
  assert.deepEqual(ymd('2031-12-01 から、翌年の当番を決める（毎年12月。終わったら期限を1年進める）'), []);
  // 本当の期日と、延ばしてもらう期日は残す
  assert.deepEqual(['期限 2031-01-10（毎年。終わったら期限を1年進める）', '毎年1月末までに届け出る。終わったら期限を 1年 進める', '1/10 の期限を1週間延ばしてもらう'].map(ymd),
    [['2031-01-10'], ['2031-01-31'], ['2031-01-10']]);
});
