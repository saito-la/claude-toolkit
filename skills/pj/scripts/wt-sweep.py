#!/usr/bin/env python3
"""wt-sweep.py — 終了を宣言して統合した Orca の作業場を閉じて消す。

    python3 wt-sweep.py [--exclude <作業場のパス>] [--dry-run]
    python3 wt-sweep.py --only <作業場のパス> [--wait <秒>]    # Stop フック（hooks/pj-ended-sweep.py）から

閉じ方の決まりは2つ（2026-12-28）。人の指示で開いた会話の作業場は、人が終了を宣言したときだけ、その処理の終わりに閉じる。
AI が作業のために `git worktree add` で作った作業場は、用が済めば宣言が無くても消す（ai_made）。

人の会話の作業場は、終了の手順の wt-finish.sh が印（その worktree の git-dir の中の `pj-ended`）を付けたものだけが対象。
印は「齋藤が終了を宣言し、統合が済み、その後に齋藤の発言が無い」ことを表す。終了の後に齋藤が何か
打てば、UserPromptSubmit のフック（hooks/pj-ended-reset.py）が印を消すので、続いている会話は対象にならない。
時間や待機の検出を閉じる合図にはしない（2026-12-08、待機の検出で閉じる片付けが、続いていた会話の作業場まで
閉じた）。次の確かめは、印のある作業場を誤って消さないための歯止めとしてだけ使う。

- 最後の動きから GRACE_MIN 分たっている（ほかの作業場を見るときだけ。--only では見ない）
- Orca が報告するエージェントが、作業中・許可待ち・入力待ちでない
- 未コミットの変更が無く、origin/<既定ブランチ> に無いコミットが無い
- git 管理外の原本が無い（pj-platform.sh の pj_ignored_originals。キャッシュやビルドの出力は数えない）
- サブモジュールの中（入れ子も）にも、未コミットの変更・git 管理外の原本・リモートに無いコミットや stash が無い

閉じ方は Orca の端末を閉じてから `orca worktree rm --delete-branch`。ふつうは --force を付けず、Orca に未コミット等を
確かめ直させる。サブモジュールを展開した作業場だけは、変更が無くても git が --force なしでは消さないので
（2026-12-27）、上の確かめを消す直前にもう一度通してから --force を付ける。サブモジュールの git-dir は作業場ごとに
あり、作業場と一緒に消えるため、中のコミットがどのブランチのものでもリモートにあることを求める。
ふつうは、終了の手順を終えたセッションの応答の終わりに、Stop フックが --only で切り離して呼び、
その作業場を閉じる。自分の端末を閉じるとそのセッションも止まるが、呼ぶのは応答を終えた後で、このプロセスは
端末から切り離されているので、閉じた後も動き続ける。--only の判断は残す理由も含めて記録に残す。
引数なしの呼び出しは、それが閉じ損ねたものの拾い直しで、wt-finish.sh の最後（自分の作業場は --exclude で外す。
応答の途中に自分の端末を閉じないため）と pj-orca.sh の起動時に呼ばれる。常駐は置かない。

削除は途中で失敗することがある（Windows では、使用中のフォルダがあると、追跡ファイルの一部だけが消えて
作業場が残る。2026-12-24）。失敗したら git-dir に `pj-remove-failed` を残す。中身はそのときの終了の印の時刻で、
印が置き直されたら前の失敗は無効になる。この記録があり、変更が作業ツリーでのファイルの削除だけの作業場は、
ほかの確かめがすべて通れば、消えたファイルを戻してから消し直す。記録が無ければ、利用者が消したものとみて残す。
--only は間をおいて RETRY_SEC の回数だけやり直す。引数なしの拾い直しは wt-finish.sh を待たせるので1回だけ試す。

AI が作った作業場は、Orca が作った記録（createdAt）が無く、会話も端末も無いことで見分ける。作った AI が消し忘れたときの
拾い直しで、使っている途中のものを消さないよう、最後の commit・checkout から AI_QUIET_HOURS 時間たち、残すものが無い
ときだけ印を付けて、同じ手順で消す。残すものがあれば消さず、下の確認待ちに回す。

引数なしの呼び出しは、終了の印が無いまま動きが止まった作業場も見る。終了を宣言せずに離れた作業場には印が付かず、
誰にも知らされないまま残るため（2026-12-28）。STALE_DAYS 日動きが無ければ、Orca のボードで「確認待ち」・未読にし、
理由をコメントに書く。閉じも消しもせず、続けるか終えるかは人が決める。同じ止まり方に付けるのは1回だけで（git-dir の
`pj-stale` に、そのときの最後の動きの時刻を残す）、動きが戻れば、次の回で「進行中」に戻してコメントを消す。
ピン留めした作業場は、残すと決めたものとみて付けない。

記録は ~/.cache/pj/wt-cleanup.log。何もせずに終わるときも、その理由（Orca が見つからない・一覧が読めない）を
1行残す（2026-12-13、Windows で一覧の読み取りが黙って失敗し、印のある作業場が残り続けた）。

Windows での注意。子プロセスの出力は UTF-8 として読む（既定の cp932 では Orca の一覧の日本語で読み取りが
失敗する）。Orca が返すパスは `C:/Users/...` のスラッシュ区切りなので、パスの比較は norm() で揃えてから行う。
Orca に渡す `path:` には Orca が返したパスをそのまま使う。
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

GRACE_MIN = float(os.environ.get("PJ_SWEEP_GRACE_MIN", "10"))  # 試すときだけ環境変数で縮める
MARK = "pj-ended"
FAILED = "pj-remove-failed"  # 削除に失敗した記録
RETRY_SEC = (10, 30, 60)  # 削除に失敗した後、やり直すまでの秒数
STALE = "pj-stale"  # 動きが止まったので確認待ちにした記録
STALE_DAYS = float(os.environ.get("PJ_STALE_DAYS", "7"))
STALE_NOTE = "片付けの確認："  # 自分が書いたコメントの目印。ほかのコメントには触らない
AI_QUIET_HOURS = float(os.environ.get("PJ_AI_QUIET_HOURS", "24"))
BUSY = {"working", "blocked", "waiting"}
HERE = Path(__file__).resolve().parent
LOG = Path.home() / ".cache" / "pj" / "wt-cleanup.log"
WS_ROOT = Path.home() / "orca" / "workspaces"
# 呼んだ端末の印を外す。残すと orca worktree rm が「呼び出し元の端末が消す作業場にある」と断ることがある
DROP_ENV = ("ORCA_TERMINAL_HANDLE", "ORCA_PANE_KEY", "ORCA_TAB_ID", "ORCA_WORKTREE_ID", "ORCA_WORKSPACE_ID",
            "ORCA_AGENT_PANE", "ORCA_AGENT_LAUNCH", "ORCA_AGENT_LAUNCH_TOKEN", "ORCA_AGENT_SESSION_ID")
ENV = {k: v for k, v in os.environ.items() if k not in DROP_ENV}


def norm(path):
    """比較用に揃えたパス。Windows では区切りと大文字小文字の違いを消す。"""
    return os.path.normcase(os.path.realpath(path))


def note(path, msg):
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        home = str(Path.home())
        shown = os.path.normpath(str(path)) if path else "-"
        with LOG.open("a", encoding="utf-8") as f:
            f.write(f"{datetime.now():%Y-%m-%d %H:%M:%S} {shown.replace(home, '~', 1)} {msg}\n")
    except OSError:
        pass


def run(args, cwd=None, timeout=60, err=False):
    """終了コードと標準出力を返す。err なら、標準出力が空のとき標準エラーを返す。"""
    try:
        r = subprocess.run(args, cwd=cwd, env=ENV, capture_output=True, encoding="utf-8", errors="replace",
                           timeout=timeout)
        return r.returncode, r.stderr if err and not r.stdout.strip() else r.stdout
    except Exception as e:
        return 1, f"{type(e).__name__}: {e}"


def git(path, *args, timeout=30):
    return run(["git", "-C", str(path), *args], timeout=timeout)


def find_orca():
    c = shutil.which("orca")
    for p in (c, "/Applications/Orca.app/Contents/Resources/bin/orca",
              str(Path.home() / "Applications/Orca.app/Contents/Resources/bin/orca")):
        if p and os.access(p, os.X_OK):
            return p
    return None


def git_dir(path):
    rc, gd = git(path, "rev-parse", "--absolute-git-dir")
    return Path(gd.strip()) if rc == 0 and gd.strip() else None


def marked(path):
    gd = git_dir(path)
    return gd is not None and (gd / MARK).exists()


def request(gd):
    try:
        if gd and not (gd / MARK).exists():
            value = (gd / "pj-end-requested").read_text(encoding="ascii")
            if value.isdecimal() and len(value) <= 20:
                return value
    except (OSError, UnicodeError):
        pass
    return None


def report_request(orca, w, gd, stamp, dry_run):
    """応答前の通信切断を検知して確認待ちにする。統合も削除もしない。"""
    path = w["path"]
    agents = w.get("agents") or []
    status = (agents[0].get("programStatus") or {}) if len(agents) == 1 else {}
    failed = (status.get("state") == "error" and agents[0].get("state") == "done"
              and (status.get("observedAt") or 0) >= int(stamp) // 1_000_000)
    reason = "終了処理がエラーで中断" if failed else "終了依頼あり・統合未確認"
    print("未完了", path, reason, sep=chr(9))
    if not failed or request(gd) != stamp:
        return False
    if dry_run or w.get("workspaceStatus") != "in-progress":
        return True
    rc, _ = run([orca, "worktree", "set", "--worktree", f"path:{path}",
                 "--workspace-status", "in-review", "--unread", "--json"])
    note(path, reason + ("。確認待ちに変更" if rc == 0 else "。状態変更に失敗"))
    return rc == 0


def ai_made(w, ws):
    """AI が git worktree add で作った作業場か。Orca で開いた作業場には必ず作成の時刻がある。"""
    # 作成の時刻を出さない版の Orca では、どれも人のものとみなす
    return (any(x.get("createdAt") for x in ws) and not w.get("createdAt") and not w.get("creatorProvenance")
            and w.get("liveTerminalCount") == 0 and not w.get("agents") and not w.get("isPinned"))


def ai_finished(w, gd, fetched):
    """AI が作った作業場の用が済んだか。しばらく動きが無く、消して失うものが無い。"""
    try:
        last = max((gd / "logs" / "HEAD").stat().st_mtime, (w.get("lastActivityAt") or 0) / 1000)
    except OSError:
        return False
    return time.time() - last >= AI_QUIET_HOURS * 3600 and blocker(w["path"], fetched) is None


def check_stale(orca, w, gd, fetched, dry_run):
    """終了の印が無いまま動きが止まった作業場を、確認待ちにして人に見せる。閉じも消しもしない。"""
    path, last, flag = w["path"], w.get("lastActivityAt") or 0, gd / STALE
    status, comment = w.get("workspaceStatus") or "in-progress", w.get("comment") or ""

    def put(new_status, text, *opts):
        words = ["--comment", text] if not comment or comment.startswith(STALE_NOTE) else []
        return run([orca, "worktree", "set", "--worktree", f"path:{path}", "--workspace-status", new_status,
                    *words, *opts, "--json"])[0] == 0

    try:
        flagged = flag.read_text(encoding="ascii") if flag.exists() else None
        if flagged not in (None, str(last)) and not dry_run:  # 確認待ちにした後に動いた
            if not put("in-progress" if status == "in-review" else status, ""):
                note(path, "動きが戻ったが、確認待ちを外せなかった")
                return
            flag.unlink()
            note(path, "動きが戻ったので確認待ちを外した")
        days = (time.time() * 1000 - last) / 86_400_000
        if (not last or days < STALE_DAYS or w.get("isPinned") or (flagged == str(last) and not dry_run)
                or any(x.get("state") == "working" for x in w.get("agents") or [])):
            return
        why = blocker(path, fetched, offline_ok=True) or "残すものは無い"
        print("放置", path, f"{days:.0f}日動きが無い", why, sep=chr(9))
        if dry_run:
            return
        day = datetime.fromtimestamp(last / 1000)
        ok = put("in-review", f"{STALE_NOTE}{day.month}/{day.day}から動きが無い（{why}）。"
                 "終えるなら、会話で「セッション終了」か、botに「閉じて」", "--unread")
        if ok:
            flag.write_text(str(last), encoding="ascii")
        note(path, f"{days:.0f}日動きが無い（{why}）。" + ("確認待ちに変更" if ok else "状態変更に失敗"))
    except (OSError, UnicodeError) as e:
        note(path, f"動きの止まった作業場の確認に失敗（{type(e).__name__}）")


def watch_request(orca, path, stamp):
    """Stopが届かない場合に備える。終了時と次の発言で停止。削除処理から独立。"""
    key = norm(path)
    if not key.startswith(norm(WS_ROOT) + os.sep):
        return
    gd = git_dir(path)
    for _ in range(60):
        time.sleep(60)
        if request(gd) != stamp:
            return
        for w in worktrees(orca, path):
            if (w.get("hostId") == "local" and w.get("workspaceKind") == "git"
                    and not w.get("isMainWorktree") and norm(w.get("path") or "") == key
                    and report_request(orca, w, gd, stamp, False)):
                return


def mark_time(gd):
    try:
        return str((gd / MARK).stat().st_mtime_ns)
    except OSError:
        return None


def failed_before(gd):
    """今の終了の印のもとで、削除に失敗した記録があるか。"""
    try:
        return (gd / FAILED).read_text(encoding="ascii") == mark_time(gd)
    except (OSError, UnicodeError):
        return False


def deleted_files(path):
    """変更が作業ツリーでのファイルの削除だけなら、そのパス（バイト列）を返す。ほかの変更があれば空。"""
    try:
        r = subprocess.run(["git", "-C", str(path), "status", "--porcelain=v2", "--untracked-files=all", "-z"],
                           env=ENV, capture_output=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return []
    records = [x for x in r.stdout.split(bytes(1)) if x]
    # 「N...」はサブモジュールでない印。サブモジュールは、戻しても中の未統合の作業を確かめられないので扱わない
    if r.returncode or not all(x.startswith(b"1 .D N... ") for x in records):
        return []
    return [x.split(b" ", 8)[8] for x in records]


def restore(path, files):
    """消えたファイルを戻す。checkout-index は -f を付けなければ、今あるファイルを上書きしない。"""
    try:
        r = subprocess.run(["git", "-C", str(path), "checkout-index", "-u", "-z", "--stdin"],
                           input=bytes(1).join(files) + bytes(1), env=ENV, capture_output=True, timeout=120)
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def inspect(path, gd, fetched):
    """（消してはいけない理由か None, 消す前に戻すファイル）を返す。何も変えない。"""
    files = deleted_files(path) if failed_before(gd) else []
    return blocker(path, fetched, bool(files)), files


def error_text(out):
    """Orca の失敗の code と本文を、記録用の1行にする。"""
    try:
        e = json.loads(out)["error"]
        text = f"{e.get('code') or ''}: {e.get('message') or ''}".strip(": ")
    except Exception:
        text = out
    text = " ".join(text.split())
    home = str(Path.home())
    for h in (home, home.replace(os.sep, "/")):
        text = text.replace(h, "~")
    return text[:500] or "理由不明"


def remove(orca, path, gd, fetched, delays):
    """端末を閉じた作業場を消す。失敗したら delays の間をおいてやり直す。毎回、印と原本を確かめ直す。"""
    for delay in (3, *delays):
        time.sleep(delay)
        if not os.path.isdir(path):
            note(path, "作業場のフォルダは既に無い")
            return
        if not (gd / MARK).exists():
            note(path, "端末を閉じた後に終了の印が無いので残す")
            return
        if git_dir(path) != gd:
            why = "git の状態が読めない"
        else:
            why, files = inspect(path, gd, fetched)
            if not why and files:
                ok = restore(path, files)
                note(path, f"前の削除で消えたファイル{len(files)}件を" + ("戻した" if ok else "戻しきれなかった"))
                why = blocker(path, fetched)
        if why:
            note(path, f"終了済みの作業場を残す（{why}）")
            print(f"残す\t{path}\t{why}")
            return
        stamp = mark_time(gd)
        if not stamp:  # 検査の間に人が発言した
            note(path, "検査中に終了の印が外れたので残す")
            return
        force = ["--force"] if module_dirs(gd) else []  # 中身は直前の blocker で確かめてある
        _, out = run([orca, "worktree", "rm", "--worktree", f"path:{path}", "--delete-branch", *force, "--json"],
                     timeout=120, err=True)
        if '"removed": true' in out.replace('":true', '": true'):
            note(path, "終了済みの作業場を閉じて消した")
            print(f"閉じた\t{path}")
            return
        try:
            (gd / FAILED).write_text(stamp, encoding="ascii")
        except OSError:  # git-dir ごと消えていれば、次の回の確かめで止まる
            pass
        reason = error_text(out)
        note(path, f"終了済みの作業場を消せなかった（{reason}）")
        print(f"消せなかった\t{path}\t{reason}")


def module_dirs(gd):
    """この作業場の git-dir の中にある、サブモジュールの git-dir（入れ子も）。"""
    return {norm(p.parent) for p in (gd / "modules").rglob("HEAD") if (p.parent / "objects").is_dir()}


def submodule_blocker(path, fetched, seen):
    """展開済みのサブモジュールに、作業場と一緒に消してはいけないものがあれば理由を返す。seen に git-dir を足す。"""
    rc, out = git(path, "ls-files", "--stage", "-z")
    if rc != 0:
        return "サブモジュールの一覧が読めない"
    for rec in out.split(chr(0)):
        if not rec.startswith("160000 "):
            continue
        name = rec.split(chr(9), 1)[1]
        sub = Path(path) / name
        if not (sub / ".git").exists():  # 展開していない
            continue
        gd = git_dir(sub)
        if gd is None:
            return f"サブモジュール {name} の git の状態が読めない"
        seen.add(norm(gd))
        rc, st = git(sub, "status", "--porcelain", "--ignore-submodules=none")
        if rc != 0:
            return f"サブモジュール {name} の git の状態が読めない"
        if st.strip():
            return f"サブモジュール {name} に未コミットの変更がある"
        if gd not in fetched:
            if git(sub, "fetch", "--quiet", "origin", timeout=60)[0]:
                return f"サブモジュール {name} の origin の最新状態を確認できない"
            fetched.add(gd)
        # --all は stash とタグも含む。HEAD はブランチに載っていないコミットのため
        rc, ahead = git(sub, "log", "--oneline", "-1", "HEAD", "--all", "--not", "--remotes")
        if rc != 0:
            return f"サブモジュール {name} とリモートの差が読めない"
        if ahead.strip():
            return f"サブモジュール {name} にリモートに無いコミットか stash がある"
        why = ignored_originals(sub)
        if why:
            return f"サブモジュール {name} に{why}"
        why = submodule_blocker(sub, fetched, seen)
        if why:
            return why
    return None


def ignored_originals(path, *opts):
    rc, ign = run(["bash", "-c", 'source "$1"; pj_ignored_originals "${@:2}"', "_",
                   str(HERE / "pj-platform.sh"), str(path), *opts])
    if rc != 0:
        return "確かめられない git 管理外のファイルがある"
    if ign.strip():
        return "git 管理外の原本がある（" + " ".join(ign.split()[:3]) + "）"
    return None


def blocker(path, fetched, allow_deleted=False, offline_ok=False):
    """消してはいけない理由を1つ返す。無ければ None。allow_deleted なら、ファイルの削除だけの変更は許す。
    offline_ok なら、fetch に失敗しても手元の origin と比べる。人に見せるためだけに使い、消す判断には使わない。"""
    rc, st = git(path, "status", "--porcelain")
    if rc != 0:
        return "git の状態が読めない"
    if any(not (allow_deleted and x.startswith(" D ")) for x in st.splitlines()):
        return "未コミットの変更がある"
    rc, cd = git(path, "rev-parse", "--path-format=absolute", "--git-common-dir")
    rc2, ref = git(path, "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD")
    default = (ref.strip() or "origin/main").removeprefix("origin/")
    key = (cd.strip(), default)
    if key not in fetched:
        rc, _ = git(path, "fetch", "--quiet", "origin", default, timeout=60)
        if rc and not offline_ok:
            return "origin の最新状態を確認できない"
        if not rc:
            fetched.add(key)
    rc, ahead = git(path, "log", "--oneline", f"origin/{default}..HEAD")
    if rc != 0:
        return "origin との差が読めない"
    if ahead.strip():
        return f"origin/{default} に無いコミットがある"
    why = ignored_originals(path, *(["--allow-deleted"] if allow_deleted else []))
    if why:
        return why
    gd, seen = git_dir(path), set()
    if gd is None:
        return "git の状態が読めない"
    why = submodule_blocker(path, fetched, seen)
    if why:
        return why
    if module_dirs(gd) - seen:  # 展開を外したサブモジュールの記録。中のコミットを確かめていない
        return "展開していないサブモジュールの記録が残っている"
    return None


def worktrees(orca, path):
    rc, out = run([orca, "worktree", "ps", "--json"], timeout=30)
    try:
        return json.loads(out)["result"]["worktrees"]
    except Exception as e:
        note(path, f"Orcaの作業場一覧を読めない（終了コード{rc}、{type(e).__name__}）")
        return []


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exclude", action="append", default=[])
    ap.add_argument("--only", help="この作業場だけを見る。最後の動きからの時間は見ない（Stop フックから）")
    ap.add_argument("--wait", type=float, default=0, help="見る前に待つ秒数")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--watch-request", nargs=2, metavar=("PATH", "STAMP"), help=argparse.SUPPRESS)
    a = ap.parse_args()
    if a.wait > 0:
        time.sleep(a.wait)
    only = norm(a.only) if a.only else None
    orca = find_orca()
    if not orca:
        note(a.only, "Orca が見つからないので何もしない")
        return
    if a.watch_request:
        if not a.dry_run:
            watch_request(orca, *a.watch_request)
        return
    ws = worktrees(orca, a.only)
    excl = {norm(p) for p in a.exclude}
    root = norm(WS_ROOT) + os.sep
    now = time.time() * 1000
    fetched = set()
    seen = False
    for w in ws:
        path = w.get("path") or ""  # Orca に渡すときはこのまま使う
        key = norm(path) if path else ""
        if only and key != only:
            continue
        seen = True
        if (w.get("hostId") != "local" or w.get("isMainWorktree") or w.get("workspaceKind") != "git"
                or not key.startswith(root) or key in excl or not os.path.isdir(path)):
            if only:
                note(path, "Orca の作業場として閉じる対象にならないので残す")
            continue
        gd = git_dir(path)
        if not gd or not (gd / MARK).exists():
            stamp = request(gd)
            if stamp and report_request(orca, w, gd, stamp, a.dry_run):
                continue
            if not only and gd and ai_made(w, ws) and ai_finished(w, gd, fetched):
                if a.dry_run:
                    print(f"閉じる（dry-run）\t{path}\tAI が作った作業場")
                    continue
                note(path, "AI が作った作業場で、残すものが無いので消す")
                (gd / MARK).touch()
                remove(orca, path, gd, fetched, ())
            elif only:  # 待つ間に人が発言して印が外れた
                note(path, "終了の印が外れたので残す")
            elif gd:
                check_stale(orca, w, gd, fetched, a.dry_run)
            continue
        idle_min = (now - (w.get("lastActivityAt") or now)) / 60000
        why, files = None, []
        if not only and idle_min < GRACE_MIN:
            why = f"最後の動きから {idle_min:.0f} 分"
        elif any(x.get("state") in BUSY for x in w.get("agents") or []):
            why = "エージェントが作業中か返事待ち"
        else:
            why, files = inspect(path, gd, fetched)
        if why:
            if only:
                note(path, f"終了済みの作業場を残す（{why}）")
            print(f"残す\t{path}\t{why}")
            continue
        # fetchや原本の検査中に会話が再開された場合も閉じない。
        if not marked(path):
            note(path, "検査中に終了の印が外れたので残す")
            continue
        if a.dry_run:
            print(f"閉じる（dry-run）\t{path}" + (f"\t消えたファイル{len(files)}件を戻してから" if files else ""))
            continue
        run([orca, "terminal", "close", "--worktree", f"path:{path}", "--all", "--json"], timeout=60)
        remove(orca, path, gd, fetched, RETRY_SEC if only else ())
    if only and not seen:
        note(a.only, "Orca の作業場の一覧に無いので何もしない")


if __name__ == "__main__":
    main()
