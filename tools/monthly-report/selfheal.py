"""Mac の月次報告の定期実行を、Claude Code の中から新しい形に直す（README.md「3.」）。

配布リポジトリを更新しただけで（インストーラを実行し直さずに）、定期実行が新しい形（~/.config/<id>/monthly-report-app/ の
写しを動かす）に切り替わり、写しも新しくなるようにする。launchd から動く定期実行は ~/Desktop などを読めないので
自分では直せない。一方、Claude Code の中で動くフック（hooks/pj-ended-reset.py・statusline.py。install.py が
配布リポジトリへのリンクで置き、settings.json に登録している）は、リポジトリの更新で中身が新しくなり、本人の
画面のアプリの権限で動くので ~/Desktop も読める。そこからこのファイルを読み込んで maybe_heal() を呼ぶ。

- 6時間に1回だけ確かめる（~/.config/claude-toolkit/monthly-report-heal.stamp の時刻を見る。ふだんは stat 1回で終わる）
- launchd の jp.<id>.monthly-report が写しを指していない（古い形）か、写しが元のファイルと違う（古い写し）ときだけ、
  register.py --profile <組織の設定> を切り離して動かす。氏名は各自の設定にあるので聞かない
- 配布リポジトリが claude-toolkit を submodule で持つなら、そのリポジトリに submodule.recurse=true を入れ、
  次からは git pull だけで claude-toolkit の中身も新しくなるようにする
- Mac 以外は何もしない（Windows のタスク スケジューラは元の場所を読めるので、更新で新しい run.mjs が動く）
- どこで失敗しても例外を外に出さない（呼ぶ側のフックと Claude Code を止めない）

register.py もこのファイルの app_files() と fingerprint() で写しを作り、指紋を書く。
"""

import hashlib
import json
import os
import platform
import plistlib
import subprocess
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
STAMP = Path.home() / ".config" / "claude-toolkit" / "monthly-report-heal.stamp"
INTERVAL = 6 * 3600


def app_files(tool_dir, profile_path):
    """写しに入れるファイル：[(元のファイル, 写しの中の相対の場所)]。tool_dir は tools/monthly-report"""
    tool_dir, profile_path = Path(tool_dir), Path(profile_path)
    out = [(f, f"monthly-report/{f.name}") for f in sorted(tool_dir.iterdir())
           if f.is_file() and f.suffix in (".mjs", ".md", ".json")]
    out.append((tool_dir.parent / "box" / "box.py", "box/box.py"))
    out.append((profile_path, f"org/{profile_path.name}"))
    try:
        profile = json.loads(profile_path.read_text(encoding="utf-8"))
    except Exception:
        profile = {}
    for rel in profile.get("afterRun") or []:
        out.append(((profile_path.parent / rel).resolve(), f"org/{rel}"))
    return out


def fingerprint(files):
    h = hashlib.sha1()
    for src, rel in files:
        h.update(rel.encode("utf-8") + b"\0")
        try:
            h.update(Path(src).read_bytes())
        except OSError:
            h.update(b"<missing>")
    return h.hexdigest()


def _heal(plist):
    label = plist.name[: -len(".plist")]
    pid = label[len("jp."): -len(".monthly-report")]
    conf_dir = Path.home() / ".config" / pid
    app = conf_dir / "monthly-report-app"
    args = plistlib.loads(plist.read_bytes()).get("ProgramArguments") or []
    if len(args) < 4:
        return
    run, profile = Path(args[1]), Path(args[3])
    if app in run.parents:
        # 新しい形：写しを作った元（source.json）と今の元を比べる
        try:
            src = json.loads((app / "source.json").read_text(encoding="utf-8"))
        except Exception:
            return
        tool_dir, orig_profile = Path(src["toolDir"]), Path(src["profile"])
        if not (tool_dir / "register.py").is_file() or not orig_profile.is_file():
            return
        if fingerprint(app_files(tool_dir, orig_profile)) == src.get("fingerprint"):
            return
    else:
        # 古い形：登録が指す元の場所の register.py で登録し直す。それが古い版なら、このフックの版を使う
        tool_dir, orig_profile = run.parent, profile
        if not orig_profile.is_file():
            return
        reg = tool_dir / "register.py"
        if not reg.is_file() or "install_app" not in reg.read_text(encoding="utf-8", errors="replace"):
            tool_dir = HERE
    lock = conf_dir / "monthly-report" / "run.lock"
    try:
        if time.time() - lock.stat().st_mtime < 3 * 3600:
            return  # 月次報告が動いている間は登録し直さない（launchctl bootout で止めてしまう）。次の機会に直す
    except FileNotFoundError:
        pass
    try:
        conf = json.loads((conf_dir / "monthly-report.json").read_text(encoding="utf-8"))
    except Exception:
        return
    if not conf.get("name"):
        return
    py = conf.get("python") or "python3"
    log = conf_dir / "monthly-report" / "selfheal.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    with open(log, "a", encoding="utf-8") as f:
        f.write(f"{time.strftime('%Y-%m-%dT%H:%M:%S')} 登録し直す（{'写しが古い' if app in run.parents else '古い形'}）\n")
        f.flush()
        subprocess.Popen([py, str(tool_dir / "register.py"), "--profile", str(orig_profile)],
                         stdin=subprocess.DEVNULL, stdout=f, stderr=f, start_new_session=True)


def _recurse_submodules():
    """claude-toolkit を submodule で持つ配布リポジトリに submodule.recurse=true を入れる（git pull だけで中身も新しくなる）"""
    root = HERE.parent.parent
    r = subprocess.run(["git", "-C", str(root), "rev-parse", "--show-superproject-working-tree"],
                       capture_output=True, text=True, timeout=5)
    sup = r.stdout.strip()
    if not sup:
        return
    cur = subprocess.run(["git", "-C", sup, "config", "--local", "--get", "submodule.recurse"],
                         capture_output=True, text=True, timeout=5).stdout.strip()
    if cur == "":
        subprocess.run(["git", "-C", sup, "config", "--local", "submodule.recurse", "true"],
                       capture_output=True, timeout=5)


def maybe_heal(force=False):
    try:
        if platform.system() != "Darwin":
            return
        if not force:
            try:
                if time.time() - STAMP.stat().st_mtime < INTERVAL:
                    return
            except FileNotFoundError:
                pass
        STAMP.parent.mkdir(parents=True, exist_ok=True)
        STAMP.touch()
        for plist in (Path.home() / "Library" / "LaunchAgents").glob("jp.*.monthly-report.plist"):
            try:
                _heal(plist)
            except Exception:
                pass
        try:
            _recurse_submodules()
        except Exception:
            pass
    except Exception:
        pass


if __name__ == "__main__":
    maybe_heal(force=True)
