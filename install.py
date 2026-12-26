#!/usr/bin/env python3
"""claude-toolkit を ~/.claude/ へ配置する。

**配置ロジックはここが唯一の実装。** 配布リポジトリ（saito-la/claude・crpc-tools）も
本人環境（ai-environment/link-dotfiles.sh）も、自前で置き方を書かず本スクリプトを呼ぶ。

かつては配布先ごとに置き方を書き直していた（bash・PowerShell・Python で4実装）。
同じことをする4つのコードは必ずズレる——実際、statusLine を「既にあれば触らない」
ように直したのは2つだけで、残り1つは無条件に上書きし続け、本人環境の設定を2度壊した
（2026-08-01）。配布先の数（3）と実装の数が一致する必然性は無い。

## 2回目以降の実行（更新）

**冪等かつ、消えたものが消える。** 何を置いたかを `~/.claude/.wired-by` に記録し、
次回そこに無いものを撤去する。旧4実装は置き直すだけだったので、上流で廃止した Skill・
規約が端末に残り続け、消したはずのものが読まれていた。

  追加  上流に増えた → 置かれる
  変更  symlink なら git pull で即反映（copy は本スクリプトの再実行が要る）
  削除  上流から消えた → **前回の記録と突き合わせて撤去する**
  移行  symlink ⇄ copy の切り替え、別の配布元からの乗り換えも扱う

配置するもの:
  skills/*/                      → ~/.claude/skills/<name>
  tools/statusline/statusline.py → ~/.claude/statusline.py
  tools/statusline/agy_statusline.py・codex_statusline.py
                                 → ~/.claude/（agy・Codex の status line を statusline.py と同じ見た目で出す）
  conventions/*.md               → ~/.claude/conventions/
  guides/*.md                    → ~/.claude/
  instructions/*.md              → ~/.claude/instructions/
  scripts/*.py                   → ~/.claude/scripts/（規約が名指しで呼ぶもの）
  hooks/*.sh・hooks/*.py          → ~/.claude/hooks/（完了通知・見出しの検査。hooks/README.md）
  tools/box/box.py               → ~/.local/bin/box（Windows は box.cmd と Git Bash 用の box）。Box API の呼び出し口（tools/box/README.md）
  tools/claude-chrome/claude-chrome.sh
                                 → ~/.local/bin/claude-chrome（macOS のみ）。AI が操作する Chrome の起動口（tools/claude-chrome/README.md）
  tools/orca/bot-SOUL.md・bot-settings.json
                                 → ~/.orca/bots/<名前>/SOUL.md・.claude/settings.json（秘書の bot だけ。place_orca_bots）
  settings.json の statusLine     → 未設定なら追記／本スクリプトが書いた値なら更新
  agy の settings.json の statusLine
                                 → agy が入っている端末だけ。未設定なら追記／本スクリプトが書いた値なら更新
  agy の settings.json の trustedWorkspaces
                                 → agy が入っている端末だけ。いまある作業場を足す（skills/pj/scripts/pj-agy-trust.py）
  Codex の config.toml の status line
                                 → Codex が入っている端末だけ。[features]・[tui] のキーと [mcp_servers.statusline]
  settings.json の Stop・UserPromptSubmit
                                 → Webhook を設定した端末だけ、完了通知が未登録なら追記
  settings.json の SessionStart    → 人物情報のプロトコル（guides/PERSON-PROTOCOL.md）を起動・再開・/clear・要約のたびに読ませる。未登録なら追記
  settings.json の pluginConfigs  → CLAUDE.md と AGENTS.md を両方読む設定が未設定なら追記
  settings.json の cleanupPeriodDays
                                 → セッション記録を消さない日数（36500）を、未設定なら追記
  llm-wiki-template（clone がある端末のみ）
                                 → pull、~/.claude/llm-wiki-template と ~/.claude/LLM-WIKI.md を張り直し、
                                   vault を現行の schema に合わせる（sync_llm_wiki）

`instructions/` は置くだけでは読まれない。~/.claude/CLAUDE.md に `@instructions/<名前>`
を足して初めて効く（CLAUDE.md が無ければ作る。あれば書き換えず、足りない行を表示する）。

使い方:
  python3 install.py [オプション]
    --root <dir>    配布元。既定は本スクリプトのあるディレクトリ
    --mode symlink|copy
                    既定は POSIX=symlink / Windows=copy（Windows の symlink は権限が要る）
    --label <name>  呼び出し元の名前。~/.claude/.wired-by に診断用として残す
    --no-settings   settings.json に触らない（呼び出し側が settings.json を管理する場合）
    --force         別の配布元が配線済みでも上書きする
    --dry-run       何が追加・更新・撤去されるかだけ表示する
    --quiet
"""

import argparse
import json
import os
import platform
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

# --- 出力エンコーディング -------------------------------------------------
#
# 本スクリプトの出力は絵文字と日本語を含む。Windows の Python は、出力先が
# コンソールなら UTF-16 で直接書くが、**パイプ・リダイレクトのときは locale の
# エンコーディング（日本語環境では cp932）を使う。** cp932 に絵文字は無いので
# `UnicodeEncodeError` で異常終了する——settings.json への書き込みは済んでいるのに
# `.wired-by` の記録前に落ちるため、次回の撤去判定まで壊れる。
#
# 対話実行では起きず、インストーラを別スクリプトや Claude Code から呼んだときだけ
# 表面化する（2026-08-02・08-15・08-16 に NMC-RINKEN15 で再現）。呼び出し側に
# PYTHONIOENCODING=utf-8 を要求すると、直接実行する経路で必ず忘れる。ここで寄せる。
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError, OSError):
        pass  # 3.6 以前や差し替えられたストリームでは諦める（配置自体は続ける）

CLAUDE = Path.home() / ".claude"
MARKER = CLAUDE / ".wired-by"

# <正本ディレクトリ名> → <~/.claude 内の配置先。空文字は ~/.claude 直下>
MD_DIRS = [("conventions", "conventions"), ("guides", ""), ("instructions", "instructions")]


class Plan:
    """今回置くもの（相対パス）と、実際に行った操作を集める。"""

    def __init__(self):
        self.placed = []      # ~/.claude からの相対パス
        self.added = []
        self.removed = []
        self.failed = []

    def record(self, rel, existed):
        self.placed.append(rel)
        if not existed:
            self.added.append(rel)


def log(msg, quiet=False):
    if not quiet:
        print(msg)


# --- 配線元マーカー -------------------------------------------------------
#
# 1台のマシンに配布元が複数あると（本人機には正本 clone と、配布リポジトリが抱える
# vendor submodule が同居する）、後から走ったインストーラが勝ち、参照先が黙って
# スナップショット側へ倒れる。「配線し直すのを人間が覚えている」という不変条件は
# 実際に2度破れたので、機械が持ち主を宣言して守る形にした。
#
# 同じファイルに「前回何を置いたか」も持たせる。撤去の判断に要る。

def read_marker() -> dict:
    if not MARKER.is_file():
        return {}
    try:
        return json.loads(MARKER.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}


