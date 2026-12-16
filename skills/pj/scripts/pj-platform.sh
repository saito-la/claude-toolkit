# pj-platform.sh — pj のスクリプトが source する、Mac と Windows（Git Bash）の差を吸収する部品。
#
#   source "$(dirname "${BASH_SOURCE[0]}")/pj-platform.sh"
#
# 持つもの:
#   PJ_WIN             Windows の Git Bash なら 1、それ以外は 0
#   pj_posix <path>    パスを bash で比べられる形にする。Windows では C:/… や C:\… を /c/… に直す
#                      （git は C:/… を返し、$HOME は /c/… なので、そのまま比べると一致しない）
#   pj_win <path>      Windows のネイティブの exe に渡す形（C:\…）。Mac ではそのまま返す
#   pj_find_orca       orca CLI のパスを出す（見つからなければ空）
#   pj_live_cwds       稼働中の claude の作業フォルダを1行1件で出す（pj_posix の形）
#   pj_claude_cfgs     claude の設定フォルダ（稼働中のセッションの sessions/ と会話の記録の projects/ を持つ）の
#                      候補のうち、実在するものを1行1件で出す（pj_posix の形）
#   pj_claude_home <relpath>  その案件の claude を別の CLAUDE_CONFIG_DIR（専用アカウント）で動かす指定があれば、その
#                      フォルダを出す。指定が無ければ何も出さず 0。指定があるのに引けなければ 1（呼び出し側は止める）
#
# Windows の作り（2026-11-04、311C4W991 で検証）:
# - 稼働中のセッションは ps と lsof では取れない（Git Bash の ps は MSYS のプロセスしか見えず、
#   lsof は無い）。Claude Code は稼働中のセッションを <設定フォルダ>/sessions/<pid>.json に作業フォルダ
#   ごと書くので、それを読み、tasklist でまだ生きている pid に絞る（pj__win_sessions）
# - Python の標準出力は既定で cp932 になり、日本語が化ける。PYTHONUTF8=1 を立てて UTF-8 にする

PJ_WIN=0
case "$(uname -s 2>/dev/null)" in
  MINGW*|MSYS*|CYGWIN*) PJ_WIN=1 ;;
esac

if (( PJ_WIN )); then
  export PYTHONUTF8=1
fi

# 新しく起動する claude の前に、今のセッションから受け継いだ変数を外す PowerShell の1行。
# Windows では窓や端末が起動元の環境を受け継ぐため、Claude Code の中から開くと
# CLAUDE_CODE_CHILD_SESSION などが残り、開いた先が子のセッション扱いになって記録を残さない
# （2026-11-04 に「Transcript saving is off — inherited CLAUDE_CODE_CHILD_SESSION marker」で確認）。
# 利用者やマシンの環境変数に置いた CLAUDE_* は外さない。Mac は iTerm2 と Orca が新しい環境で
# 起動するので要らない
PJ_PS_CLEAN_ENV='Get-ChildItem Env: | Where-Object { $_.Name -match "^(CLAUDE|AI_AGENT$)" -and $null -eq [Environment]::GetEnvironmentVariable($_.Name, "User") -and $null -eq [Environment]::GetEnvironmentVariable($_.Name, "Machine") } | ForEach-Object { Remove-Item -LiteralPath ("Env:" + $_.Name) }'

pj_posix() {
  if (( PJ_WIN )) && [[ -n "${1:-}" ]]; then
    cygpath -u "$1" 2>/dev/null || printf '%s\n' "$1"
  else
    printf '%s\n' "${1:-}"
  fi
}

pj_win() {
  if (( PJ_WIN )) && [[ -n "${1:-}" ]]; then
    cygpath -w "$1" 2>/dev/null || printf '%s\n' "$1"
  else
    printf '%s\n' "${1:-}"
  fi
}

