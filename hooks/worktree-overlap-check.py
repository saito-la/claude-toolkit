#!/usr/bin/env python3
# hook-events: UserPromptSubmit  （settings.json に要る登録。drift-check が照合する。書式は hooks/README.md「登録」）
# hook-agents: claude codex  （動かすエージェント。agent-hook.py が読む。書式は hooks/README.md「複数のエージェントでのフック」）
"""同じリポジトリの作業場（worktree）どうしの行き違いを、人の発言のたびに調べて知らせる。知らせるだけで、何も変えない。

知らせるもの（それぞれ1行。前に知らせたときから変わったときだけ）
  1. 既定ブランチが進み、この作業場が遅れている（この作業場で変更中のファイルも進んだ側で変わっていれば、その名前も）
  2. 別の作業場が、この作業場と同じファイルを変更中（未コミットか、既定ブランチに未統合のコミット）
  3. 調べられなかったこと（時間切れ、読めない作業場、origin の取得の失敗）。「重なりは無い」と読まれないため

手で見るとき（前に知らせたかに関係なく、今の全部を出す。調べられないことがあれば終了コード 1）
  python3 worktree-overlap-check.py --list [作業場のフォルダ]

- 変更中のファイル＝git status に出るもの（未追跡を含む）と、既定ブランチから分かれた後のコミットで変えたもののうち、
  中身が既定ブランチとまだ違うもの。中身が同じなら統合済みとみなす
- origin の取得は切り離した別のプロセスで行い、発言を待たせない。前の取得から FETCH_INTERVAL 秒たっていれば始め、
  結果は次の発言で使う。同じ端末の作業場が push したときは、手元の origin/<既定> がその場で進むので、取得を待たずに分かる
- ほかの作業場では読み取りの git だけを --no-optional-locks で動かす（index も書き直さない）
- 知らせた内容は会話ごとに ~/.cache/worktree-overlap/ に持つ。消えた重なりがまた起きれば、もう一度知らせる
- どこで失敗しても発言は止めない（常に終了コード 0）。思わぬ失敗も1行で知らせる

限界：見えるのはこの端末の作業場だけ。別の端末の未コミットの変更と、違うファイルに書いた同じ論点の食い違いは分からない。
"""
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

CACHE = Path.home() / ".cache" / "worktree-overlap"
FETCH_INTERVAL = 300   # 取得の間隔（秒）
FETCH_TIMEOUT = 120    # 取得1回の上限（秒）。発言は待たせない
GIT_TIMEOUT = 8        # 調べる git 1回の上限（秒）
STATE_DAYS = 14        # 会話ごとの控えを残す日数
SHOW = 4               # 1行に出すファイル名の数
# 裏の処理の完了などの知らせ。人の発言ではない（pj-ended-reset.py と同じ）
NOTICE = ("<task-notification", "[SYSTEM NOTIFICATION", "<agent-message")


class GitError(Exception):
    pass