def write_marker(root, label, mode, placed):
    MARKER.write_text(
        json.dumps(
            {
                "_comment": "claude-toolkit の配線元と配置物。install.py が管理する（手で編集しない）",
                "root": str(root),
                "label": label,
                "mode": mode,
                "updated": datetime.now().astimezone().isoformat(timespec="seconds"),
                "placed": sorted(placed),
            },
            indent=2,
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )


def check_owner(root, label, force, quiet) -> bool:
    prev = read_marker()
    prev_root = prev.get("root")
    if not prev_root or prev_root == str(root):
        return True
    if force:
        log(f"⚠️  配線元を {prev_root} から {root} へ切り替えます（--force）", quiet)
        return True
    print(
        f"""
このマシンの ~/.claude/ は既に別の配布元から配線されています。上書きを中止しました。

  現在の配線元: {prev_root}
    （{prev.get('label', '不明')} が {prev.get('updated', '不明')} に配置）
  今回の配布元: {root}
    （{label}）

中身は同じ claude-toolkit でも、参照先が変わると更新の届き方が変わります。
正本の clone を指していたものが配布用スナップショット（submodule）に切り替わると、
正本を編集しても submodule を bump するまで反映されなくなります。

意図した切り替えなら --force を付けてください。
インストーラの動作確認が目的なら、ホームを分けたサンドボックスで実行してください:

  HOME=$(mktemp -d) python3 {Path(__file__).name}
""".rstrip()
    )
    return False


# --- 配置 -----------------------------------------------------------------

def _clear(dest: Path):
    """置き換え前に退ける。symlink は unlink（rmtree は symlink に例外を投げる）。"""
    if dest.is_symlink() or dest.is_file():
        dest.unlink()
    elif dest.is_dir():
        shutil.rmtree(dest)


def _place(src: Path, dest: Path, mode: str) -> bool:
    """配置する。既に望みの状態なら何もしない（戻り値=既存だったか）。"""
    if mode == "symlink" and dest.is_symlink() and Path(os.readlink(dest)) == src:
        return True
    existed = dest.exists() or dest.is_symlink()
    _clear(dest)
    if mode == "symlink":
        dest.symlink_to(src, target_is_directory=src.is_dir())
    elif src.is_dir():
        shutil.copytree(src, dest, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    else:
        shutil.copy2(src, dest)
    return existed


def place_skills(root: Path, mode: str, plan: Plan, dry: bool, quiet: bool):
    src_dir = root / "skills"
    if not src_dir.is_dir():
        return
    dest_dir = CLAUDE / "skills"
    if not dry:
        dest_dir.mkdir(parents=True, exist_ok=True)
    for skill in sorted(src_dir.iterdir()):
        if not (skill / "SKILL.md").is_file():
            continue
        rel = f"skills/{skill.name}"
        if dry:
            plan.record(rel, (CLAUDE / rel).exists())
            continue
        try:
            plan.record(rel, _place(skill, dest_dir / skill.name, mode))
        except OSError as e:
            plan.failed.append(rel)
            log(f"⚠️  {skill.name} の配置に失敗しました（スキップして続行）: {e}", quiet)


def place_md_dirs(root: Path, mode: str, plan: Plan, dry: bool, quiet: bool):
    for name, sub in MD_DIRS:
        src_dir = root / name
        if not src_dir.is_dir():
            continue
        dest_dir = CLAUDE / sub if sub else CLAUDE
        if not dry:
            dest_dir.mkdir(parents=True, exist_ok=True)
        for md in sorted(src_dir.glob("*.md")):
            if md.name == "README.md":  # 説明書きなので配置しない
                continue
            rel = f"{sub}/{md.name}" if sub else md.name
            if dry:
                plan.record(rel, (CLAUDE / rel).exists())
                continue
            try:
                plan.record(rel, _place(md, dest_dir / md.name, mode))
            except OSError as e:
                plan.failed.append(rel)
                log(f"⚠️  {md.name} の配置に失敗しました（スキップして続行）: {e}", quiet)


AGENT_STATUSLINES = ("agy_statusline.py", "codex_statusline.py")


def place_statusline(root: Path, mode: str, plan: Plan, dry: bool, quiet: bool) -> bool:
    src = root / "tools" / "statusline" / "statusline.py"
    if not src.is_file():
        return False
    dest = CLAUDE / "statusline.py"
    if dry:
        plan.record("statusline.py", dest.exists())
        for name in AGENT_STATUSLINES:
            if (root / "tools" / "statusline" / name).is_file():
                plan.record(name, (CLAUDE / name).exists())
        return True
    try:
        plan.record("statusline.py", _place(src, dest, mode))
    except OSError as e:
        plan.failed.append("statusline.py")
        log(f"⚠️  statusline.py の配置に失敗しました: {e}", quiet)
        return False
    if mode == "copy" and platform.system() != "Windows":
        dest.chmod(0o755)
    # agy・Codex 用の読み替え。statusline.py と同じフォルダから statusline.py を呼ぶ
    for name in AGENT_STATUSLINES:
        a_src = root / "tools" / "statusline" / name
        if not a_src.is_file():
            continue
        try:
            plan.record(name, _place(a_src, CLAUDE / name, mode))
        except OSError as e:
            plan.failed.append(name)
            log(f"⚠️  {name} の配置に失敗しました: {e}", quiet)
    return True


def place_scripts(root: Path, mode: str, plan: Plan, dry: bool, quiet: bool):
    """規約が名指しで呼ぶスクリプトを ~/.claude/scripts/ へ置く。

    規約側（conventions/action-items-convention.md 等）が実行コマンドを書いている
    以上、その実体が届いていなければ手順が空振りする。実際 archive-action-items.py
    はどの端末にも無く、完了項目の退避が全リポジトリで手作業になっていた。
    """
    _place_executables(root, "scripts", (".py",), mode, plan, dry, quiet)


def place_hooks(root: Path, mode: str, plan: Plan, dry: bool, quiet: bool):
    """フックのスクリプトを ~/.claude/hooks/ へ置く。

    settings.json は ~/.claude/hooks/<名前> を呼ぶので、置き場所はここで固定になる。
    以前は配布元が家族向けの非公開リポジトリだけで、そちらを clone していない端末では
    settings.json の呼び出しが毎回空振りしていた（2026-09-28）。
    """
    _place_executables(root, "hooks", (".sh", ".py", ".json"), mode, plan, dry, quiet)


def place_box(root: Path, dry: bool, quiet: bool):
    """tools/box/box.py を `box` の名前で ~/.local/bin に置く。

    ~/.local/bin は Claude Code の導入先と同じで、macOS・Windows とも PATH に載っている。
    呼び出し側のスクリプトもこのパスを直接呼ぶ（launchd などは PATH に ~/.local/bin を持たないため）。
    macOS・Linux は symlink、Windows は本スクリプトを動かした Python で box.py を呼ぶ box.cmd。
    Windows には Git Bash 用の拡張子なしの box（sh）も置く。Git Bash は `box` を box.cmd に結び付けず、
    Claude Code は Windows でもコマンドの多くを Git Bash で流すため（2026-11-26、311C4W991 で Box CLI を外したら
    Git Bash から `box: command not found` になった。それまでは Box CLI の npm の sh が `box` を引き受けていた）。
    Box CLI（npm の @box/cli）も `box` の名前を使うので、PATH で先に見つかれば知らせる。
    """
    src = root / "tools" / "box" / "box.py"
    if not src.is_file():
        return
    bindir = Path.home() / ".local" / "bin"
    win = platform.system() == "Windows"
    dest = bindir / ("box.cmd" if win else "box")
    if dry:
        log(f"（dry-run）{dest} に box を置く", quiet)
        return
    try:
        bindir.mkdir(parents=True, exist_ok=True)
        if win:
            body = f'@"{sys.executable}" "{src}" %*\r\n'
            # cmd.exe はバッチを ANSI のコードページで読む。ユーザー名が日本語でもパスが化けないようにそろえる
            if not dest.exists() or dest.read_text(encoding="mbcs") != body:
                dest.write_text(body, encoding="mbcs", newline="")
            sh_dest = bindir / "box"
            sh_body = f'#!/bin/sh\nexec "{Path(sys.executable).as_posix()}" "{src.as_posix()}" "$@"\n'
            # Git Bash はスクリプトを UTF-8 で読む
            if not sh_dest.exists() or sh_dest.read_text(encoding="utf-8") != sh_body:
                sh_dest.write_text(sh_body, encoding="utf-8", newline="")
        else:
            if dest.is_symlink() or not dest.exists():
                if not (dest.is_symlink() and Path(os.readlink(dest)) == src):
                    if dest.is_symlink():
                        dest.unlink()
                    dest.symlink_to(src)
                src.chmod(src.stat().st_mode | 0o111)
            else:
                log(f"⚠️  {dest} は別のファイルなので box を置きませんでした（中身を確かめてください）", quiet)
                return
    except OSError as e:
        log(f"⚠️  box の配置に失敗しました（スキップして続行）: {e}", quiet)
        return
    found = shutil.which("box")
    if found and Path(found).resolve() not in (dest.resolve(), (bindir / "box").resolve()):
        log(f"⚠️  PATH で先に見つかる box は {found} です。Box CLI なら外してください（npm uninstall -g @box/cli）。"
            f"同じ名前なので、Claude が box を呼ぶと Box CLI が動きます", quiet)
    elif not found:
        log(f"⚠️  {bindir} が PATH にありません。box を名前で呼ぶには PATH に足してください", quiet)


def place_claude_chrome(root: Path, dry: bool, quiet: bool):
    """tools/claude-chrome/claude-chrome.sh を `claude-chrome` の名前で ~/.local/bin に symlink で置く（macOS のみ）。

    Dock・open・osascript を使う macOS 専用の道具なので、ほかの OS では何もしない。
    プロファイルの設定（~/.config/claude-chrome/profiles.conf）は使い手ごとに違うので、ここでは置かない。
    """
    if platform.system() != "Darwin":
        return
    src = root / "tools" / "claude-chrome" / "claude-chrome.sh"
    if not src.is_file():
        return
    bindir = Path.home() / ".local" / "bin"
    dest = bindir / "claude-chrome"
    if dry:
        log(f"（dry-run）{dest} に claude-chrome を置く", quiet)
        return
    try:
        bindir.mkdir(parents=True, exist_ok=True)
        if dest.is_symlink() or not dest.exists():
            if not (dest.is_symlink() and Path(os.readlink(dest)) == src):
                if dest.is_symlink():
                    dest.unlink()
                dest.symlink_to(src)
            src.chmod(src.stat().st_mode | 0o111)
        else:
            log(f"⚠️  {dest} は別のファイルなので claude-chrome を置きませんでした（中身を確かめてください）", quiet)
    except OSError as e:
        log(f"⚠️  claude-chrome の配置に失敗しました（スキップして続行）: {e}", quiet)


# 秘書の bot の SOUL.md が正本の symlink か写しであることの印。正本の冒頭の一文に含まれる
BOT_SOUL_SIGN = "claude-toolkit の `tools/orca/bot-SOUL.md`"
# bot の .claude/settings.json をここが置いたときの中身の SHA-256。持ち主が直したかを見分ける
BOT_SETTINGS_STAMP = ".toolkit-bot-settings.sha256"


def _text_of(path: Path):
    """改行の違いを除いた中身。読めなければ None。"""
    try:
        return path.read_text(encoding="utf-8").replace("\r\n", "\n")
    except (OSError, UnicodeDecodeError):
        return None


def _sha256(path: Path) -> str:
    import hashlib
    return hashlib.sha256(path.read_bytes()).hexdigest()


def place_orca_bots(root: Path, mode: str, dry: bool, quiet: bool):
    """秘書の bot（Orca Bots）の SOUL.md と .claude/settings.json を正本に合わせる（tools/orca/bots.md 5節・10節）。

    対象は ~/.orca/bots/<名前>/ のうち、SOUL.md が bot-SOUL.md への symlink か、その写し（正本の冒頭の
    BOT_SOUL_SIGN を含む）の bot だけ。持ち主が自分で書いた SOUL.md の bot には何もしない。
    Windows はコピー配置なので、これが無いと正本を直しても端末ごとに手で写し直すまで古いまま残る
    （2026-12-13、bot が worker-start で chat モードのセッションを開いた件の修正を配るときに起きた）。

    - SOUL.md：symlink で正本を指していれば何もしない。写しで中身が違えば、配置の方式で置き直す
    - settings.json：symlink なら何もしない。無ければ置く。前回ここが置いたまま（BOT_SETTINGS_STAMP の
      記録と同じ中身）なら置き直す。持ち主が直した・自分で書いたものは触らずに知らせる
    bot が SOUL.md を読み直すのは新しいチャットからなので、効くのはそこから。
    """
    src_dir = root / "tools" / "orca"
    src_soul, src_set = src_dir / "bot-SOUL.md", src_dir / "bot-settings.json"
    bots = Path.home() / ".orca" / "bots"
    if not src_soul.is_file() or not bots.is_dir():
        return
    head = "（dry-run）" if dry else ""
    for bot in sorted(p for p in bots.iterdir() if p.is_dir()):
        soul = bot / "SOUL.md"
        if soul.is_symlink():
            if os.path.basename(os.readlink(soul)) != "bot-SOUL.md":
                continue
            soul_ok = soul.exists()  # 切れたリンクは置き直す
        else:
            text = _text_of(soul)
            if text is None or BOT_SOUL_SIGN not in text:
                continue
            soul_ok = text == _text_of(src_soul)
        done = []
        try:
            if not soul_ok:
                if not dry:
                    _place(src_soul, soul, mode)
                done.append("SOUL.md を置き直した")
            if src_set.is_file():
                dest = bot / ".claude" / "settings.json"
                stamp = bot / ".claude" / BOT_SETTINGS_STAMP
                if dest.is_symlink() and dest.exists():
                    pass
                elif dest.is_file() and _text_of(dest) == _text_of(src_set):
                    if mode == "copy" and not dry and not stamp.is_file():
                        stamp.write_text(_sha256(dest) + "\n", encoding="utf-8")
                elif (not dest.exists() or dest.is_symlink()
                      or (stamp.is_file() and stamp.read_text(encoding="utf-8").strip() == _sha256(dest))):
                    if not dry:
                        dest.parent.mkdir(parents=True, exist_ok=True)
                        _place(src_set, dest, mode)
                        if mode == "copy":
                            stamp.write_text(_sha256(dest) + "\n", encoding="utf-8")
                    done.append(".claude/settings.json を置いた")
                else:
                    log(f"⚠️  bot {bot.name} の .claude/settings.json は正本と違い、ここが置いたものでもないので触りませんでした"
                        f"（正本は {src_set}）", quiet)
        except OSError as e:
            log(f"⚠️  bot {bot.name} の配置に失敗しました（スキップして続行）: {e}", quiet)
            continue
        if done:
            log(f"{head}OK bot {bot.name}: {'・'.join(done)}（新しいチャットから効く）", quiet)
        else:
            log(f"ℹ️  bot {bot.name} の SOUL.md・settings.json は最新です", quiet)


def _place_executables(root: Path, name: str, suffixes, mode: str, plan: Plan, dry: bool, quiet: bool):
    src_dir = root / name
    if not src_dir.is_dir():
        return
    dest_dir = CLAUDE / name
    if not dry:
        dest_dir.mkdir(parents=True, exist_ok=True)
    for src in sorted(p for p in src_dir.iterdir() if p.is_file() and p.suffix in suffixes):
        rel = f"{name}/{src.name}"
        if dry:
            plan.record(rel, (CLAUDE / rel).exists())
            continue
        try:
            plan.record(rel, _place(src, dest_dir / src.name, mode))
        except OSError as e:
            plan.failed.append(rel)
            log(f"⚠️  {src.name} の配置に失敗しました（スキップして続行）: {e}", quiet)
            continue
        if mode == "copy" and platform.system() != "Windows":
            (dest_dir / src.name).chmod(0o755)


def _is_ours(dest: Path, prev_mode: str, roots) -> bool:
    """撤去してよいか＝本スクリプトが置いたものが手つかずで残っているか。

    判定は**記録した配布元パスとの照合**で行う。「パスに claude-toolkit を含むか」
    のような文字列ヒューリスティクスは、配布元のディレクトリ名が違うだけで黙って
    外れ、撤去し損ねる（撤去漏れはまさに直したい失敗様式なので使わない）。
    """
    if dest.is_symlink():
        target = Path(os.readlink(dest))
        return any(target == r or r in target.parents for r in roots)
    # copy 配置なら実体しか残らないので、記録があること自体を根拠にする。
    # symlink 配置だったのに実体になっている＝ユーザーが差し替えたので触らない。
    return prev_mode == "copy"


def remove_orphans(plan: Plan, prev: dict, root: Path, dry: bool, quiet: bool):
    """前回置いたが今回は置かなかったものを撤去する。

    これが無いと、上流で廃止した Skill・規約が端末に残り続け、消したはずのものが
    読まれる。旧4実装はいずれも「置き直す」だけで撤去を持っていなかった。
    """
    prev_mode = prev.get("mode", "symlink")
    roots = {root}
    if prev.get("root"):
        roots.add(Path(prev["root"]))

    def drop(rel):
        dest = CLAUDE / rel
        if not (dest.exists() or dest.is_symlink()):
            return
        if not _is_ours(dest, prev_mode, roots):
            log(f"ℹ️  {rel} は別の実体に差し替えられているため残します", quiet)
            return
        plan.removed.append(rel)
        if not dry:
            try:
                _clear(dest)
            except OSError as e:
                plan.failed.append(rel)
                log(f"⚠️  {rel} の撤去に失敗しました: {e}", quiet)

    for rel in sorted(set(prev.get("placed", [])) - set(plan.placed)):
        drop(rel)

    # マニフェストが無い時代（旧インストーラ）からの移行では上の突き合わせが効かない。
    # skills だけは名前で走査できるので、配布元を指す迷子を落とす。
    dest_dir = CLAUDE / "skills"
    if not dest_dir.is_dir():
        return
    current = {p.split("/", 1)[1] for p in plan.placed if p.startswith("skills/")}
    for entry in sorted(dest_dir.iterdir()):
        rel = f"skills/{entry.name}"
        if entry.name in current or rel in plan.removed or not entry.is_symlink():
            continue
        # 旧実装が別の配布元（vendor 等）から張った残骸も拾う
        target = Path(os.readlink(entry))
        if not any(r in target.parents or r == target for r in roots) and "claude-toolkit" not in str(target):
            continue
        plan.removed.append(rel)
        if not dry:
            entry.unlink()


# --- settings.json --------------------------------------------------------

def _windows_short_path(path: str) -> str:
    """空白を含まない 8.3 短縮パスへ変換する。取れなければ元のパスを返す。

    ボリュームによっては 8.3 名の生成が無効化されており、その場合は長いパスが
    そのまま返る。呼び出し側で空白が残っていないか確認すること。
    """
    try:
        import ctypes
        from ctypes import wintypes

        fn = ctypes.windll.kernel32.GetShortPathNameW
        fn.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD]
        fn.restype = wintypes.DWORD
        need = fn(path, None, 0)
        if not need:
            return path
        buf = ctypes.create_unicode_buffer(need)
        if not fn(path, buf, need):
            return path
        return buf.value or path
    except (ImportError, AttributeError, OSError):
        return path


def _windows_statusline_exe() -> str:
    return _windows_short_path(sys.executable).replace("\\", "/")


def _statusline_command() -> str:
    if platform.system() == "Windows":
        # POSIX の存在ガードが書けないため、絶対パスで直接指す。
        #
        # Claude Code は Windows の statusLine を Git Bash（あれば）か、無ければ
        # PowerShell（-NoProfile -NonInteractive -Command）で実行する。cmd は経由
        # しない（2026-08-01、CLI 2.1.87 の実装で確認）。この2つはクォートの要求が
        # 正反対で、両方で動く形は「実行ファイルは裸・引数はクォート」しかない。
        #   bash       : バックスラッシュはエスケープとして食われて消え
        #                command not found になる（311C4W991 で実機確認）ため / に
        #                統一する。空白入りパスにはクォートが要る。
        #   PowerShell : `"...exe" "..."` は式として解釈され Unexpected token で
        #                落ちる。実行ファイルをクォートするなら `&` の前置が要るが、
        #                それは bash 側で構文エラーになる。
        # そこで実行ファイルは 8.3 短縮パスにして空白そのものを消し、裸で置く。
        # 引数側のクォートはどちらのシェルでも素通しなので、こちらは残す。
        py = _windows_statusline_exe()
        script = str(CLAUDE / "statusline.py").replace("\\", "/")
        return f'{py} "{script}"'
    # statusline.py が無い／リンクが切れていてもエラーにしない。
    return "[ -f ~/.claude/statusline.py ] && python3 ~/.claude/statusline.py || true"


def ensure_statusline_setting(dry: bool, quiet: bool):
    """statusLine を追記する。未設定なら追記、本スクリプトが書いた値なら更新。

    無条件の上書きはしない。別の仕組みで配線している環境の設定を壊し、各自が手で
    変えた値も消える（本人環境で2度発生した）。一方で「既にあれば一切触らない」だけ
    だと、旧実装が書いた古い形（3種類に分裂していた）が永久に直らないため、
    **statusline.py を指している値に限って**最新の形へ寄せる。
    """
    path = CLAUDE / "settings.json"
    try:
        settings = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        settings = {}

    want = _statusline_command()
    if platform.system() == "Windows" and " " in _windows_statusline_exe():
        log(
            "⚠️  Python の実行ファイルパスに空白があり、8.3 短縮名も取得できませんでした。"
            "statusLine が表示されない場合は空白を含まない場所へ Python を入れ直してください",
            quiet,
        )
    cur = settings.get("statusLine")
    if isinstance(cur, dict):
        cur_cmd = str(cur.get("command", ""))
        if cur_cmd == want:
            log("ℹ️  settings.json の statusLine は最新です", quiet)
            return
        if "statusline.py" not in cur_cmd:
            log("ℹ️  settings.json の statusLine は別の仕組みのため変更しません", quiet)
            return
        action = "更新"
    else:
        action = "追記"

    if dry:
        log(f"（dry-run）settings.json の statusLine を{action}します", quiet)
        return
    settings["statusLine"] = {"type": "command", "command": want}
    path.write_text(json.dumps(settings, indent=2, ensure_ascii=False), encoding="utf-8")
    log(f"✅ settings.json の statusLine を{action}しました", quiet)


def _python_for_agents() -> str:
    """agy・Codex から status line のスクリプトを起動する Python。

    Windows は Claude Code と同じ理由で、空白を消した 8.3 短縮パスを裸で置く
    （_statusline_command）。POSIX は python3 で足りる。"""
    if platform.system() == "Windows":
        return _windows_statusline_exe()
    return "python3"


def _agy_statusline_command(script: Path) -> str:
    """agy の statusLine.command を組み立てる。

    Windows の agy（1.5.30 で確認）は command を cmd /c へ単一引数として渡すため、
    ダブルクォートがあると \" にエスケープされて Python がファイルを開けなくなる。
    8.3 短縮パスで空白を消し、空白が無ければクォートを付けずに並べる。"""
    py = _python_for_agents()
    if platform.system() == "Windows":
        s = _windows_short_path(str(script)).replace("\\", "/")
        return f"{py} {s}" if " " not in s else f'{py} "{s}"'
    return f'{py} "{script}"'


def ensure_agy_statusline(dry: bool, quiet: bool):
    """agy の status line を agy_statusline.py にする（agy が入っている端末だけ）。

    agy は statusLine の command に状態の JSON を渡す（1.5.20 で確認）。agy の settings.json は
    agy が信頼したフォルダを書き足していく端末ごとのファイルなので、statusLine の項目だけを
    書く。別の仕組みの statusLine には触れない。agy を一度も起動していなくても置ける。"""
    script = CLAUDE / "agy_statusline.py"
    if not shutil.which("agy") or not script.exists():
        return
    path = Path.home() / ".gemini" / "antigravity-cli" / "settings.json"
    try:
        settings = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        settings = {}
    except json.JSONDecodeError:
        log("⚠️  agy の settings.json が読めないため status line を設定しません", quiet)
        return
    cmd = _agy_statusline_command(script)
    if platform.system() == "Windows" and '"' in cmd:
        log(
            "⚠️  agy_statusline.py のパスに空白が残り、8.3 短縮名も取得できませんでした。"
            "statusLine が動かない場合は空白を含まない場所へ配置してください",
            quiet,
        )
    want = {"type": "command", "command": cmd}
    cur = settings.get("statusLine")
    if cur == want:
        log("ℹ️  agy の status line は最新です", quiet)
        return
    if isinstance(cur, dict) and "statusline" not in str(cur.get("command", "")):
        log("ℹ️  agy の status line は別の仕組みのため変更しません", quiet)
        return
    if dry:
        log("（dry-run）agy の status line を設定します", quiet)
        return
    settings["statusLine"] = want
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(settings, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    log("✅ agy の status line を設定しました", quiet)


def ensure_agy_trust(root: Path, dry: bool, quiet: bool):
    """いまある作業場を agy の信頼に足す（agy が入っている端末だけ）。範囲と理由は pj-agy-trust.py の冒頭。"""
    script = root / "skills" / "pj" / "scripts" / "pj-agy-trust.py"
    if not shutil.which("agy") or not script.exists():
        return
    r = subprocess.run([sys.executable, str(script), "--all"] + (["--dry-run"] if dry else []),
                       capture_output=True, encoding="utf-8", errors="replace",
                       env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    n = len(r.stdout.splitlines())
    if r.returncode:
        log(f"⚠️  {r.stderr.strip()}", quiet)
    elif not n:
        log("ℹ️  agy の信頼するフォルダは最新です", quiet)
    else:
        log(f"（dry-run）agy の信頼するフォルダに {n} 件を足します" if dry
            else f"✅ agy の信頼するフォルダに {n} 件を足しました", quiet)


AGY_HOOK_NAME = "claude-toolkit"
AGY_HOOK_EVENTS = ("SessionStart", "PreInvocation", "PreToolUse", "PostToolUse", "Stop")


def agy_hook_spec() -> dict:
    """agy の hooks.json に置く、Claude Code と共通のフックの入口（hooks/agent-hook.py）の登録。

    どのフックをどのイベントで動かすかは各スクリプトの冒頭の `# hook-agents:` が決め、ここには
    持たない。agy は Windows では cmd /c でコマンドを実行するので、sh の構文を使わずに Python と
    スクリプトの絶対パスを並べる。"""
    script = str(CLAUDE / "hooks" / "agent-hook.py").replace(chr(92), "/")
    spec = {}
    for ev in AGY_HOOK_EVENTS:
        h = {"type": "command", "command": f'{_python_for_agents()} "{script}" agy {ev}', "timeout": 60}
        spec[ev] = [{"matcher": "*", "hooks": [h]}] if ev in ("PreToolUse", "PostToolUse") else [h]
    return spec


def ensure_agy_hooks(dry: bool, quiet: bool):
    """agy のグローバルの hooks.json に、Claude Code と共通のフックの入口を登録する（agy が入っている端末だけ）。

    hooks.json は名前ごとのフックの集まりで、Orca などほかの仕組みも自分の名前で書く。ここでは
    AGY_HOOK_NAME の項目だけを書き、ほかの名前には触れない（hooks/README.md「複数のエージェントでのフック」）。"""
    if not shutil.which("agy") or not (CLAUDE / "hooks" / "agent-hook.py").exists():
        return
    path = Path.home() / ".gemini" / "config" / "hooks.json"
    try:
        hooks = json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        hooks = {}
    except json.JSONDecodeError:
        log("⚠️  agy の hooks.json が読めないため、共通のフックを登録しません", quiet)
        return
    want = agy_hook_spec()
    if hooks.get(AGY_HOOK_NAME) == want:
        log("ℹ️  agy の共通のフックは登録済みです", quiet)
        return
    if dry:
        log("（dry-run）agy の hooks.json に共通のフックを登録します", quiet)
        return
    hooks[AGY_HOOK_NAME] = want
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(hooks, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    log("✅ agy の hooks.json に共通のフックを登録しました", quiet)


def _toml_set(lines, table, key, value_line):
    """[table] の key を value_line にする（無ければ区画の末尾、表が無ければ見出しごと末尾へ）。"""
    hdr = next((i for i, l in enumerate(lines) if l.strip() == f"[{table}]"), None)
    if hdr is None:
        while lines and lines[-1].strip() == "":
            lines.pop()
        lines += ["", f"[{table}]", value_line, ""]
        return True
    end = next((i for i in range(hdr + 1, len(lines)) if lines[i].strip().startswith("[")), len(lines))
    for i in range(hdr + 1, end):
        if lines[i].split("=", 1)[0].strip() == key:
            if lines[i] == value_line:
                return False
            lines[i] = value_line
            return True
    insert = end
    while insert > hdr + 1 and lines[insert - 1].strip() == "":
        insert -= 1
    lines.insert(insert, value_line)
    return True


def ensure_codex_statusline(dry: bool, quiet: bool):
    """Codex の status line を codex_statusline.py にする（Codex が入っている端末だけ）。

    Codex（0.172.0 で確認）は status line を MCP の stdio サーバーから受け取る実験機能を持つ。
    config.toml は Codex 自身が書き込む端末ごとのファイルなので、次の3つだけを書く。
      [features] tui_extensions_statusline = true
      [tui] status_line_provider = { server = "statusline", tool = "statusline" }
      [mcp_servers.statusline] command・args
    status_line_provider が別の provider を指していれば触れない。"""
    script = CLAUDE / "codex_statusline.py"
    if not shutil.which("codex") or not script.exists():
        return
    home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    path = home / "config.toml"
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        text = ""
    lines = text.split("\n") if text else []
    provider = 'status_line_provider = { server = "statusline", tool = "statusline" }'
    for l in lines:
        if l.split("=", 1)[0].strip() == "status_line_provider" and l.strip() != provider:
            log("ℹ️  Codex の status line は別の仕組みのため変更しません", quiet)
            return
    py = sys.executable if platform.system() == "Windows" else "python3"
    changed = False
    changed |= _toml_set(lines, "features", "tui_extensions_statusline", "tui_extensions_statusline = true")
    changed |= _toml_set(lines, "tui", "status_line_provider", provider)
    changed |= _toml_set(lines, "mcp_servers.statusline", "command", f"command = {json.dumps(py)}")
    changed |= _toml_set(lines, "mcp_servers.statusline", "args",
                         f"args = {json.dumps(['-u', str(script)])}")
    if not changed:
        log("ℹ️  Codex の status line は最新です", quiet)
        return
    new = "\n".join(lines)
    try:
        import tomllib
        tomllib.loads(new)
    except ImportError:
        pass
    except Exception:
        log("⚠️  Codex の config.toml を書き換えると TOML として読めなくなるため、status line を設定しません", quiet)
        return
    if dry:
        log("（dry-run）Codex の status line を設定します", quiet)
        return
    home.mkdir(parents=True, exist_ok=True)
    # config.toml は MCP の秘密の値を持つことがあるので、新しく作るときも本人だけが読める形にする
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
        f.write(new)
    log("✅ Codex の status line を設定しました（Codex を起動し直すと出ます）", quiet)


AGENTS_MD_PLUGIN = "cc-plugin-agents-md@builtin"
AGENTS_MD_MODE = "claude-md-and-agents-md"


def ensure_agents_md_setting(dry: bool, quiet: bool):
    """Claude Code に CLAUDE.md と AGENTS.md を両方読ませる設定を入れる。

    プロジェクトの指示ファイルは AGENTS.md に移す（skills/agents-md-migrate）。Claude Code は既定では、
    起動したフォルダとその上に CLAUDE.md が1つでもあると AGENTS.md を全部読まないので、移す途中や
    CLAUDE.md が取り残されたときに指示が黙って落ちる。両方を読む設定でそれを防ぐ。各自が別の値を
    入れていれば触らない。
    """
    path = CLAUDE / "settings.json"
    try:
        settings = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        settings = {}
    opts = settings.setdefault("pluginConfigs", {}).setdefault(AGENTS_MD_PLUGIN, {}).setdefault("options", {})
    cur = opts.get("instructionFiles")
    if cur == AGENTS_MD_MODE:
        log("ℹ️  settings.json の AGENTS.md の読み方は設定済みです", quiet)
        return
    if cur is not None:
        log(f"ℹ️  settings.json の AGENTS.md の読み方は各自の値（{cur}）のため変更しません", quiet)
        return
    if dry:
        log("（dry-run）settings.json に CLAUDE.md と AGENTS.md を両方読む設定を追記します", quiet)
        return
    opts["instructionFiles"] = AGENTS_MD_MODE
    path.write_text(json.dumps(settings, indent=2, ensure_ascii=False), encoding="utf-8")
    log("✅ settings.json に CLAUDE.md と AGENTS.md を両方読む設定を追記しました", quiet)


RETENTION_DAYS = 36500


def ensure_retention_setting(dry: bool, quiet: bool):
    """セッション記録（~/.claude/projects の jsonl）を消さない日数を入れる。

    Claude Code は既定で30日より古い記録を起動時に消す。記録は作業の経緯の原本で、
    端末の外に写す仕組みが無い人では消えると戻らないので、事実上消さない日数にする。
    各自が値を入れていれば触らない（短い値なら知らせるだけ）。
    """
    path = CLAUDE / "settings.json"
    try:
        settings = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        settings = {}
    cur = settings.get("cleanupPeriodDays")
    if cur is not None:
        if isinstance(cur, int) and cur < RETENTION_DAYS:
            log(f"ℹ️  settings.json の cleanupPeriodDays は各自の値（{cur}日）のため変更しません。それより古いセッション記録は消えます", quiet)
        else:
            log("ℹ️  settings.json のセッション記録の保存日数は設定済みです", quiet)
        return
    if dry:
        log(f"（dry-run）settings.json に cleanupPeriodDays={RETENTION_DAYS} を追記します", quiet)
        return
    settings["cleanupPeriodDays"] = RETENTION_DAYS
    path.write_text(json.dumps(settings, indent=2, ensure_ascii=False), encoding="utf-8")
    log(f"✅ settings.json に cleanupPeriodDays={RETENTION_DAYS}（セッション記録を消さない）を追記しました", quiet)


def notice_claude_md(quiet: bool):
    """~/Projects に CLAUDE.md が残っていれば、AGENTS.md へ移すよう知らせる（移すのは各自の了承の後）。"""
    root = Path.home() / "Projects"
    if quiet or not root.is_dir():
        return
    skip = {"node_modules", "reference", "legacy", "vendor", "__pycache__"}
    found = []
    for d, dirs, files in os.walk(root):
        dirs[:] = [x for x in dirs if not x.startswith(".") and x not in skip]
        if "CLAUDE.md" in files:
            found.append(Path(d) / "CLAUDE.md")
    if found:
        print()
        print(f"📝 ~/Projects にプロジェクトの指示ファイル CLAUDE.md が {len(found)} 件あります。")
        print("   AGENTS.md へ移すと Claude Code・Codex などが共通に読みます。Claude Code に")
        print("   「指示ファイルを AGENTS.md に移して」と頼むと、計画を見せてから移します（/agents-md-migrate）。")


NOTIFY_ENV = Path.home() / ".config" / "claude-chat-notify" / "webhook.env"
NOTIFY_HOOKS = [("Stop", "notify-chat.sh"), ("UserPromptSubmit", "notify-chat-start.sh")]


def ensure_notify_hooks(dry: bool, quiet: bool):
    """完了通知のフックを settings.json に登録する（hooks/README.md「登録」）。

    Webhook（NOTIFY_ENV）を置いた端末に限る。置いていない端末ではフックは何もせずに
    終わるが、登録すると応答のたびにシェルが1本起動するので、使わない人の設定には
    足さない。既にどこかの仕組みが同じスクリプトを登録していれば触らない——
    家族向けの配布では、以前から別の手順で同じ呼び出しを登録している。
    """
    if not NOTIFY_ENV.is_file():
        return
    path = CLAUDE / "settings.json"
    try:
        settings = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        settings = {}
    hooks = settings.setdefault("hooks", {})

    added = []
    for event, script in NOTIFY_HOOKS:
        groups = hooks.setdefault(event, [])
        registered = any(
            f"hooks/{script}" in str(h.get("command", ""))
            for g in groups if isinstance(g, dict)
            for h in g.get("hooks", []) if isinstance(h, dict)
        )
        if registered:
            continue
        # Windows でも Git Bash が実行するので同じ形でよい（家族向けの配布で実績がある）
        cmd = f"""bash -lc '"$HOME/.claude/hooks/{script}"'"""
        groups.append({"hooks": [{"type": "command", "command": cmd}]})
        added.append(event)

    if not added:
        return
    if dry:
        log(f"（dry-run）settings.json の {'・'.join(added)} に完了通知を登録します", quiet)
        return
    path.write_text(json.dumps(settings, indent=2, ensure_ascii=False), encoding="utf-8")
    log(f"✅ settings.json の {'・'.join(added)} に完了通知を登録しました", quiet)


PERSON_PROTOCOL_CMD = 'f="$HOME/.claude/hooks/person-protocol.sh"; [ -f "$f" ] || exit 0; bash "$f"'


def ensure_person_protocol_hook(dry: bool, quiet: bool):
    """人物情報のプロトコル（guides/PERSON-PROTOCOL.md）を、起動・再開・/clear・会話の要約のたびに
    文脈へ流し込むフックを settings.json に登録する。指示ファイルから読ませただけでは、会話の要約の後に
    埋もれ、人名の漢字の推測を防ぐ規則が効かなくなるため（hooks/README.md の language-guard と同じ理由）。
    既に SessionStart で PERSON-PROTOCOL.md を読ませている設定には触らない。
    """
    path = CLAUDE / "settings.json"
    try:
        settings = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        settings = {}
    groups = settings.setdefault("hooks", {}).setdefault("SessionStart", [])
    if any("person-protocol.sh" in str(h.get("command", ""))
           for g in groups if isinstance(g, dict)
           for h in g.get("hooks", []) if isinstance(h, dict)):
        return
    # 以前の形（settings.json に cat を直接書いた登録）は外す。スクリプトにしたのは、冒頭の宣言
    # （# hook-agents:）で Codex と agy にも同じものを流すため（hooks/README.md「複数のエージェントでのフック」）
    for g in groups:
        if isinstance(g, dict):
            g["hooks"] = [h for h in g.get("hooks", []) if not (isinstance(h, dict) and
                          "PERSON-PROTOCOL.md" in str(h.get("command", "")) and str(h.get("command", "")).lstrip().startswith("cat "))]
    groups[:] = [g for g in groups if not (isinstance(g, dict) and not g.get("hooks"))]
    groups.append({"matcher": "startup|resume|clear|compact",
                   "hooks": [{"type": "command", "command": PERSON_PROTOCOL_CMD}]})
    if dry:
        log("（dry-run）settings.json の SessionStart に人物情報のプロトコルの読み込みを登録します", quiet)
        return
    path.write_text(json.dumps(settings, indent=2, ensure_ascii=False), encoding="utf-8")
    log("✅ settings.json の SessionStart に人物情報のプロトコルの読み込みを登録しました", quiet)


PJ_ENDED_HOOKS = (("UserPromptSubmit", "pj-ended-reset.py"), ("Stop", "pj-ended-sweep.py"))


def ensure_pj_ended_hook(dry: bool, quiet: bool):
    """終了の印のフック2つを settings.json に登録する（hooks/README.md「pj の終了の印」）。

    pj の wt-finish.sh は、終了の手順で統合した Orca の作業場に終了の印を置く。応答の終わり（Stop）に
    pj-ended-sweep.py がその作業場を閉じ、終了の後に会話を続けたら（UserPromptSubmit）pj-ended-reset.py が
    印を消す。後者の登録が無いと、続けている会話の作業場まで閉じられ得る（skills/pj/README.md
    「4. Orca で開く」）。既に登録があるイベントには触らない。
    """
    path = CLAUDE / "settings.json"
    try:
        settings = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        settings = {}
    added = []
    for event, script in PJ_ENDED_HOOKS:
        groups = settings.setdefault("hooks", {}).setdefault(event, [])
        if any(script in str(h.get("command", ""))
               for g in groups if isinstance(g, dict)
               for h in g.get("hooks", []) if isinstance(h, dict)):
            continue
        cmd = f'f="$HOME/.claude/hooks/{script}"; [ -f "$f" ] || exit 0; python3 "$f"'
        groups.append({"hooks": [{"type": "command", "command": cmd}]})
        added.append(event)
    if not added:
        return
    if dry:
        log(f"（dry-run）settings.json の {'・'.join(added)} に終了の印のフックを登録します", quiet)
        return
    path.write_text(json.dumps(settings, indent=2, ensure_ascii=False), encoding="utf-8")
    log(f"✅ settings.json の {'・'.join(added)} に終了の印のフックを登録しました", quiet)


SESSION_ACCOUNT_CMD = 'f="$HOME/.claude/hooks/session-account.py"; [ -f "$f" ] || exit 0; python3 "$f"'


def ensure_session_account_hook(dry: bool, quiet: bool):
    """セッションのアカウントの台帳のフック（hooks/session-account.py）を settings.json に登録する
    （hooks/README.md「セッションのアカウントの台帳」）。Orca の管理アカウントは記録を ~/.claude/projects に
    共有するので、これが無いと claude-usage でアカウントごとの消費を分けられない。既に登録があれば触らない。
    """
    path = CLAUDE / "settings.json"
    try:
        settings = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        settings = {}
    groups = settings.setdefault("hooks", {}).setdefault("SessionStart", [])
    if any("session-account.py" in str(h.get("command", ""))
           for g in groups if isinstance(g, dict)
           for h in g.get("hooks", []) if isinstance(h, dict)):
        return
    groups.append({"matcher": "startup|resume",
                   "hooks": [{"type": "command", "command": SESSION_ACCOUNT_CMD}]})
    if dry:
        log("（dry-run）settings.json の SessionStart にセッションのアカウントの台帳を登録します", quiet)
        return
    path.write_text(json.dumps(settings, indent=2, ensure_ascii=False), encoding="utf-8")
    log("✅ settings.json の SessionStart にセッションのアカウントの台帳を登録しました", quiet)


def ensure_claude_md(inst, dry: bool):
    """instructions/ を読ませる @行を ~/.claude/CLAUDE.md に用意する。

    無ければ作る。あれば書き換えず、足りない行だけを表示する。既存の CLAUDE.md は
    各自が育てているファイルで、行の順序や前後の文脈に意味があるため自動で触らない。

    従来は初回のみ「次を足してください」と案内していた。しかし CLAUDE.md が無くても
    配線の記録さえあれば2回目以降は何も出ないため、**一度案内を見送った端末では
    instructions/ が永久に読まれないまま**になっていた（2026-08-15 に確認）。
    案内を毎回出すのではなく、実際に足りないときだけ出す形にする。
    """
    path = CLAUDE / "CLAUDE.md"
    want = [f"@instructions/{md.name}" for md in inst]

    if not path.exists():
        if dry:
            print()
            print(f"（dry-run）{path} を作成し、@行を {len(want)} 件書きます")
            return
        path.write_text("\n".join(want) + "\n", encoding="utf-8")
        print()
        print(f"✅ ~/.claude/CLAUDE.md を作成しました（@行 {len(want)} 件）")
        return

    body = path.read_text(encoding="utf-8", errors="replace")
    # 配布元で消えた断片（2026-12-12 に documents.md を guides/DOCUMENTS.md へ移した等）の @行は、
    # 実体が無く黙って読まれないだけなので外す。実体のある行（各自の断片を含む）には触れない
    stale = [l for l in body.splitlines()
             if re.match(r"^@instructions/[^\s]+\.md$", l.strip()) and not (CLAUDE / l.strip()[1:]).exists()]
    if stale:
        if dry:
            print(f"（dry-run）~/.claude/CLAUDE.md から実体の無い @行 {len(stale)} 件を外します")
        else:
            body = "\n".join(l for l in body.splitlines() if l not in stale) + "\n"
            path.write_text(body, encoding="utf-8")
            print(f"✅ ~/.claude/CLAUDE.md から実体の無い @行を外しました: {'、'.join(x.strip() for x in stale)}")
    missing = [line for line in want if line not in body]
    if not missing:
        return
    print()
    print("instructions/ は置くだけでは読まれません。~/.claude/CLAUDE.md に次を足してください:")
    for line in missing:
        print(f"  {line}")


# --- llm-wiki -------------------------------------------------------------
#
# llm-wiki-template（schema・点検スクリプト・vault の移行）は別リポジトリだが、
# 取り直しをそちらの手順に任せると、pull し忘れた端末が古い運用のまま残る。
# 2026-09-26、作業ログ log.md の廃止が明子さんの端末に1台も届いていなかった。
# Windows の LLM-WIKI.md はコピーなので pull しても変わらず、clone の場所も端末で
# 違うため schema に書いたスクリプトのパスが存在しなかった。
#
# そこで、端末が必ず通る本スクリプトで毎回次を行う。clone が無い端末では何もしない。
#   1. テンプレートを pull
#   2. ~/.claude/llm-wiki-template を clone の実体への別名として張る（schema はこのパスで書く）
#   3. ~/.claude/LLM-WIKI.md を他の配布物と同じ方式（symlink / copy）で置き直す
#   4. テンプレートの scripts/vault-migrate.py で vault を現行の schema に合わせる

WIKI_ALIAS = CLAUDE / "llm-wiki-template"
WIKI_CANDIDATES = [Path.home() / "Projects" / "llm-wiki-template",
                   Path.home() / "Projects" / "tosh13" / "llm-wiki-template"]


def _find_wiki_template():
    guide = CLAUDE / "LLM-WIKI.md"
    cands = []
    if guide.is_symlink():
        cands.append(Path(os.path.realpath(guide)).parent.parent)
    if WIKI_ALIAS.exists():
        cands.append(Path(os.path.realpath(WIKI_ALIAS)))
    cands += WIKI_CANDIDATES
    for c in cands:
        if (c / "schema" / "LLM-WIKI.md").is_file() and (c / ".git").exists():
            return c.resolve()
    return None


def _ensure_alias(target: Path) -> bool:
    """WIKI_ALIAS を target への別名にする。Windows は管理者権限の要らないジャンクション。"""
    if os.path.realpath(WIKI_ALIAS) == str(target) and WIKI_ALIAS.exists():
        return False
    if WIKI_ALIAS.is_symlink() or WIKI_ALIAS.is_file():
        WIKI_ALIAS.unlink()
    elif WIKI_ALIAS.is_dir():
        # ジャンクションは is_symlink() が False を返す。rmdir はリンクだけを外し中身に触らない。
        # rmtree はジャンクション越しに実体を消しうるので使わない。中身のある実ディレクトリなら失敗して止まる。
        os.rmdir(WIKI_ALIAS)
    if platform.system() == "Windows":
        subprocess.run(["cmd", "/c", "mklink", "/J", str(WIKI_ALIAS), str(target)],
                       check=True, capture_output=True)
    else:
        WIKI_ALIAS.symlink_to(target, target_is_directory=True)
    return True


def sync_llm_wiki(mode: str, dry: bool, quiet: bool):
    tpl = _find_wiki_template()
    if tpl is None:
        return
    if dry:
        print(f"（dry-run）llm-wiki-template {tpl} を pull し、別名・LLM-WIKI.md・vault を合わせます")
        return
    try:
        r = subprocess.run(["git", "-C", str(tpl), "pull", "--ff-only", "-q"],
                           capture_output=True, text=True, timeout=120)
        if r.returncode != 0:
            print(f"⚠️  llm-wiki-template の pull に失敗しました（手元の版のまま続けます）: {r.stderr.strip()[:200]}")
    except (OSError, subprocess.TimeoutExpired) as e:
        print(f"⚠️  llm-wiki-template の pull に失敗しました（手元の版のまま続けます）: {e}")
    try:
        if _ensure_alias(tpl):
            log(f"✅ {WIKI_ALIAS} → {tpl}", quiet)
    except (OSError, subprocess.CalledProcessError) as e:
        print(f"⚠️  {WIKI_ALIAS} を張れませんでした: {e}")
    try:
        _place(tpl / "schema" / "LLM-WIKI.md", CLAUDE / "LLM-WIKI.md", mode)
    except OSError as e:
        print(f"⚠️  ~/.claude/LLM-WIKI.md を置けませんでした: {e}")
    mig = tpl / "scripts" / "vault-migrate.py"
    if mig.is_file():
        r = subprocess.run([sys.executable, str(mig)], capture_output=True, text=True,
                           encoding="utf-8", errors="replace")
        out = (r.stdout + r.stderr).strip()
        if out:
            print(out)


# --- git の設定 -----------------------------------------------------------

def ensure_git_default_branch(name: str, dry: bool, quiet: bool):
    """`git init` が作る最初のブランチ名を global 設定で固定する。

    Git の組み込み既定は今も master で、Git for Windows のインストーラは system の
    gitconfig へ master を書く。一方 GitHub は 2020-10 以降、GitHub 上で作った
    リポジトリの既定を main にした。この食い違いが続いているため、設定しない端末で
    `git init` したリポジトリだけが master になり、名前が端末ごとに割れる。

    割れても手元では何も起きない。表面化するのはブランチ名を書いた URL
    （.../blob/main/...）が別のリポジトリに対して 404 を返すときで、作った本人が
    気づく機会が無い。1行の設定で恒久的に止まるので配線に含める。

    **既に global へ別の値が入っているときは上書きしない。** 意図して選んだ値であり、
    system より global が優先される以上、こちらが勝手に変えると本人の選択が消える。
    """
    if shutil.which("git") is None:
        log("ℹ️  git が見つからないため init.defaultBranch は設定しません", quiet)
        return

    def _git(*args):
        return subprocess.run(["git", *args], capture_output=True, text=True)

    cur = _git("config", "--global", "--get", "init.defaultBranch").stdout.strip()
    if cur == name:
        log(f"ℹ️  git の init.defaultBranch は既に {name} です", quiet)
        return
    if cur:
        log(f"ℹ️  git の init.defaultBranch は {cur} が設定済みのため変更しません", quiet)
        return
    if dry:
        log(f"（dry-run）git の init.defaultBranch を {name} に設定します", quiet)
        return
    r = _git("config", "--global", "init.defaultBranch", name)
    if r.returncode != 0:
        log(f"⚠️  git の init.defaultBranch を設定できませんでした: {r.stderr.strip()}", quiet)
        return
    log(f"✅ git の init.defaultBranch を {name} に設定しました", quiet)


# --- エントリポイント -----------------------------------------------------

def main() -> int:
    default_mode = "copy" if platform.system() == "Windows" else "symlink"
    p = argparse.ArgumentParser(description="claude-toolkit を ~/.claude/ へ配置する")
    p.add_argument("--root", default=str(Path(__file__).resolve().parent))
    p.add_argument("--mode", choices=("symlink", "copy"), default=default_mode)
    p.add_argument("--label", default="claude-toolkit/install.py")
    p.add_argument("--no-settings", action="store_true")
    p.add_argument("--git-default-branch", metavar="NAME",
                   help="git の init.defaultBranch を NAME にする（未指定なら触らない）")
    p.add_argument("--force", action="store_true")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--quiet", action="store_true")
    a = p.parse_args()

    root = Path(a.root).resolve()
    if not (root / "skills").is_dir():
        print(f"エラー: claude-toolkit の中身が見つかりません: {root}")
        return 1

    CLAUDE.mkdir(parents=True, exist_ok=True)
    if not check_owner(root, a.label, a.force, a.quiet):
        return 2

    prev = read_marker()
    plan = Plan()
    place_skills(root, a.mode, plan, a.dry_run, a.quiet)
    place_md_dirs(root, a.mode, plan, a.dry_run, a.quiet)
    place_scripts(root, a.mode, plan, a.dry_run, a.quiet)
    place_hooks(root, a.mode, plan, a.dry_run, a.quiet)
    has_sl = place_statusline(root, a.mode, plan, a.dry_run, a.quiet)
    place_box(root, a.dry_run, a.quiet)
    place_claude_chrome(root, a.dry_run, a.quiet)
    place_orca_bots(root, a.mode, a.dry_run, a.quiet)
    remove_orphans(plan, prev, root, a.dry_run, a.quiet)
    sync_llm_wiki(a.mode, a.dry_run, a.quiet)
    if not a.no_settings and has_sl:
        ensure_statusline_setting(a.dry_run, a.quiet)
    # agy・Codex の設定は Claude Code の settings.json と別のファイルなので --no-settings に関わらず行う
    if has_sl:
        ensure_agy_statusline(a.dry_run, a.quiet)
        ensure_codex_statusline(a.dry_run, a.quiet)
    ensure_agy_trust(root, a.dry_run, a.quiet)
    ensure_agy_hooks(a.dry_run, a.quiet)
    if not a.no_settings:
        ensure_notify_hooks(a.dry_run, a.quiet)
        ensure_person_protocol_hook(a.dry_run, a.quiet)
        ensure_pj_ended_hook(a.dry_run, a.quiet)
        ensure_session_account_hook(a.dry_run, a.quiet)
        ensure_agents_md_setting(a.dry_run, a.quiet)
        ensure_retention_setting(a.dry_run, a.quiet)
    if a.git_default_branch:
        ensure_git_default_branch(a.git_default_branch, a.dry_run, a.quiet)

    if not a.dry_run:
        write_marker(root, a.label, a.mode, plan.placed)

    inst = [m for m in sorted((root / "instructions").glob("*.md")) if m.name != "README.md"]
    if a.quiet:
        if inst:
            import contextlib
            with contextlib.redirect_stdout(None):
                ensure_claude_md(inst, a.dry_run)
        return 1 if plan.failed else 0

    verb = "symlink" if a.mode == "symlink" else "コピー"
    head = "（dry-run）" if a.dry_run else ""
    first = not prev
    print(f"{head}claude-toolkit を配置しました（{verb}・配布元 {root}）")
    print(f"  ~/.claude/skills/        {sum(1 for r in plan.placed if r.startswith('skills/'))} 件")
    print(f"  ~/.claude/conventions/   {sum(1 for r in plan.placed if r.startswith('conventions/'))} 件（作業種別ごとの規約）")
    print(f"  ~/.claude/               {sum(1 for r in plan.placed if '/' not in r and r != 'statusline.py')} 件（参照文書 SESSION-END.md 等）")
    print(f"  ~/.claude/instructions/  {sum(1 for r in plan.placed if r.startswith('instructions/'))} 件（グローバル指示の断片）")
    n_scripts = sum(1 for r in plan.placed if r.startswith("scripts/"))
    if n_scripts:
        print(f"  ~/.claude/scripts/       {n_scripts} 件（規約が呼ぶスクリプト）")
    n_hooks = sum(1 for r in plan.placed if r.startswith("hooks/"))
    if n_hooks:
        print(f"  ~/.claude/hooks/         {n_hooks} 件（フック。登録は hooks/README.md）")
    if has_sl:
        print("  ~/.claude/statusline.py")

    if not first:
        print()
        print(f"前回からの差分: 追加 {len(plan.added)} / 撤去 {len(plan.removed)}")
        for rel in plan.added:
            print(f"  + {rel}")
        for rel in plan.removed:
            print(f"  - {rel}（上流で廃止）")
        if not plan.added and not plan.removed:
            print("  （構成の変化なし。symlink 配置の中身は git pull で既に最新）"
                  if a.mode == "symlink" else "  （構成の変化なし。中身は再コピー済み）")

    if inst:
        ensure_claude_md(inst, a.dry_run)

    notice_claude_md(a.quiet)

    if plan.failed:
        print()
        print(f"⚠️  {len(plan.failed)} 件が失敗しました: {', '.join(plan.failed)}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
