#!/usr/bin/env python3
"""orca-updater-guard.py

Windows の Orca の更新を、差分取得でなく全体取得にする。部分取得が壊れる網の下にある端末だけで働く。

なぜ要るか（2026-12-26、311C4W991 で実測）:
  Orca の更新（electron-updater）は、%LOCALAPPDATA%/orca-updater/installer.exe（前回のセットアップの写し）を元に、
  変わった区間だけを Range 付きの要求で取り寄せて継ぎ足す。Cisco Umbrella を通ると Range が落ち、どの区間の要求にも
  ファイル全体が 200 で返る。electron-updater は 206 かどうかを見ずに書き足すので、区間の数だけ全体が積み上がる
  （262区間 × 274MB で約72GB）。installer.exe が無ければ最初に開くところで失敗し、すぐ全体取得に切り替わる。
  installer.exe はセットアップが更新のたびに作り直すので、定期的に退避する。

使い方（python3 は py -3 に読み替える）:
  python3 <このフォルダ>/orca-updater-guard.py              本番（タスクスケジューラが呼ぶ）
  python3 <このフォルダ>/orca-updater-guard.py --dry-run    状態と、することを出すだけ
  python3 <このフォルダ>/orca-updater-guard.py --install    部分取得が壊れていれば、定期実行を登録する（冪等）
  python3 <このフォルダ>/orca-updater-guard.py --ensure     Orca があり、登録が無いか道具が古いときだけ --install する
  python3 <このフォルダ>/orca-updater-guard.py --uninstall  登録を外す（退避したファイルは残す）

退避の決まり:
  - 退避先は同じフォルダの installer.exe.bak の1つだけで、毎回上書きする（約220〜270MB より増えない）
  - 退避のたびに、Orca と同じ配布元へ Range 付きの要求を1回送り、応答のヘッダだけを見る。206 で正しい区間が返れば
    差分取得が効く端末なので触らない。確かめられなければ触らず、次の回に回す
  - installer.exe か pending の中が QUIET_MIN 分以内に動いていれば、更新の途中とみて次の回に回す
  - 間隔は1時間。Orca は1日に2版ほど出る時期があり、1日1回では次の更新に間に合わないことがある
登録では、道具を %LOCALAPPDATA%/orca-updater-guard に写してそこから動かす（作業場や submodule の状態に左右されない）。
Mac は update.zip を元に同じ差分取得をするが、この道具は扱わない。
"""
import os, re, shutil, subprocess, sys, time
import urllib.error, urllib.request
from datetime import datetime
from pathlib import Path

TASK = 'orca-updater-guard'
WIN = os.name == 'nt'
LOCAL = Path(os.environ.get('LOCALAPPDATA') or Path.home() / 'AppData/Local')
CACHE = LOCAL / 'orca-updater'
ORCA = LOCAL / 'Programs/orca/Orca.exe'
HOME = LOCAL / 'orca-updater-guard'   # 道具の写しと記録
URL = 'https://github.com/stablyai/orca/releases/latest/download/orca-windows-setup.exe'
FIRST, LAST = 100, 1123               # 試しに求める区間
QUIET_MIN = 10
INTERVAL_MIN = 60
SELF = Path(__file__).resolve()


def log(msg, dry=False):
    if sys.stdout is not None:        # pythonw では None
        print(msg)
    if dry:
        return
    HOME.mkdir(parents=True, exist_ok=True)
    with open(HOME / 'guard.log', 'a', encoding='utf-8') as fh:
        fh.write(f'{datetime.now():%F %T} {msg}\n')


def probe(url=URL):
    """部分取得の応答を見る。('ok'|'broken'|'unknown', 説明) を返す。本文は読まずに閉じる。"""
    req = urllib.request.Request(url, headers={
        'Range': f'bytes={FIRST}-{LAST}', 'Accept': '*/*', 'User-Agent': 'orca-updater-guard'})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            status, rng, size = r.status, r.headers.get('Content-Range') or '', r.headers.get('Content-Length')
    except (OSError, ValueError) as e:   # URLError・HTTPError・タイムアウトは OSError
        return 'unknown', f'{type(e).__name__}: {e}'
    if status == 206 and re.match(rf'bytes {FIRST}-{LAST}/', rng):
        return 'ok', f'206 {rng}'
    if status in (200, 206):
        return 'broken', f'{status} Content-Range={rng or "なし"} Content-Length={size}'
    return 'unknown', f'HTTP {status}'