def git_env():
    env = dict(os.environ, LC_ALL="C", GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never", SSH_ASKPASS_REQUIRE="never")
    for name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GIT_PREFIX"):
        env.pop(name, None)
    return env


def brief(err):
    """git のエラーの最後の行。URL に埋まった認証情報は落とす。"""
    lines = [x for x in (err or "").strip().splitlines() if x.strip()]
    return re.sub(r"://[^@/\s]+@", "://", lines[-1].strip())[:140] if lines else "理由の表示なし"


def git(repo, *args, ok=(0,), timeout=GIT_TIMEOUT):
    """git を動かし (終了コード, 標準出力) を返す。ok に無い終了コードと時間切れは GitError。"""
    try:
        r = subprocess.run(["git", "--no-optional-locks", "-C", str(repo), *args], capture_output=True,
                           env=git_env(), stdin=subprocess.DEVNULL, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise GitError("時間切れ")
    except OSError as e:
        raise GitError(f"git を動かせない（{e.strerror or e}）")
    if r.returncode not in ok:
        raise GitError(brief(r.stderr.decode("utf-8", "replace")))
    return r.returncode, r.stdout.decode("utf-8", "surrogateescape")


def zsplit(s):
    return [x for x in s.split("\0") if x]


def short(path):
    home = str(Path.home())
    p = str(path)
    return "~" + p[len(home):] if p.startswith(home + os.sep) else p


def names(files):
    fs = sorted(files)
    return "、".join(fs[:SHOW]) + (f" ほか{len(fs) - SHOW}件" if len(fs) > SHOW else "")


# ---- 調べる -----------------------------------------------------------------------

def locate(cwd):
    """(作業場の根, 共通の git のフォルダ)。git の作業場の外なら None。"""
    try:
        _, out = git(cwd, "rev-parse", "--path-format=absolute", "--show-toplevel", "--git-common-dir")
    except GitError as e:
        if "not a git repository" in str(e) or "must be run in a work tree" in str(e):
            return None
        raise
    top, common = out.rstrip("\n").split("\n")[:2]
    return top, common


def has_commit(top, ref):
    return git(top, "rev-parse", "--verify", "--quiet", ref + "^{commit}", ok=(0, 1))[0] == 0


def base_ref(top, origin):
    """既定ブランチの参照。origin があれば origin の側、無ければ手元の main・master。無ければ None。"""
    if origin:
        rc, out = git(top, "symbolic-ref", "--quiet", "refs/remotes/origin/HEAD", ok=(0, 1))
        cands = ([out.strip()] if rc == 0 else []) + ["refs/remotes/origin/main", "refs/remotes/origin/master"]
    else:
        cands = ["refs/heads/main", "refs/heads/master"]
    return next((ref for ref in cands if has_commit(top, ref)), None)


def worktrees(top):
    """作業場の根の一覧。フォルダごと消えたもの（prunable）と bare は除く。"""
    out = []
    for f in git(top, "worktree", "list", "--porcelain", "-z")[1].split("\0"):
        if f.startswith("worktree "):
            out.append({"path": f[9:]})
        elif out and f:
            out[-1][f.split(" ", 1)[0]] = True
    return [w["path"] for w in out if not w.get("bare") and not w.get("prunable")]


def diff_names(wt, a, b):
    return set(zsplit(git(wt, "diff", "--name-only", "-z", "--no-renames", a, b)[1]))


def merge_base(wt, base):
    rc, out = git(wt, "merge-base", base, "HEAD", ok=(0, 1))
    return out.strip() if rc == 0 else None


def changed(wt, base):
    """作業場で変更中のファイル（未コミットと、既定ブランチに未統合のもの）。"""
    status = git(wt, "status", "--porcelain", "-z", "--no-renames", "--untracked-files=all")[1]
    files = {e[3:] for e in zsplit(status)}
    if base and has_commit(wt, "HEAD"):
        mb = merge_base(wt, base)
        differ = diff_names(wt, base, "HEAD")
        files |= differ & diff_names(wt, mb, "HEAD") if mb else differ
    return files


def survey(top):
    """今の状態。fail は、調べられなかったことの {鍵: 文}。"""
    res = {"base": None, "base_sha": None, "behind": 0, "hit": set(), "overlap": {}, "fail": {}}
    res["origin"] = git(top, "config", "--get", "remote.origin.url", ok=(0, 1))[0] == 0
    base = base_ref(top, res["origin"])
    if base:
        res["base"] = re.sub(r"^refs/(remotes|heads)/", "", base)
        res["base_sha"] = git(top, "rev-parse", base)[1].strip()
    else:
        res["fail"]["base"] = "既定ブランチ（main）が見つからず、遅れと未統合のコミットは調べていない"
    mine = changed(top, base)
    if base and has_commit(top, "HEAD"):
        res["behind"] = int(git(top, "rev-list", "--count", f"HEAD..{base}")[1])
        mb = merge_base(top, base) if res["behind"] else None
        if mb:
            res["hit"] = mine & diff_names(top, mb, base)
    me = os.path.realpath(top)

    def one(w):
        try:
            return w, changed(w, base), None
        except GitError as e:
            return w, set(), str(e)

    with ThreadPoolExecutor(max_workers=8) as ex:
        for w, files, err in ex.map(one, [w for w in worktrees(top) if os.path.realpath(w) != me]):
            if err:
                res["fail"]["wt:" + w] = f"作業場 {short(w)} を調べられない（{err}）"
            elif files & mine:
                res["overlap"][w] = files & mine
    return res


# ---- 控え -------------------------------------------------------------------------

def key(*parts):
    return hashlib.sha256("\0".join(parts).encode("utf-8", "surrogateescape")).hexdigest()[:24]


def load(path):
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def save(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(obj), encoding="utf-8")
    os.replace(tmp, path)


def prune():
    for f in CACHE.glob("session-*.json"):
        try:
            if time.time() - f.stat().st_mtime > STATE_DAYS * 86400:
                f.unlink()
        except OSError:
            pass


# ---- origin の取得（切り離して動かす） ------------------------------------------------

def fetch_file(common):
    return CACHE / f"fetch-{key(os.path.realpath(common))}.json"


def do_fetch(common):
    """切り離した側。origin を取得し、結果を控えに残す。ほかの取得とぶつかることがあるので1回だけやり直す。"""
    err = None
    for n in range(2):
        try:
            git(common, "fetch", "--quiet", "--no-write-fetch-head", "--no-auto-maintenance", "origin",
                timeout=FETCH_TIMEOUT)
            err = None
            break
        except GitError as e:
            err = str(e)
            if n == 0:
                time.sleep(3)
    f = fetch_file(common)
    st = load(f)
    st.update(done=time.time(), error=err)
    if err is None:
        st["ok"] = st["done"]
    save(f, st)


def fetch_state(common, start=True):
    """前の取得の失敗の文（無ければ None）。間隔がたっていれば次の取得を始める。"""
    f = fetch_file(common)
    st = load(f)
    now = time.time()
    begun, err = st.get("begun", 0), st.get("error")
    if begun > st.get("done", 0) and now - begun > 2 * FETCH_TIMEOUT + 30:
        err = "始めた取得が終わっていない"
    if start and now - begun >= FETCH_INTERVAL:
        save(f, dict(st, begun=now))
        opts = {"start_new_session": True}
        if os.name == "nt":
            opts = {"creationflags": 0x00000008 | 0x00000200}  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
        subprocess.Popen([sys.executable, os.path.realpath(__file__), "--fetch", common], cwd=str(Path.home()),
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **opts)
    if not err:
        return None
    last = time.strftime("%Y/%m/%d %H:%M", time.localtime(st["ok"])) if st.get("ok") else "記録なし"
    return f"origin を取得できない（{err}。最後の成功 {last}）。遅れは手元にある分だけで見ている"


# ---- 知らせる ---------------------------------------------------------------------

def line_behind(r):
    s = f"{r['base']} が進み、この作業場は {r['behind']} コミット遅れている"
    return s + (f"。ここで変更中のファイルも {r['base']} で変わった：{names(r['hit'])}" if r["hit"] else "")


def line_overlap(r):
    return "別の作業場が同じファイルを変更中（未コミットか未統合）：" + "／".join(
        f"{short(w)} → {names(fs)}" for w, fs in sorted(r["overlap"].items()))


def line_fail(r):
    return "調べられなかったものがある。重なりや遅れが無いとは言えない：" + "／".join(
        v for _, v in sorted(r["fail"].items()))


def report(r, old):
    """前に知らせた控え old と比べ、(出す行, 新しい控え) を返す。"""
    told = {w: set(fs) for w, fs in old.get("overlap", {}).items()}
    new = {"behind": r["base_sha"] if r["behind"] else None,
           "overlap": {w: sorted(fs) for w, fs in r["overlap"].items()},
           "fail": sorted(r["fail"])}
    for w in told:   # 今回調べられなかった作業場は、前の控えを残す
        if "wt:" + w in r["fail"]:
            new["overlap"][w] = sorted(told[w])
    lines = []
    if new["behind"] and new["behind"] != old.get("behind"):
        lines.append(line_behind(r))
    if any(fs - told.get(w, set()) for w, fs in r["overlap"].items()):
        lines.append(line_overlap(r) + "。相手の作業場は変えない。全件は python3 ~/.claude/hooks/worktree-overlap-check.py --list")
    if set(new["fail"]) - set(old.get("fail", [])):
        lines.append(line_fail(r))
    return lines, new


def out(s):
    sys.stdout.buffer.write((s + "\n").encode("utf-8", "replace"))
    sys.stdout.flush()


def hook(data):
    # セッションを始めたフォルダ。stdin の cwd は、途中で別のフォルダへ移るとそちらを指す
    loc = locate(os.environ.get("CLAUDE_PROJECT_DIR") or data.get("cwd") or os.getcwd())
    if not loc:
        return
    top, common = loc
    r = survey(top)
    failed = fetch_state(common) if r["origin"] else None
    if failed:
        r["fail"]["fetch"] = failed
    f = CACHE / f"session-{key(str(data.get('session_id') or ''), os.path.realpath(top))}.json"
    first = not f.exists()
    lines, new = report(r, load(f))
    for s in lines:
        out("[作業場] " + s)
    save(f, new)
    if first:
        prune()


def show(cwd):
    global SHOW
    SHOW = sys.maxsize
    loc = locate(cwd)
    if not loc:
        out("git の作業場ではない")
        return 1
    r = survey(loc[0])
    failed = fetch_state(loc[1], start=False) if r["origin"] else None
    if failed:
        r["fail"]["fetch"] = failed
    if r["base"]:
        out(line_behind(r) if r["behind"] else f"遅れ：無い（手元の {r['base']} と比べた）")
    out(line_overlap(r) if r["overlap"] else "同じファイルの変更：調べた作業場には無い")
    if r["fail"]:
        out(line_fail(r))
    return 1 if r["fail"] else 0


def main(argv):
    if argv[:1] == ["--fetch"]:
        do_fetch(argv[1])
        return 0
    if argv[:1] == ["--list"]:
        try:
            return show(argv[1] if len(argv) > 1 else os.getcwd())
        except GitError as e:
            out(f"調べられなかった（{e}）")
            return 1
    try:
        data = json.loads(sys.stdin.buffer.read() or b"{}")
    except ValueError:
        data = {}
    if (data.get("prompt") or "").lstrip().startswith(NOTICE):
        return 0
    told = CACHE / f"session-{key(str(data.get('session_id') or ''), 'error')}.json"
    try:
        hook(data)
        told.unlink(missing_ok=True)
    except Exception as e:
        why = (str(e) if isinstance(e, GitError) else f"{type(e).__name__}: {e}")[:200]
        if load(told).get("why") != why:
            out(f"[作業場] ほかの作業場との重なりと遅れを調べきれなかった（{why}）。無いとは言えない")
            try:
                save(told, {"why": why})
            except OSError:
                pass   # 控えに残せなければ、次の発言でもう一度知らせる
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
