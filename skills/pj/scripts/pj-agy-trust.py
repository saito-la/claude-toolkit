#!/usr/bin/env python3
"""agy（Antigravity CLI）の起動時の「Do you trust the contents of this project?」を、自分の作業場では出さない。

  pj-agy-trust.py <dir>...   そのフォルダを信頼に足す（pj-orca.sh が agy を開く直前に呼ぶ）
  pj-agy-trust.py --all      いまある作業場の全部を足す（install.py が呼ぶ）
  --dry-run               書かずに、足すフォルダだけを出す

信頼するのは ~/Projects と ~/orca/workspaces の下だけ。それ以外のフォルダは足さず、agy が今までどおり尋ねる。

agy の trustedWorkspaces は完全一致でしか効かない。親フォルダ・末尾の /・*・**・~ はどれも効かず、
確認が出る（1.6.4 で実測、2026/12/26）。そのため作業場を1件ずつ書く。

Orca が自分の機能で agy を開くときは Orca が同じ所へ書く（設定 agentWorkspaceTrustEnabled）。pj は端末の
コマンドとして agy を開くので、Orca の対象にならない。

settings.json は agy と Orca も書く。trustedWorkspaces に足す以外は変えず、読んでから書くまでの間に
変わっていれば読み直す。
"""
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path


def roots(home):
    return [home / "Projects", home / "orca" / "workspaces"]


def in_scope(path, home):
    """信頼してよい範囲か。リンクの先が範囲の外なら信頼しない。範囲の根そのものも含めない。"""
    path = Path(os.path.abspath(path))
    real = path.resolve()
    return (path.is_dir()
            and any(r in path.parents for r in roots(home))
            and any(r.resolve() in real.parents for r in roots(home)))


def existing(home):
    """<根>/<所有者かプロジェクト>/<プロジェクトか作業場> の2階層目。"""
    return [d for r in roots(home) for d in sorted(r.glob("*/*"))
            if not d.name.startswith(".") and in_scope(d, home)]


def add(paths, home, dry=False):
    """範囲内の paths を trustedWorkspaces に足し、足したものを返す。読めない settings.json には書かず ValueError。"""
    want = [os.path.abspath(p) for p in paths if in_scope(p, home)]
    target = Path(os.path.realpath(home / ".gemini" / "antigravity-cli" / "settings.json"))
    for _ in range(10):
        raw = target.read_bytes() if target.exists() else None
        settings = json.loads(raw.decode("utf-8-sig")) if raw and raw.strip() else {}
        current = settings.get("trustedWorkspaces") if isinstance(settings, dict) else 0
        if current is None:
            current = []
        if not isinstance(current, list):
            raise ValueError("agy の settings.json が想定の形ではない")
        have = {os.path.normcase(p) for p in current if isinstance(p, str)}
        new = [p for p in dict.fromkeys(want) if os.path.normcase(p) not in have]
        if dry or not new:
            return new
        settings["trustedWorkspaces"] = current + new
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".settings.", dir=target.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps(settings, indent=2, ensure_ascii=False) + "\n")
            if raw is not None:
                shutil.copymode(target, tmp)
            if (target.read_bytes() if target.exists() else None) == raw:
                os.replace(tmp, target)
                return new
        except PermissionError:  # Windows でほかのプロセスが開いている間
            pass
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)
        time.sleep(0.1)
    raise OSError("agy の settings.json がほかのプロセスに書き換えられ続けている")


def main(argv):
    home = Path.home()
    args = [a for a in argv if not a.startswith("--")]
    try:
        for p in add(existing(home) if "--all" in argv else args, home, "--dry-run" in argv):
            print(p)
    except (OSError, ValueError) as e:
        print(f"pj-agy-trust.py: 信頼を足せなかった（agy が確認を出す）: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
