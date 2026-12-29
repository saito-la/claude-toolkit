import test from 'node:test';
import assert from 'node:assert/strict';
import { readDeadlines } from '../skills/assistant/scripts/lib/deadline.mjs';

test('期限の語に近い日付を期日とし、前の文の日付より同じ文の日付を採る', () => {
  const ymd = (t) => readDeadlines(t, '2030-03-02').deadlines.map((d) => d.ymd);
  assert.deepEqual(['期限 2030-3-2', '期限 2030-03-02T10:00', '期限 2030/3/9。期限は 2030/3/2', '3/9までに送る。期限は 3/2', '期限が切れる前に知らせる'].map(ymd),
    [['2030-03-02'], ['2030-03-02'], ['2030-03-02', '2030-03-09'], ['2030-03-02', '2030-03-09'], []]);
});
