// 画面が書く判断の記録（設定の decisions.log）を読む。1行1件の追記だけで、書くのは画面のサーバー。
// 記録をほかの機と共有するとき、画面は、共有しない文を外して hush の印を残し、文は data/private-log.jsonl（key ごと）に置く。ここで戻す。
// 控えの無い機では、文の無いまま返す（台帳への反映は keys だけでできる）
import { existsSync, readFileSync } from 'fs';
import { expandHome } from './instance.mjs';

const lines = (file) => readFileSync(file, 'utf8').split('\n').filter(Boolean).map((l) => JSON.parse(l));
export function decisionLog(inst) {
  const records = lines(expandHome(inst.cfg.decisions.log)), own = inst.file('data', 'private-log.jsonl');
  if (!records.some((r) => r.hush) || !existsSync(own)) return records;
  const said = new Map(lines(own).map((r) => [r.key, r]));
  return records.map((r) => (r.hush ? { ...r, ...said.get(r.key) } : r));
}
