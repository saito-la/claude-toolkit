// 文書の日付は 2027/2/19 と 2027-02-19 のどちらで書いても同じに読む。
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { collectWaiting } from '../skills/assistant/scripts/ledgers.mjs';
import { board } from '../skills/assistant/scripts/lib/decisions.mjs';
import { slashDate, ymdIn } from '../skills/assistant/scripts/lib/ymd.mjs';

test('待ちの行の連絡日と督促日', (t) => {
  const dir = mkdtempSync(join(tmpdir(), 'dates-'));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  const file = join(dir, 'action-items.md');
  writeFileSync(file, ['2027-02-09 2回目 督促 2027-02-19', '2027/2/9 2回目 督促 2027/2/19', '2027/12/31']
    .map((d) => `- [ ] 返事。待ち：a@example.com ${d}`).join('\n'));
  const [a, b, c] = collectWaiting(dir, [file]);
  assert.deepEqual([a.since, a.count, a.remindFrom], ['2027-02-09', 2, '2027-02-19']);
  assert.deepEqual([b.since, b.count, b.remindFrom], [a.since, a.count, a.remindFrom]);
  assert.deepEqual([c.since, c.count, c.remindFrom], ['2027-12-31', 1, null]);
});

test('見出しの日付と着手日の印', () => {
  assert.equal(ymdIn('# 朝 2027/2/9（火）'), '2027-02-09');
  assert.equal(ymdIn('# 朝'), undefined);
  assert.equal(slashDate('2027-02-09'), '2027/2/9');
  const make = (day, start) => { const s = `# 朝 ${day}\n## やること\n1. 読む（2分） ‹a.md:2› <!-- start:${start} -->`; const b = board(s, s); return [b.day, b.items[0].start]; };
  assert.deepEqual(make('2027/2/9', '2027/2/8'), ['2027-02-09', '2027-02-08']);
  assert.deepEqual(make('2027/2/9', '2027/2/8'), make('2027-02-09', '2027-02-08'));
});

test('確かめた日', () => {
  const script = fileURLToPath(new URL('../scripts/stale-action-items.py', import.meta.url));
  const out = execFileSync('python3', ['-c', `import runpy, sys
f = runpy.run_path(sys.argv[1])['checked_on']
print(*[f(x).date() if f(x) else None for x in ('a（確かめた 2027/2/9）', 'a（確かめた 2027-02-09）', 'a')])`, script], { encoding: 'utf8' });
  assert.equal(out.trim(), '2027-02-09 2027-02-09 None');
});