pj_find_orca() {
  local c
  c="$(command -v orca 2>/dev/null || true)"
  if [[ -z "$c" ]]; then
    # brew の cask は /Applications、管理者権限の無い Mac（orca-install-user.sh）は ~/Applications、
    # Windows の利用者向けインストーラ（orca-install-windows.ps1）は %LOCALAPPDATA%\Programs\orca
    local cands=(/Applications/Orca.app/Contents/Resources/bin/orca "$HOME/Applications/Orca.app/Contents/Resources/bin/orca")
    if (( PJ_WIN )) && [[ -n "${LOCALAPPDATA:-}" ]]; then
      cands+=("$(pj_posix "$LOCALAPPDATA")/Programs/orca/resources/bin/orca.exe")
    fi
    for c in "${cands[@]}"; do
      [[ -x "$c" ]] && break
      c=""
    done
  fi
  printf '%s\n' "$c"
}

# claude の設定フォルダの候補。既定は ~/.claude だが、CLAUDE_CONFIG_DIR で別のフォルダを使う claude もある。
# Windows で Orca が起動する claude は Orca のプロファイル（%APPDATA%\orca\claude-profiles\<id>\home）を使うので、
# ~/.claude だけを見ると Orca の作業場の claude を1つも拾えない（2026-12-07、wt-finish.sh の dry-run で
# 「claude の pid: なし」）。そこで3か所を見る
pj_claude_cfgs() {
  local d cands=("$HOME/.claude" "${CLAUDE_CONFIG_DIR:-}")
  if (( PJ_WIN )) && [[ -n "${APPDATA:-}" ]]; then
    cands+=("$(pj_posix "$APPDATA")"/orca/claude-profiles/*/home)
  fi
  for d in "${cands[@]}"; do
    [[ -n "$d" ]] || continue
    d="$(pj_posix "$d")"
    [[ -d "$d" ]] && printf '%s\n' "$d"
  done
  return 0
}

# Windows で、稼働中の claude のセッションの記録（<pid>.json。pid と作業フォルダを持つ）を読み、
# tasklist でまだ生きている pid の分だけを出す。mode が cwds なら作業フォルダ、pids なら作業フォルダが
# <dir> の中にある pid を1行1件で出す。記録は設定フォルダ（pj_claude_cfgs）の sessions/ に書かれる
pj__win_sessions() {
  local mode="$1" root="${2:-}" d dirs=()
  while IFS= read -r d; do
    [[ -d "$d/sessions" ]] && dirs+=("$(pj_win "$d/sessions")")
  done < <(pj_claude_cfgs)
  (( ${#dirs[@]} )) || return 0
  tasklist.exe //FO CSV //NH 2>/dev/null | cut -d, -f2 | tr -cd '0-9\n' > "${TMPDIR:-/tmp}/pj-live-pids.$$" || return 0
  python3 - "$mode" "${TMPDIR:-/tmp}/pj-live-pids.$$" "$(pj_win "$root")" "${dirs[@]}" <<'PY'
import glob, json, os, sys
sys.stdout.reconfigure(encoding="utf-8", newline="\n")
mode, alive_file, root = sys.argv[1:4]
alive = set(open(alive_file, encoding="ascii", errors="ignore").read().split())
root = os.path.normcase(os.path.normpath(root)) if root else ""
seen = set()
for d in sys.argv[4:]:
    for f in glob.glob(os.path.join(d, "*.json")):
        try:
            s = json.load(open(f, encoding="utf-8"))
        except Exception:
            continue
        pid, cwd = str(s.get("pid")), s.get("cwd") or ""
        if pid not in alive or not cwd or pid in seen:
            continue
        seen.add(pid)
        if mode == "cwds":
            print(cwd.replace(os.sep, "/"))
        else:
            c = os.path.normcase(os.path.normpath(cwd))
            if c == root or c.startswith(root + os.sep):
                print(pid)
PY
  rm -f "${TMPDIR:-/tmp}/pj-live-pids.$$"
}

pj_live_cwds() {
  if (( PJ_WIN )); then
    pj__win_sessions cwds | while IFS= read -r c; do pj_posix "$c"; done
    return 0
  fi
  # `pgrep -x claude` は使わない。取りこぼす（2026-09-02 の実測で、稼働中の
  # セッション自身の pid を落とした。原因は pgrep が自分の祖先を既定で除外すること
  # で、-a で含められる）。`ps` で全プロセスを見て comm のベース名で拾う。
  # comm には空白を含むパスが入り得るので $2 では切らない。
  local pids
  pids="$(ps -Ao pid=,comm= 2>/dev/null \
    | awk '{ pid=$1; $1=""; sub(/^ +/,""); n=$0; sub(/.*\//,"",n); if (n=="claude") print pid }' \
    | tr '\n' ',' | sed 's/,$//')"
  [[ -n "$pids" ]] || return 0
  lsof -a -d cwd -p "$pids" -Fn 2>/dev/null | sed -n 's/^n//p'
}

# 稼働中の claude の pid のうち、作業フォルダが <dir> の中にあるもの（wt-finish.sh の遅らせた片付けが、
# そのセッションの終わりを待つのに使う）
pj_live_pids_under() {
  if ! (( PJ_WIN )); then
    # 拾い方は pj_live_cwds と同じ（pgrep を使わない理由もそこ）
    local pids
    pids="$(ps -Ao pid=,comm= 2>/dev/null \
      | awk '{ pid=$1; $1=""; sub(/^ +/,""); n=$0; sub(/.*\//,"",n); if (n=="claude") print pid }' \
      | tr '\n' ',' | sed 's/,$//')"
    [[ -n "$pids" ]] || return 0
    lsof -a -d cwd -p "$pids" -Fpn 2>/dev/null \
      | awk -v dir="${1%/}" '/^p/ { p=substr($0,2) } /^n/ { n=substr($0,2); if (n==dir || index(n, dir "/")==1) print p }'
    return 0
  fi
  pj__win_sessions pids "$1"
}

# 案件ごとの専用アカウントは、使い手が `PJ_CLAUDE_HOME_CMD`（既定は ~/bin/pj-claude-home）に置く実行ファイルで決める。
# 呼び方は `<コマンド> --project <relpath>`。CLAUDE_CONFIG_DIR にするフォルダを標準出力に出し、指定が無い案件は
# 何も出さずに 0 で終わり、指定があるのに引けないときは 0 以外で終わる。コマンドが無ければ何もしない
# （アカウントの値はこのリポジトリに書かない。選択の切り替えは Mac 全体に効くので、起動する claude だけに付ける）
pj_claude_home() {
  local cmd="${PJ_CLAUDE_HOME_CMD:-$HOME/bin/pj-claude-home}"
  [[ -x "$cmd" ]] || return 0
  "$cmd" --project "$1"
}

# 専用設定の2行目は任意の「モデル effort」。旧来の1行だけの出力も受ける。
pj_claude_launch() {
  local data extra valid='^[a-zA-Z0-9][a-zA-Z0-9.-]*$'
  claude_env="" pj_model="" pj_effort=""
  data="$(PJ_CLAUDE_LAUNCH=1 pj_claude_home "$1")" || return 1
  [[ -n "$data" ]] || return 0
  {
    IFS= read -r claude_env || return 1
    if read -r pj_model pj_effort extra; then
      [[ -n "$claude_env" && -z "$extra" && "${pj_model%'[1m]'}" =~ $valid && "$pj_effort" =~ $valid ]] || return 1
    fi
  } <<< "$data"
}

# worktree の中の git 管理外のファイル（.gitignore で外したもの）のうち、作り直せそうにないものを1行ずつ出す。
# git worktree remove は ignored のファイルを確かめずに消すので、統合や片付けの前にこれで洗う
# （2026-12-08、Orca の作業場に attachments/ が残っていた）。キャッシュ・依存・ビルドの出力・.DS_Store は数えない
pj_ignored_originals() {
  git -C "$1" status --porcelain --ignored 2>/dev/null | sed -n 's/^!! //p' \
    | grep -Ev '(^|/)(__pycache__|node_modules|\.venv|venv|dist|build|out|\.pytest_cache|\.mypy_cache|\.ruff_cache|\.next|\.cache)/?$|\.pyc$|(^|/)\.DS_Store$|\.log$' || true
}
