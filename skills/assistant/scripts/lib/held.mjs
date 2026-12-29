/**
 * 点検を通った一覧の一式を、無人の update の間だけ data/held/ に写しておく。
 *
 * update は作業稿と収集の結果を何分もかけて書き換える。その間、一覧を読む側（判断の画面）は settled() で写しを読む。
 * 通れば写しを消して新しい一覧へ一度に切り替え、通らなければ写しから元に戻す。
 * 作るのも消すのも headless.mjs だけ。途中で落ちて残っても、写しは点検を通った一覧なので、読む側はそのまま使える。
 */
import { copyFileSync, existsSync, mkdirSync, readFileSync, renameSync, rmSync } from 'node:fs';
import { basename, join } from 'node:path';
import { sourceFile, viewFile } from './today-actions.mjs';

const dir = inst => inst.file('data', 'held');
const set = inst => [...new Set([inst.file('data', 'candidates.json'), inst.file('data', 'today-refs.json'), sourceFile(inst), viewFile(inst)])];
// 読む側が途中の姿を見ないよう、名前を替えてから消す
function drop(d) {
  rmSync(d + '.old', { recursive: true, force: true });
  renameSync(d, d + '.old');
  rmSync(d + '.old', { recursive: true, force: true });
}

/** 写しがあれば、一式のファイルの場所を写しに読み替えた inst を返す。1回の読み取りごとに呼ぶ */
export function settled(inst) {
  const d = dir(inst);
  if (!existsSync(d)) return inst;
  const held = new Set(set(inst));
  return { ...inst, file: (...rel) => { const p = inst.file(...rel); return held.has(p) ? join(d, basename(p)) : p; } };
}

/** 写しを作る。前の回が途中で落ちて残っていれば、先に元へ戻す */
export function hold(inst, today) {
  release(inst, today, false);
  const d = dir(inst);
  rmSync(d + '.new', { recursive: true, force: true });
  mkdirSync(d + '.new', { recursive: true, mode: 0o700 });
  for (const p of set(inst)) if (existsSync(p)) copyFileSync(p, join(d + '.new', basename(p)));
  renameSync(d + '.new', d);
}

/** 写しを片付ける。通っていなければ（ok が false）元に戻す。今日の写しでなければ戻さずに捨てる。戻したら true */
export function release(inst, today, ok) {
  const d = dir(inst);
  if (!existsSync(d)) return false;
  let day = null;
  try { day = JSON.parse(readFileSync(join(d, 'candidates.json'), 'utf8')).today; } catch { /* 欠けた写しは使わない */ }
  const back = !ok && day === today;
  if (back) for (const p of set(inst)) {
    const at = join(d, basename(p));
    if (existsSync(at)) { copyFileSync(at, p + '.tmp'); renameSync(p + '.tmp', p); }
  }
  drop(d);
  return back;
}
