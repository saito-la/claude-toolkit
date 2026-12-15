#!/usr/bin/env python3
"""orca-bot-fresh-chat.py

この端末の Orca の bot の Home Chat を、IDLE_MIN 分動きが無ければ新しくする（orca bot new-chat）。
Mac は LaunchAgent（com.saito.orca-bot-fresh-chat）、Windows はタスクスケジューラのタスク（orca-bot-fresh-chat）から
INTERVAL 秒おきに呼ぶ。bot に頼まず CLI で直接切り替えるので、トークンは使わない。決めた理由は bots.md の10節。

使い方（Windows は python3 を py -3 に読み替える）:
  python3 <このフォルダ>/orca-bot-fresh-chat.py              本番（launchd・タスクスケジューラが呼ぶ）
  python3 <このフォルダ>/orca-bot-fresh-chat.py --dry-run    各 bot の状態と、することを出すだけ
  python3 <このフォルダ>/orca-bot-fresh-chat.py --install    定期実行を登録する（冪等。登録し直す）
  python3 <このフォルダ>/orca-bot-fresh-chat.py --ensure     Orca があり、登録が無いか正本と違うときだけ --install する
                                                             （ai-environment の日次の同期が毎晩呼ぶ。bot を置いた端末で
                                                             入れ忘れないように。2026-12-15、700d4m002 で1週間抜けた）
  python3 <このフォルダ>/orca-bot-fresh-chat.py --uninstall  登録を外す

Windows の登録はログオン中だけ動くタスクで、pythonw で起動し、orca も窓を出さずに呼ぶ（10分おきに窓が開かないように）。
ノート型で電池のときも動かす。orca の出力は UTF-8 で読む（既定の cp932 で読むと日本語で落ちる。2026-12-06、311C4W991）。

新しくする条件（すべて満たすとき）:
  - この端末に置いた bot（orca bot list で server の付かないもの）で、止めていない
  - Home Chat に一度は話しかけてある（lastAsked がある）。新しくしたばかりのチャットは触らない
  - Home Chat の最後の動き（lastActivityAt）から IDLE_MIN 分を超えている
  - Home Chat のセッションが動いていない（orca agent list の state が done か、一覧に無い）。
    作業中・許可待ち・返事待ちのときは待つ
"""
import json, os, shutil, subprocess, sys, time
from datetime import datetime

LABEL = 'com.saito.orca-bot-fresh-chat'
TASK = 'orca-bot-fresh-chat'   # Windows のタスクの名前
WIN = os.name == 'nt'
IDLE_MIN = 60     # Claude Code が頼むキャッシュの寿命（1時間）。これを過ぎると次の依頼で文脈全体を書き直すことになる
INTERVAL = 600    # 確かめる間隔（秒）。新しくなるのは最後の動きから 60〜70 分の間
STATE = os.path.expanduser('~/.local/state/orca-bot-fresh-chat')
LOG = f'{STATE}/orca-bot-fresh-chat.log'
SELF = os.path.abspath(__file__)
# launchd の PATH には入っていないので、Homebrew・管理者権限なしで入れた場合（orca-install-user.sh）の置き場も探す
ORCA = shutil.which('orca') or next((p for p in map(os.path.expanduser, (
    '/opt/homebrew/bin/orca', '~/.local/bin/orca', '/Applications/Orca.app/Contents/Resources/bin/orca',
    '~/Applications/Orca.app/Contents/Resources/bin/orca',
    '~/AppData/Local/Programs/orca/resources/bin/orca.exe')) if os.path.exists(p)), 'orca')


def log(msg, dry):
    line = f'{datetime.now():%F %T} {msg}'
    if dry:
        print(line)
        return
    os.makedirs(STATE, exist_ok=True)
    with open(LOG, 'a', encoding='utf-8') as fh:
        fh.write(line + '\n')


def orca(*args):
    r = subprocess.run([ORCA, *args, '--json'], capture_output=True, text=True, encoding='utf-8', errors='replace',
                       timeout=60, creationflags=subprocess.CREATE_NO_WINDOW if WIN else 0)
    if r.returncode != 0:
        raise RuntimeError(f'orca {" ".join(args)}: {(r.stderr or r.stdout).strip()[:200]}')
    return json.loads(r.stdout)['result']


def run(dry):
    try:
        bots = [b for b in orca('bot', 'list')['bots'] if not b.get('server') and not b.get('paused')]
        states = {a.get('orcaSessionId'): a.get('state') for a in orca('agent', 'list')['agents']}
    except (RuntimeError, OSError, ValueError, KeyError, subprocess.TimeoutExpired) as e:
        # Orca が動いていない・更新中など。次の回にまた確かめる
        log(f'skip: {e}', dry)
        return
    now = time.time() * 1000
    for b in bots:
        try:
            home = next((c for c in orca('bot', 'chats', '--bot', b['name'])['chats'] if c.get('home')), None)
        except (RuntimeError, ValueError, KeyError, subprocess.TimeoutExpired) as e:
            log(f'{b["name"]}: skip: {e}', dry)
            continue
        if not home:
            continue
        idle = (now - (home.get('lastActivityAt') or now)) / 60000
        state = states.get(home['id'])
        why = ('まだ話しかけていない' if not home.get('lastAsked') else
               f'最後の動きから {idle:.0f} 分' if idle <= IDLE_MIN else
               f'セッションが {state}' if state not in (None, 'done') else None)
        if why:
            if dry:
                log(f'{b["name"]}: そのまま（{why}。chat {home["id"][:8]}）', dry)
            continue
        if dry:
            log(f'{b["name"]}: 新しくする（最後の動きから {idle:.0f} 分。chat {home["id"][:8]}）', dry)
            continue
        try:
            orca('bot', 'new-chat', '--bot', b['name'])
            log(f'{b["name"]}: 新しくした（最後の動きから {idle:.0f} 分。前の chat {home["id"][:8]}）', dry)
        except (RuntimeError, ValueError, subprocess.TimeoutExpired) as e:
            log(f'{b["name"]}: 失敗: {e}', dry)


