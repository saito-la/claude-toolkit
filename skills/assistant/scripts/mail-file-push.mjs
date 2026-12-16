#!/usr/bin/env node
/**
 * ファイルのメール（設定の mailFiles）のうち doc を持つものについて、この端末で書き出したファイル（path）を
 * Google ドキュメントの本文に写す。Outlook を読める端末と today.md を作る端末が違うときの受け渡し（lib/mail-files.mjs の冒頭）。
 *
 *   node <エンジン>/scripts/mail-file-push.mjs [--label <名前>]   # インスタンスのフォルダで実行する
 *
 * --label を省くと doc を持つすべてを写す。ファイルが無い・古い（maxAgeHours より前）ものは写さず、終了コード1で知らせる。
 * 古いファイルで新しいものを上書きしないため。
 */
import { readFileSync } from 'fs';
import { instance } from './lib/instance.mjs';
import { localPath, pushMailFile } from './lib/mail-files.mjs';

const argv = process.argv.slice(2);
const label = argv.includes('--label') ? argv[argv.indexOf('--label') + 1] : null;
const targets = instance().cfg.mailFiles.filter((m) => m.doc?.id && (!label || m.label === label));
if (!targets.length) { console.error(label ? `doc を持つ mailFiles に「${label}」が無い` : 'doc を持つ mailFiles が無い'); process.exit(2); }
let bad = 0;
for (const m of targets) {
  try {
    const data = JSON.parse(readFileSync(localPath(m), 'utf8'));
    const ageH = (Date.now() - Date.parse(data.generated)) / 3_600_000;
    if (!(ageH <= (m.maxAgeHours ?? 24))) throw new Error(`ファイルが ${Math.round(ageH)} 時間前のもので古い`);
    const n = await pushMailFile(m);
    console.log(`${m.label}: 受信トレイ ${data.inbox?.messages?.length ?? 0} 通・送信済み ${data.sent?.messages?.length ?? 0} 通を写した（${n} 文字）`);
  } catch (e) { bad++; console.error(`${m.label}: 写せない: ${e.message}`); }
}
process.exit(bad ? 1 : 0);
