// 画面が書く判断の記録（設定の decisions.log）を読む。1行1件の追記だけで、書くのは画面のサーバー。
import { readFileSync } from 'fs';
import { expandHome } from './instance.mjs';

export const decisionLog = (inst) => readFileSync(expandHome(inst.cfg.decisions.log), 'utf8')
  .split('\n').filter(Boolean).map((l) => JSON.parse(l));
