#!/usr/bin/env python3
"""AI活用の月次報告の定期実行を登録する（Windows はタスク スケジューラ、Mac は launchd）。

組織の配布物のインストーラから呼ぶか、単独で動かす。何度実行しても同じ状態になる。

  python register.py --profile <組織の設定.json>         氏名を聞き（初回だけ）、設定を書き、毎日 10:00 の定期実行を登録する
  python register.py --profile <組織の設定.json> --off   定期実行を外す（設定と報告は残す）
  python register.py --profile <組織の設定.json> --name 齋藤俊樹   氏名を聞かずに渡す（Claude から実行するときなど、画面で入力できないとき）

組織の設定（profile）の書き方は README.md と profile.example.json。各自の設定は
~/.config/<profile の id>/monthly-report.json に書く。定期実行は毎日動くが、run.mjs が同じ月の報告を
1回しか作らない。月初めに端末が起動していなかったときも、次に動いたときに前月の分を作る。

Mac では、動かすのに要るファイル（この フォルダ・tools/box/box.py・組織の設定と afterRun のスクリプト）を
~/.config/<id>/monthly-report-app/ に写し、定期実行はその写しを動かす。macOS のプライバシー保護（TCC）は、
launchd から起動したプログラムに ~/Desktop・~/Documents・~/Downloads・iCloud Drive・外付けのボリュームを
読ませないので、配布リポジトリをそこに置いた端末では元の場所の run.mjs を開けずに止まる（EPERM）。
Node.js にフルディスクアクセスを与えれば読めるが、その Node.js で動くすべてのプログラムに全ファイルを
読ませることになるので求めない。写しは register.py を実行するたび（配布物のインストーラを実行し直すたび）に作り直す。
"""

import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def arg(name):
    if name in sys.argv:
        i = sys.argv.index(name)
        if i + 1 < len(sys.argv):
            return sys.argv[i + 1]
    return None


PROFILE = Path(arg("--profile") or "").resolve() if arg("--profile") else None
if not PROFILE or not PROFILE.is_file():
    sys.exit("使い方: python register.py --profile <組織の設定.json> [--off]")
P = json.loads(PROFILE.read_text(encoding="utf-8"))
CONF_DIR = Path.home() / ".config" / P["id"]
CONF = CONF_DIR / "monthly-report.json"
TASK = f"{P['org']} AI活用 月次報告"
LABEL = f"jp.{P['id']}.monthly-report"


def which(*names):
    for n in names:
        p = shutil.which(n)
        if p:
            return p
    return ""


def load():
    try:
        return json.loads(CONF.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save(conf):
    CONF_DIR.mkdir(parents=True, exist_ok=True)
    CONF.write_text(json.dumps(conf, ensure_ascii=False, indent=2), encoding="utf-8")


def app_dir():
    return CONF_DIR / "monthly-report-app"


def install_app():
    """Mac の定期実行が読むファイルを ~/.config/<id>/monthly-report-app/ に写し、(run.mjs, 組織の設定) の写しの場所を返す。
    写しは monthly-report/（この フォルダの .mjs・.md・.json）、box/box.py、org/（組織の設定と afterRun のスクリプト）"""
    app = app_dir()
    tmp = app.with_name(app.name + ".new")
    shutil.rmtree(tmp, ignore_errors=True)  # 前回に途中で止まった写しの残り（このスクリプトが作るもの）
    (tmp / "monthly-report").mkdir(parents=True)
    for f in HERE.iterdir():
        if f.is_file() and f.suffix in (".mjs", ".md", ".json"):
            shutil.copy2(f, tmp / "monthly-report" / f.name)
    (tmp / "box").mkdir()
    shutil.copy2(HERE.parent / "box" / "box.py", tmp / "box" / "box.py")
    (tmp / "org").mkdir()
    shutil.copy2(PROFILE, tmp / "org" / PROFILE.name)
    for rel in P.get("afterRun") or []:
        src = (PROFILE.parent / rel).resolve()
        dst = tmp / "org" / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
    shutil.rmtree(app, ignore_errors=True)  # 前回の写し（このスクリプトが作るもの）
    tmp.rename(app)
    return app / "monthly-report" / "run.mjs", app / "org" / PROFILE.name


def register_windows(node):
    # 日本語のタスク名・引数は PowerShell のスクリプトをファイルに書いてから渡す（引数で渡すと崩れる）
    ps1 = CONF_DIR / "register-monthly-report.ps1"
    script = f"""
$action = New-ScheduledTaskAction -Execute '{node}' -Argument '"{HERE / "run.mjs"}" --profile "{PROFILE}"' -WorkingDirectory '{HERE}'
$trigger = New-ScheduledTaskTrigger -Daily -At 10:00
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Hours 1)
Register-ScheduledTask -TaskName '{TASK}' -Action $action -Trigger $trigger -Settings $settings -Force | Out-Null
"""
    ps1.write_text(script, encoding="utf-8-sig")
    shell = which("pwsh", "powershell")
    r = subprocess.run([shell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps1)], capture_output=True, text=True)
    ps1.unlink(missing_ok=True)
    return r.returncode == 0, (r.stderr or r.stdout).strip()