def last_change(cache):
    """installer.exe と pending の中の、最後に動いた時刻。
    写しは元の更新時刻を引き継ぐことがあるので、作られた時刻（Windows の st_ctime）も見る。"""
    newest = 0
    pending = cache / 'pending'
    for p in [cache / 'installer.exe', *(pending.rglob('*') if pending.is_dir() else [])]:
        try:
            st = p.stat()
        except OSError:
            continue
        newest = max(newest, st.st_mtime, st.st_ctime)
    return newest


def run(dry, cache=None, check=probe, now=None):
    cache = cache or CACHE
    src, bak = cache / 'installer.exe', cache / 'installer.exe.bak'
    if not src.is_file():
        if dry:
            log('することなし：installer.exe が無い（次の更新は全体取得になる）', dry)
        return 0
    age = ((now or time.time()) - last_change(cache)) / 60
    if age < QUIET_MIN:
        log(f'見送り：{age:.0f} 分前に更新のファイルが動いた', dry)
        return 0
    state, why = check()
    if state != 'broken':
        # 効く端末で毎時の記録が溜まらないように、ok は書かない
        log(f'そのまま：部分取得は{"効く" if state == "ok" else "確かめられない"}（{why}）', dry or state == 'ok')
        return 0
    if dry:
        log(f'退避する：部分取得が壊れている（{why}）', dry)
        return 0
    try:
        os.replace(src, bak)
    except OSError as e:
        log(f'退避できない（次の回にやり直す）：{type(e).__name__}: {e}')
        return 1
    log(f'退避した：{bak}（{bak.stat().st_size} バイト。{why}）')
    return 0


def quiet_run(args):
    return subprocess.run(args, capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW if WIN else 0)


def registered():
    return quiet_run(['schtasks', '/Query', '/TN', TASK]).returncode == 0


def install():
    state, why = probe()
    if state == 'ok':
        print(f'登録しない：この端末は部分取得が効く（{why}）')
        return 0
    if state == 'unknown':
        print(f'登録しない：部分取得を確かめられない（{why}）。つながる状態で流し直す')
        return 1
    HOME.mkdir(parents=True, exist_ok=True)
    tool = HOME / SELF.name
    if SELF != tool:
        shutil.copyfile(SELF, tool)
    # pythonw は窓を出さない。無ければ（ストア版など）python で動かす
    pyw = Path(sys.executable).with_name('pythonw.exe')
    exe = pyw if pyw.exists() else sys.executable
    ps = f'''$ErrorActionPreference = 'Stop'
$a = New-ScheduledTaskAction -Execute '{exe}' -Argument '"{tool}"'
$t = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes {INTERVAL_MIN})
$s = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 5)
$p = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\\$env:USERNAME" -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName '{TASK}' -Action $a -Trigger $t -Settings $s -Principal $p -Force | Out-Null
'''
    subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-Command', ps], check=True)
    print(f'登録：タスク {TASK}（{INTERVAL_MIN} 分おき。{why}。道具と記録は {HOME}）')
    return 0


def ensure():
    if not ORCA.exists():
        return 0
    tool = HOME / SELF.name
    if registered() and tool.exists() and tool.read_bytes() == SELF.read_bytes():
        return 0
    return install()


def main(argv):
    arg = argv[1] if len(argv) > 1 else ''
    if arg not in ('', '--dry-run', '--install', '--ensure', '--uninstall'):
        sys.exit(__doc__)
    if not WIN:
        print('Windows だけの道具なので、何もしない')
        return 0
    if arg == '--install':
        return install()
    if arg == '--ensure':
        return ensure()
    if arg == '--uninstall':
        if registered() and quiet_run(['schtasks', '/Delete', '/TN', TASK, '/F']).returncode != 0:
            print(f'外せない：タスク {TASK}')
            return 1
        print(f'外した：タスク {TASK}（{HOME} と退避したファイルは残した）')
        return 0
    return run(arg == '--dry-run')


if __name__ == '__main__':
    sys.exit(main(sys.argv))
