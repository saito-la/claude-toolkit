"""worktreeを片付ける前に、Gitの管理外に残る原本の候補を挙げる。"""
import os
from pathlib import Path
import stat
import subprocess
import sys

GENERATED = {"__pycache__", "node_modules", ".venv", "venv", "dist", "build", "out",
             ".pytest_cache", ".mypy_cache", ".ruff_cache", ".next", ".cache"}


def inspect_entry(path, root, main, *, grouped=False):
    info = path.lstat()
    mode = info.st_mode
    rel = path.relative_to(root)
    if stat.S_ISLNK(mode):
        # リンクをたどって列挙しない。本体の同じ位置に実体がある場合だけ除く。
        try:
            target = path.resolve(strict=True)
            if target == main / rel and root not in target.parents and target != root:
                return
        except (OSError, RuntimeError):
            pass
    elif getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        # Windowsのジャンクション等には入らない。
        pass
    elif stat.S_ISDIR(mode):
        if not grouped and path.name in GENERATED:
            return
        # Gitが1行にまとめたディレクトリ。中の実ファイルを名前だけで除外しない。
        for child in path.iterdir():
            yield from inspect_entry(child, root, main, grouped=True)
        return
    elif stat.S_ISREG(mode):
        if path.name == ".DS_Store" or (not grouped and path.name.endswith((".pyc", ".log"))):
            return
    yield rel


def originals(root, allow_deleted=False):
    def git(*args):
        result = subprocess.run(["git", "-C", str(root), *args], capture_output=True, check=True)
        if result.stderr:
            raise RuntimeError("Gitが警告を返したため検査を中止")
        return result.stdout

    common = git("rev-parse", "--path-format=absolute", "--git-common-dir")
    main = Path(os.fsdecode(common.rstrip())).resolve(strict=True).parent
    # 呼び出し元で未コミットの変更は検査済み。検査中の変更も安全側に倒す。
    for record in git("status", "--porcelain=v1", "--ignored", "-z").split(bytes(1)):
        if not record:
            continue
        if allow_deleted and record.startswith(b" D "):  # 削除に失敗した作業場の検査（wt-sweep.py）
            continue
        if not record.startswith(b"!! "):
            raise RuntimeError("未コミットの変更があるため検査を中止")
        yield from inspect_entry(root / os.fsdecode(record[3:]), root, main)


if __name__ == "__main__":
    try:
        for entry in originals(Path(sys.argv[1]).resolve(strict=True), "--allow-deleted" in sys.argv[2:]):
            print(repr(str(entry)))
    except (OSError, RuntimeError, subprocess.CalledProcessError) as exc:
        sys.exit(f"git管理外の原本を確認できませんでした（{exc}）")
