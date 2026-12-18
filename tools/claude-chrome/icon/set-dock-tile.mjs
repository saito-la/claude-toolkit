// macOSのDockとCmd+TabにAI用の印を付ける。単発の呼び出しでは常駐しない。
import { spawn } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';

const [port, png, mode] = process.argv.slice(2);
if (!Number.isInteger(Number(port)) || !png) {
  console.error('usage: set-dock-tile.mjs <port> <png> [--maintain]');
  process.exit(1);
}

const watch = mode === '--watch';
const deadline = () => setTimeout(() => {
  console.error('Browser.setDockTile の応答がありません');
  process.exit(1);
}, 5000);
let timer = deadline();
// ポートを再利用した別のブラウザには接続しない。親が取得したブラウザ固有のURLを引き継ぐ。
const url = watch ? process.env.DOCK_TILE_WS :
  (await (await fetch(`http://127.0.0.1:${port}/json/version`)).json()).webSocketDebuggerUrl;
const ws = new WebSocket(url);
const image = readFileSync(png).toString('base64');
let id = 0;
function apply() {
  clearTimeout(timer);
  timer = deadline();
  ws.send(JSON.stringify({ id: ++id, method: 'Browser.setDockTile', params: { image } }));
}

ws.onopen = () => {
  clearTimeout(timer);
  if (watch) timer = setTimeout(apply, 60_000);
  else apply();
};
ws.onerror = () => {
  console.error('アイコン設定用のCDP接続に失敗しました');
  process.exit(1);
};
ws.onclose = () => {
  clearTimeout(timer);
  if (!watch && !acknowledged) process.exitCode = 1;
};
let acknowledged = false;
ws.onmessage = e => {
  const res = JSON.parse(e.data);
  if (res.id !== id) return;
  clearTimeout(timer);
  if (res.error) {
    console.error(`Browser.setDockTile が失敗: ${res.error.message}`);
    process.exit(1);
  }
  acknowledged = true;
  if (watch) {
    timer = setTimeout(apply, 60_000);
    return;
  }
  ws.close();
  if (mode === '--maintain') {
    // 起動元のシェルとは独立させる。同じポートで既に動いていればlockfが待たずに終了する。
    const lock = join(dirname(png), `dock-${port}.lock`);
    const child = spawn('/usr/bin/lockf', ['-ks', '-t', '0', lock, process.execPath, process.argv[1], port, png, '--watch'], {
      detached: true, stdio: 'ignore', env: { DOCK_TILE_WS: url },
    });
    child.on('error', err => console.error(`アイコンの定期設定を開始できません: ${err.message}`));
    child.unref();
  }
};
