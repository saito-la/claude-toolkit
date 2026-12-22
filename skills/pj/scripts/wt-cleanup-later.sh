#!/usr/bin/env bash
# wt-cleanup-later.sh — wt-finish.sh が裏で起動する、遅らせた片付け。Windows の pj の worktree だけに使う。
#
#   bash wt-cleanup-later.sh <worktree> <本体> <ブランチ> <既定ブランチ> [<待つ pid>...]
#
# Windows の pj の worktree（.claude/worktrees/ の下）は、動いているプロセスの作業フォルダを消せないので、
# worktree の中の claude（<待つ pid>）が終わってから git で消す。
#
# Orca の作業場には使わない。以前は「Orca がエージェントを done と報告したまま2分たったら端末を閉じて
# orca worktree rm する」ために使っていたが、会話の途中に統合が走った回で、続いていた会話の作業場まで閉じた
# （2026-12-08）。Orca の作業場は、終了の印を見て wt-sweep.py が閉じる（pj の README「4. Orca で開く」）。
#
# 待っている間にその worktree で作業が続いた場合に備え、消す直前にもう一度確かめる。未コミットの
# 変更か、origin/<既定ブランチ> に無いコミットがあれば、何も消さずに終わる（統合されていない作業を
# 落とさない）。
#
# 記録は ~/.cache/pj/wt-cleanup.log に1行ずつ足す。待つのは最長24時間。
set -uo pipefail

source "$(dirname "${BASH_SOURCE[0]}")/pj-platform.sh"

wt="$(pj_posix "${1:?worktree}")" main="$(pj_posix "${2:?本体}")" branch="${3:?ブランチ}" default_branch="${4:?既定ブランチ}"
shift 4
# wt-finish.sh は worktree の中から起動するので、このプロセスも worktree を作業フォルダとして
# 受け継ぐ。そのままでは自分が掴んだフォルダを消せない。最初に worktree の外へ出る
cd "$HOME" || cd /
log="$HOME/.cache/pj/wt-cleanup.log"
mkdir -p "$(dirname "$log")"
note() { printf '%s %s %s\n' "$(date '+%F %T')" "${wt/#$HOME/~}" "$*" >> "$log"; }

alive() {  # 渡した pid のうち、まだ動いているものがあれば 0
  local p list
  if (( PJ_WIN )); then
    list="$(tasklist.exe //FO CSV //NH 2>/dev/null | cut -d, -f2 | tr -cd '0-9\n')"
    for p in "$@"; do grep -qx "$p" <<< "$list" && return 0; done
  else
    for p in "$@"; do kill -0 "$p" 2>/dev/null && return 0; done
  fi
  return 1
}

deadline=$(( $(date +%s) + 86400 ))
while (( $# )) && alive "$@"; do
  (( $(date +%s) < deadline )) || { note "24時間待っても claude が終わらないので片付けない"; exit 0; }
  sleep 5
done
sleep 3   # 終わった claude の後始末（記録の書き出し）を待つ

[[ -d "$wt" ]] || { note "既に無い"; exit 0; }
if [[ -n "$(git -C "$wt" status --porcelain 2>/dev/null)" ]]; then
  note "未コミットの変更があるので片付けない"; exit 0
fi
if ! ignored="$(pj_ignored_originals "$wt")"; then
  note "git管理外の原本を確認できないので片付けない"; exit 0
fi
if [[ -n "$ignored" ]]; then
  note "git管理外の原本があるので片付けない（$(head -3 <<< "$ignored")）"; exit 0
fi
git -C "$main" fetch --quiet origin "$default_branch" 2>/dev/null || true
if [[ -n "$(git -C "$wt" log --oneline "origin/$default_branch..HEAD" 2>/dev/null)" ]]; then
  note "origin/$default_branch に無いコミットがあるので片付けない"; exit 0
fi

git -C "$main" worktree remove "$wt" >/dev/null 2>&1 || { note "git worktree remove が失敗した"; exit 0; }
note "worktree を消した"
git -C "$main" worktree prune 2>/dev/null || true

if git -C "$main" show-ref --verify --quiet "refs/heads/$branch"; then
  if [[ -z "$(git -C "$main" log --oneline "origin/$default_branch..$branch" 2>/dev/null)" ]]; then
    git -C "$main" branch -D "$branch" >/dev/null 2>&1 && note "ブランチ $branch を消した"
  else
    note "ブランチ $branch は origin/$default_branch に未統合のコミットを持つので残した"
  fi
fi