def install_windows():
    # pythonw は窓を出さない。無ければ（ストア版など）python で動かす
    pyw = os.path.join(os.path.dirname(sys.executable), 'pythonw.exe')
    exe = pyw if os.path.exists(pyw) else sys.executable
    os.makedirs(STATE, exist_ok=True)
    ps = f'''$ErrorActionPreference = 'Stop'
$a = New-ScheduledTaskAction -Execute '{exe}' -Argument '"{SELF}"'
$t = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Seconds {INTERVAL})
$s = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 5)
$p = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\\$env:USERNAME" -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName '{TASK}' -Action $a -Trigger $t -Settings $s -Principal $p -Force | Out-Null
'''
    subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-Command', ps], check=True)
    print(f'登録: タスク {TASK}（{INTERVAL} 秒おき。Home Chat が {IDLE_MIN} 分動かなければ新しくする。ログ {LOG}）')


PLIST = os.path.expanduser(f'~/Library/LaunchAgents/{LABEL}.plist')


def plist_text():
    return f'''<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>{LABEL}</string>
  <key>ProgramArguments</key>
  <array><string>/usr/bin/python3</string><string>{SELF}</string></array>
  <key>StartInterval</key><integer>{INTERVAL}</integer>
  <key>RunAtLoad</key><true/>
  <key>StandardOutPath</key><string>{STATE}/launchd.out.log</string>
  <key>StandardErrorPath</key><string>{STATE}/launchd.err.log</string>
</dict></plist>
'''


def install():
    if WIN:
        return install_windows()
    os.makedirs(os.path.dirname(PLIST), exist_ok=True)
    os.makedirs(STATE, exist_ok=True)
    with open(PLIST, 'w', encoding='utf-8') as fh:
        fh.write(plist_text())
    # bootout は非同期で、外れ終わる前に bootstrap すると「Input/output error」で落ちるので、外れるのを待つ
    domain = f'gui/{os.getuid()}'
    subprocess.run(['launchctl', 'bootout', f'{domain}/{LABEL}'], capture_output=True)
    for _ in range(30):
        if subprocess.run(['launchctl', 'print', f'{domain}/{LABEL}'], capture_output=True).returncode != 0:
            break
        time.sleep(1)
    subprocess.run(['launchctl', 'bootstrap', domain, PLIST], check=True)
    print(f'登録: {LABEL}（{INTERVAL} 秒おき。Home Chat が {IDLE_MIN} 分動かなければ新しくする）')


def ensure():
    # Orca の無い端末には入れない（bot が置かれない）
    if not os.path.exists(ORCA) and not shutil.which(ORCA):
        return
    if WIN:
        ok = subprocess.run(['schtasks', '/Query', '/TN', TASK], capture_output=True,
                            creationflags=subprocess.CREATE_NO_WINDOW).returncode == 0
    else:
        try:
            with open(PLIST, encoding='utf-8') as fh:
                same = fh.read() == plist_text()
        except OSError:
            same = False
        # ファイルだけ正本どおりで、読み込まれた定義が古い・外れている形も入れ直す
        loaded = subprocess.run(['launchctl', 'print', f'gui/{os.getuid()}/{LABEL}'], capture_output=True, text=True)
        ok = same and loaded.returncode == 0 and SELF in loaded.stdout
    if not ok:
        install()


if __name__ == '__main__':
    arg = sys.argv[1] if len(sys.argv) > 1 else ''
    if arg == '--install':
        install()
    elif arg == '--ensure':
        ensure()
    elif arg == '--uninstall' and WIN:
        subprocess.run(['schtasks', '/Delete', '/TN', TASK, '/F'], capture_output=True)
        print(f'外した: タスク {TASK}')
    elif arg == '--uninstall':
        subprocess.run(['launchctl', 'bootout', f'gui/{os.getuid()}/{LABEL}'], capture_output=True)
        plist = os.path.expanduser(f'~/Library/LaunchAgents/{LABEL}.plist')
        if os.path.exists(plist):
            os.makedirs(STATE, exist_ok=True)
            os.replace(plist, f'{STATE}/{LABEL}.plist.removed')
        print(f'外した: {LABEL}（plist は {STATE} に退避した）')
    elif arg in ('', '--dry-run'):
        run(arg == '--dry-run')
    else:
        sys.exit(__doc__)
