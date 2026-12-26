#!/usr/bin/env node
/**
 * today.md を、最新にしてから開く。別の端末（tesla の無人の入口など）が作って push した today.md を、手元の古い clone で開かないための入口。
 *
 *   node <エンジン>/scripts/open-today.mjs [--no-open]   # インスタンスのフォルダで実行する
 *
 * 1. インスタンスのリポジトリを fetch し、遅れていれば fast-forward で追随する。手元の today.md に未コミットの変更があるとき、
 *    手元に未 push の commit があるとき、fast-forward できないときは、追随せずに理由を出して止まる（古いものを開かない。終了コード 1）
 * 2. today.md の日付が今日でなければ、今日の today.md がまだ origin に無いことを知らせる（開きはする）
 * 3. Mac は `open`、Windows は `start` で開く。--no-open は開かない
 * 台帳のリポジトリは追随しない（それは headless.mjs sync と close-items.mjs の仕事）。docs/daily-and-update.md「8. 別の端末で開く」。
 */
import { execFileSync, spawnSync } from 'child_process';
import { existsSync, readFileSync } from 'fs';
import { instance } from './lib/instance.mjs';

const INST = instance();
if (!INST.cfg.features.todayFile) {
  console.error('✗ today.md を作らない設定（features.todayFile が false）。一覧はインスタンスの画面で見る');
  process.exit(1);
}
const git = (...a) => execFileSync('git', ['-C', INST.dir, ...a], { encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'] }).trim();
const tryGit = (...a) => { try { return git(...a); } catch { return null; } };
const stop = (msg) => { console.error(`✗ ${msg}`); process.exit(1); };

if (tryGit('rev-parse', '--is-inside-work-tree') === 'true') {
  if (tryGit('fetch', '-q') === null) console.log('⚠ fetch に失敗（ネットワーク）。手元の today.md のまま開く');
  else if (tryGit('rev-parse', '@{u}') !== null) {
    const behind = Number(tryGit('rev-list', '--count', 'HEAD..@{u}') || 0);
    if (behind) {
      const ahead = Number(tryGit('rev-list', '--count', '@{u}..HEAD') || 0);
      if (ahead) stop(`${behind} コミット遅れで、手元に未 push の commit が ${ahead} 件ある。追随せず止まる。手元の commit を push するか確かめてから`);
      if (tryGit('diff', '--name-only', '--', 'today.md')) stop(`${behind} コミット遅れで、手元の today.md に未コミットの変更がある。追随せず止まる`);
      try { git('merge', '-q', '--ff-only', '@{u}'); console.log(`↓ ${behind} コミット追随した`); } catch (e) { stop(`fast-forward できない（${String(e.stderr || e.message).trim().split('\n')[0]}）`); }
    }
  }
}
const file = INST.file('today.md');
if (!existsSync(file)) stop('today.md がまだ無い');
const day = (readFileSync(file, 'utf8').split('\n')[0].match(/\d{4}-\d{2}-\d{2}/) || [])[0];
const today = new Date().toLocaleDateString('sv-SE', { timeZone: 'Asia/Tokyo' });
if (day !== today) console.log(`⚠ today.md は ${day} のもの。今日の today.md はまだ origin に無い（init が未完了か、update 前）`);
else console.log(`✅ today.md（${day}）`);
if (!process.argv.includes('--no-open')) {
  const r = process.platform === 'win32' ? spawnSync('cmd', ['/c', 'start', '', file]) : spawnSync(process.platform === 'darwin' ? 'open' : 'xdg-open', [file]);
  if (r.status !== 0) console.log(`開けなかった。手で開く：${file}`);
}