def unregister_windows():
    ps1 = CONF_DIR / "unregister-monthly-report.ps1"
    ps1.write_text(f"Unregister-ScheduledTask -TaskName '{TASK}' -Confirm:$false -ErrorAction SilentlyContinue\n", encoding="utf-8-sig")
    subprocess.run([which("pwsh", "powershell"), "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps1)], capture_output=True)
    ps1.unlink(missing_ok=True)


def plist_path():
    return Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"


def register_mac(node, run, profile):
    path_env = os.pathsep.join(dict.fromkeys(
        [str(Path(node).parent), str(Path(load().get("claude") or "/usr/local/bin/claude").parent),
         "/opt/homebrew/bin", "/usr/local/bin", "/usr/bin", "/bin"]))
    log = CONF_DIR / "monthly-report" / "launchd.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    plist = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>{LABEL}</string>
  <key>ProgramArguments</key><array><string>{node}</string><string>{run}</string><string>--profile</string><string>{profile}</string></array>
  <key>WorkingDirectory</key><string>{run.parent}</string>
  <key>EnvironmentVariables</key><dict><key>PATH</key><string>{path_env}</string></dict>
  <key>StartCalendarInterval</key><dict><key>Hour</key><integer>10</integer><key>Minute</key><integer>0</integer></dict>
  <key>StandardOutPath</key><string>{log}</string>
  <key>StandardErrorPath</key><string>{log}</string>
</dict></plist>
"""
    p = plist_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    uid = os.getuid()
    subprocess.run(["launchctl", "bootout", f"gui/{uid}/{LABEL}"], capture_output=True)
    p.write_text(plist, encoding="utf-8")
    r = subprocess.run(["launchctl", "bootstrap", f"gui/{uid}", str(p)], capture_output=True, text=True)
    return r.returncode == 0, r.stderr.strip()


def unregister_mac():
    subprocess.run(["launchctl", "bootout", f"gui/{os.getuid()}/{LABEL}"], capture_output=True)
    plist_path().unlink(missing_ok=True)
    shutil.rmtree(app_dir(), ignore_errors=True)  # register.py が作った写し


def main():
    system = platform.system()
    if "--off" in sys.argv:
        unregister_windows() if system == "Windows" else unregister_mac()
        print("✅ AI活用の月次報告の定期実行を外しました")
        return

    print("── AI活用の月次報告 ──")
    claude = which("claude.exe", "claude.cmd", "claude") if system == "Windows" else which("claude")
    if not claude:
        local = Path.home() / ".local" / "bin" / ("claude.exe" if system == "Windows" else "claude")
        claude = str(local) if local.exists() else ""
    node = which("node.exe", "node") if system == "Windows" else which("node")
    if not claude or not node:
        print("ℹ️  Claude Code か Node.js が見つからないので、月次報告の定期実行は登録しません")
        return

    conf = load()
    given = (arg("--name") or "").replace(" ", "").replace("　", "")
    if given:
        conf["name"] = given
    if not conf.get("name"):
        if not sys.stdin.isatty():
            print("ℹ️  氏名を聞けないので、月次報告の定期実行は登録しません（端末の画面から実行し直すか、--name で氏名を渡してください）")
            return
        try:
            name = input("月次報告に使う氏名を漢字で入力してください（例：齋藤俊樹。空白なし）: ").strip().replace(" ", "").replace("　", "")
        except EOFError:
            name = ""
        if not name:
            print("ℹ️  氏名が空なので、月次報告の定期実行は登録しません")
            return
        conf["name"] = name
    conf.pop("box", None)  # 2026-12 より前の形（Box のアカウントは profile が持つ）
    conf.pop("repo", None)
    # Mac は写しを動かす（冒頭の説明）。手で動かすとき（/monthly-claude-report）も同じ写しを使う
    run, profile = install_app() if system != "Windows" else (HERE / "run.mjs", PROFILE)
    conf.update({"claude": claude, "node": node, "python": sys.executable,
                 "run": str(run), "profile": str(profile)})
    gh = which("gh.exe", "gh") if system == "Windows" else which("gh")
    if gh:  # profile.githubIssue で Issue を作るときに使う。定期実行は PATH が短いことがあるので場所を持つ
        conf["gh"] = gh
    save(conf)

    ok, err = register_windows(node) if system == "Windows" else register_mac(node, run, profile)
    if ok:
        print(f"✅ 毎日 10:00 に前月の報告が済んでいるかを確かめ、無ければ作って Box の {P.get('boxPath', P['boxFolder'])} に置きます（氏名：{conf['name']}）")
        print(f"   Box にログインしていなければ、報告は手元（{CONF_DIR / 'monthly-report' / 'reports'}）に置き、box login {P['boxAccount']} の後の実行でまとめて置きます")
    else:
        print(f"⚠️  定期実行を登録できませんでした：{err[:300]}")


if __name__ == "__main__":
    main()
