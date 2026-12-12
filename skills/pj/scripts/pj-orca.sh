#!/usr/bin/env bash
# pj-orca.sh — pj の行き先を Orca の作業場にする起動プリミティブ。
#
# pj-open.sh（iTerm2 か Windows Terminal の新しい窓）と pj()（今の端末）は、Orca が動いていれば
# これを呼ぶ。どの入口（pj・/pj・ホットキーの窓・pj リンク）から来ても、セッションが Orca の一覧に
# 載るようにするため。入れ方と設定は claude-toolkit の tools/orca/README.md。
#
#   pj-orca.sh --check                       Orca で開けるなら 0、開けないなら 1
#   pj-orca.sh <relpath> [--agent claude|codex|agy [--model <実名>] [--effort <段階>]] [--prompt-file <file>] [--request "<原文>"]
#   pj-orca.sh --resume <ID> --dir <dir> [--prompt-file <file>]
#   pj-orca.sh --continue <relpath> [--prompt-file <file>]
#   pj-orca.sh --focus <dir> [--match "<最後の依頼の文>"] [--prompt-file <file>]
#
# <relpath> は ~/Projects からの相対パス。リポジトリの下位フォルダ（utokyo/CRPC/education
# など）なら、作業場を作ってから端末で `cd <下位フォルダ> && claude` を実行する。Orca の
# エージェント起動は作業場の最上位でしか始められず、下位フォルダの CLAUDE.md が最初に
# 読まれなくなるため。最上位なら Orca のエージェント起動をそのまま使う。
#
# Windows（2026-11-04、311C4W991 で検証）では、最上位でも Orca のエージェント起動を使わず、
# 作業場を作ってから端末で起動用の .ps1 を実行する。.ps1 は今のセッションから受け継いだ
# CLAUDE_* の変数を外し（pj-platform.sh の PJ_PS_CLEAN_ENV）、依頼文をファイルから読む。
# Orca を Claude Code の中から起動すると、Orca とその端末が CLAUDE_CODE_CHILD_SESSION を
# 受け継ぎ、開いた claude が記録を残さないため。端末のシェルは pwsh（無ければ Windows PowerShell）。
#
# --model・--effort は --agent codex のときだけ使い、codex のモデルの実名（gpt-6.2-sol など。系統名の sol の
# ままでは codex が断る）と reasoning effort を渡す。最上位は Orca のエージェント起動へ、下位フォルダは端末の
# `codex -m <実名> -c model_reasoning_effort=<段階>` へ渡す。省けば codex の既定で起動する。
#
# --request は pj に打った原文。行き先の名前だけでなく用件を含んでいれば、振り分けの1行を
# 付けて最初の指示として渡す（判定は pj-router.py request。開いた先で用件を打ち直さないため）。
#
# --resume は claude-sessions.py open の Orca 版。<dir> が Orca の作業場の中にあればその作業場に
# 端末を足して `claude --resume <ID>` を実行し、作業場が片付いていれば（<dir> が ~/Projects の
# 中なら）新しい作業場を作って同じ下位フォルダで再開する。--resume <ID> は記録をどのフォルダ
# からでも読める（scripts/claude-sessions/README.md）。
#
# --continue は直近セッションの継続（pj-open.sh -c）。<relpath> の直近のセッションを記録から探し、
# Orca で動いていれば --focus、動いていなければ --resume と同じく開く。探し方は README「4. Orca で開く」。
#
# --focus は、<dir> を含む作業場で動いている claude の端末を前に出す。同じ作業場に claude が
# 複数あれば、Orca が覚えている最後の依頼の文が --match と合うものを選ぶ。--prompt-file が
# あれば、その端末へ依頼文を送る。見つからなければ 1 を返す。
#
# Orca に登録していないリポジトリは、その場で登録する。作業場は毎回新しく作る（pj の
# 「本体が空いていれば本体で開く」は持ち込まない。片付けは wt-finish.sh が受け持つ）。
#
# 使わない設定: PJ_LAUNCHER=iterm を環境変数に置くと --check が常に 1 を返し、従来どおり
# iTerm2（Windows では Windows Terminal）で開く。
#
# 作業場の基点は、ローカルの既定ブランチと origin のどちらが他方を含むかで選ぶ（下の「作業場の
# 基点」）。下位フォルダが作業場に入らないときは、作業場を作らずに（作った後なら消して）理由を出す。
#
# 終了コード: 0=起動した / 1=Orca で開けない（理由は標準エラー）/ 2=引数不正
#             3=開かずに止めた（理由は標準エラー。依頼文は残す）
# pj-open.sh は、Orca が動いているのに 0 以外が返れば、別の窓へ戻らずに止まる。
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$SCRIPT_DIR/pj-platform.sh"
PROJECTS="$HOME/Projects"
ORCA="$(pj_find_orca)"

available() {
  [[ "${PJ_LAUNCHER:-}" != "iterm" ]] || return 1
  [[ -n "$ORCA" && -x "$ORCA" ]] || return 1
  "$ORCA" status --json 2>/dev/null | grep -q '"reachable": true'
}

if [[ "${1:-}" == "--check" ]]; then
  available
  exit $?
fi

# 終了の印のある作業場（wt-finish.sh が置く）を、開くついでに裏で閉じる。起動を待たせない
( python3 "$SCRIPT_DIR/wt-sweep.py" >/dev/null 2>&1 & ) 2>/dev/null

relpath="" agent="claude" model="" effort="" prompt_file="" request="" resume="" dir="" focus="" match="" cont=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --agent) agent="${2:-}"; shift 2 ;;
    --model) model="${2:-}"; shift 2 ;;
    --effort) effort="${2:-}"; shift 2 ;;
    --prompt-file) prompt_file="${2:-}"; shift 2 ;;
    --request) request="${2:-}"; shift 2 ;;
    --resume) resume="${2:-}"; shift 2 ;;
    --continue) cont="${2:-}"; shift 2 ;;
    --dir) dir="${2:-}"; shift 2 ;;
    --focus) focus="${2:-}"; shift 2 ;;
    --match) match="${2:-}"; shift 2 ;;
    -*) echo "pj-orca.sh: 不明なオプション: $1" >&2; exit 2 ;;
    *) if [[ -z "$relpath" ]]; then relpath="$1"; shift; else echo "pj-orca.sh: 引数が多すぎます: $1" >&2; exit 2; fi ;;
  esac
done
[[ "$agent" == "claude" || "$agent" == "codex" || "$agent" == "agy" ]] || { echo "pj-orca.sh: --agent は claude / codex / agy" >&2; exit 2; }
[[ "$agent" == claude || -z "$cont$focus" ]] || { echo "この操作には共通受付が必要" >&2; exit 2; }
[[ -z "$model$effort" || "$agent" == "codex" ]] || { echo "pj-orca.sh: --model・--effort は --agent codex のときだけ" >&2; exit 2; }
[[ -z "$prompt_file" || -f "$prompt_file" ]] || { echo "pj-orca.sh: 依頼文のファイルが無い: $prompt_file" >&2; exit 2; }
[[ -z "$resume" || -n "$dir" ]] || { echo "pj-orca.sh: --resume には --dir が要る" >&2; exit 2; }
[[ -n "$relpath" || -n "$resume" || -n "$focus" || -n "$cont" ]] || { echo "pj-orca.sh: <relpath>・--resume・--continue・--focus のどれかが要る" >&2; exit 2; }
[[ -z "$dir" ]] || dir="$(pj_posix "$dir")"
[[ -z "$prompt_file" ]] || prompt_file="$(pj_posix "$prompt_file")"
[[ -z "$focus" ]] || focus="$(pj_posix "$focus")"
available || { echo "pj-orca.sh: Orca に届かない（orca status）" >&2; exit 1; }

# 開けない理由を出して止める（終了コード 3）。依頼文は消さずに残す
stop() {
  echo "pj-orca.sh: $1" >&2
  [[ -n "$prompt_file" ]] && echo "pj-orca.sh: 依頼文は残した: $prompt_file" >&2
  exit 3
}

# 依頼文はシェルの文字列に埋め込まず、起動するシェルが読む（日本語・引用符の崩れを避ける）。
# 呼び出し側のファイルは起動後に消す約束なので、端末が読むための写しを別に作る
keep_prompt() {
  [[ -n "$prompt_file" ]] || return 0
  local keep
  keep="$(mktemp "${TMPDIR:-/tmp}/pj-orca-prompt-XXXXXX")"
  cp "$prompt_file" "$keep"
  printf '%s\n' "$keep"
}

# 専用アカウントの案件なら claude_env にそのフォルダを入れる。引けなければ、別のアカウントで黙って動かさずに止める
# （終了コード 3。依頼文は残す）。claude 以外（codex）には付けない
claude_env=""
resolve_claude_env() {  # <relpath>
  [[ "$agent" == "claude" ]] || return 0
  claude_env="$(pj_claude_home "$1")" && return 0
  claude_env=""
  echo "pj-orca.sh: $1 の専用アカウントのフォルダを引けない。開かずに止めた" >&2
  [[ -n "$prompt_file" ]] && echo "pj-orca.sh: 依頼文は残した: $prompt_file" >&2
  exit 3
}

# 端末で実行するコマンド。<dir> は cd する先（空なら端末の既定の場所）、残りは claude 等とその引数。
# Mac は zsh の1行、Windows は起動用の .ps1 を書いて、それを呼ぶ1行を返す
launch_line() {  # <dir> <program> [args...]
  local d="$1" prog="$2"; shift 2
  local keep; keep="$(keep_prompt)"
  if (( ! PJ_WIN )); then
    # 専用アカウントの案件（pj_claude_home）は、起動する claude だけに CLAUDE_CONFIG_DIR を付ける。Orca の claude 関数は、
    # 端末で自分で付けた CLAUDE_CONFIG_DIR を選択（selected-host）より優先する
    local envp=""; [[ "$prog" == claude && -n "$claude_env" ]] && envp="CLAUDE_CONFIG_DIR=$(printf %q "$claude_env") "
    local line="${d:+cd $(printf %q "$d") && }${envp}$prog"
    local a; for a in "$@"; do line+=" $(printf %q "$a")"; done
    [[ -n "$keep" ]] && line+="$(printf ' "$(cat %q; rm -f %q)"' "$keep" "$keep")"
    printf '%s\n' "$line"
    return 0
  fi
  psq() { local s="${1//\'/\'\'}"; printf "'%s'" "$s"; }
  local ps1; ps1="$(mktemp "${TMPDIR:-/tmp}/pj-orca-XXXXXX.ps1")"
  {
    printf '\xEF\xBB\xBF'
    printf 'Remove-Item -LiteralPath $PSCommandPath -ErrorAction SilentlyContinue\n'
    printf '%s\n' "$PJ_PS_CLEAN_ENV"
    [[ -n "$d" ]] && printf 'Set-Location -LiteralPath %s\n' "$(psq "$(pj_win "$d")")"
    local args="" a; for a in "$@"; do args+=" $(psq "$a")"; done
    if [[ -n "$keep" ]]; then
      local pf; pf="$(psq "$(pj_win "$keep")")"
      printf '$p = Get-Content -Raw -Encoding utf8 -LiteralPath %s\n' "$pf"
      printf 'Remove-Item -LiteralPath %s -ErrorAction SilentlyContinue\n' "$pf"
      printf '%s%s $p\n' "$prog" "$args"
    else
      printf '%s%s\n' "$prog" "$args"
    fi
  } > "$ps1"
  printf "& %s\n" "$(psq "$(pj_win "$ps1")")"
}

orca_json() { "$ORCA" "$@" --json 2>/dev/null; }

done_msg() {
  local note=""
  [[ -n "$prompt_file" ]] && { note="（依頼文を渡した）"; rm -f "$prompt_file"; }
  if (( PJ_WIN )); then
    # 動いている Orca.exe をもう一度起動すると、新しく立ち上がらずに今の窓が前に出る
    local app; app="$(pj_win "$(dirname "$ORCA")/../../Orca.exe")"
    cmd.exe //c start "" "$app" >/dev/null 2>&1 || true
  elif [[ -z "${SSH_CONNECTION:-}" ]]; then
    # ssh で呼ばれたときは前に出さない。相手の Mac の Orca は画面の無い常駐（orca serve）のことがあり、
    # そこで open -a Orca するとアプリが起動して同じプロファイルを取り合うおそれがある
    open -a Orca 2>/dev/null || true
  fi
  echo "$1$note" >&2
  exit 0
}

# Orca の JSON を読む小さな Python に前置きする、パスを比べる部品。引数は環境変数で渡す
# （日本語をコードに埋めない）。Windows では区切りと大文字・小文字を揃えて比べる
PY_PATH='import os, sys
sys.stdout.reconfigure(encoding="utf-8", newline="\n")
def norm(p): return os.path.normcase(os.path.realpath(p))
def under(child, parent):
    c, p = norm(child), norm(parent)
    return c == p or c.startswith(p.rstrip(os.sep) + os.sep)
'

# <dir> を含む作業場（本体を除く）で動いている claude の端末のハンドル。無ければ空
claude_terminal() {  # <dir> [<最後の依頼の文>]
  orca_json terminal list | FOCUS="$(pj_win "$1")" MATCH="${2:-}" ORCA="$ORCA" python3 -c "$PY_PATH"'
import json, subprocess, sys
d = os.environ["FOCUS"]
ts = [t for t in json.load(sys.stdin)["result"]["terminals"]
      if t.get("agentIdentity") == "claude" and t.get("connected") and under(d, t["worktreePath"])]
m = os.environ.get("MATCH", "").strip()[:40]
if len(ts) > 1 and m:
    ps = subprocess.run([os.environ["ORCA"], "worktree", "ps", "--json"], capture_output=True, text=True, encoding="utf-8").stdout
    keys = set()
    for w in json.loads(ps or "{}").get("result", {}).get("worktrees", []):
        for a in w.get("agents", []):
            if (a.get("prompt") or "").strip()[:40] == m:
                keys.add(a.get("paneKey"))
    ts = [t for t in ts if str(t.get("tabId")) + ":" + str(t.get("leafId")) in keys] or ts
ts.sort(key=lambda t: -(t.get("lastOutputAt") or 0))
print(ts[0]["handle"] if ts else "")
'
}

# <dir> を含む Orca の作業場（本体を除く）のパス。無ければ空
workspace_of() {  # <dir>
  orca_json worktree list | DIR="$(pj_win "$1")" python3 -c "$PY_PATH"'
import json, sys
d = os.environ["DIR"]
ws = [w["path"] for w in json.load(sys.stdin)["result"]["worktrees"]
      if not w.get("isMainWorktree") and under(d, w["path"])]
print(max(ws, key=len) if ws else "")
'
}

# ---- --continue: 案件の直近のセッションを探し、--focus か --resume にする ----
# claude -c と同じく、開いたフォルダ（作業場の中の同じ下位フォルダ）で最後に書かれた記録を選ぶ。作業場は
# 開くたびに別のフォルダになるので、今ある worktree に加えて、片付いた作業場の置き場（Orca の
# <置き場>/<表示名>/*、pj の .claude/worktrees/*）の下で同じ下位フォルダだったものも拾う
if [[ -n "$cont" ]]; then
  cont="${cont#/}"; cont="${cont%/}"
  resolve_claude_env "$cont"
  root="$(git -C "$PROJECTS/$cont" rev-parse --show-toplevel 2>/dev/null)" \
    || { echo "pj-orca.sh: git リポジトリではない: $PROJECTS/$cont" >&2; exit 1; }
  sub="$(git -C "$PROJECTS/$cont" rev-parse --show-prefix 2>/dev/null)"; sub="${sub%/}"
  # 記録を探す設定のフォルダ。専用アカウントの案件はそのフォルダだけ、ほかは pj_claude_cfgs の全部。
  # 記録は <設定>/projects、稼働中のセッションは <設定>/sessions にある
  if [[ -n "$claude_env" ]]; then cfgs="$claude_env"; else cfgs="$(pj_claude_cfgs)"; fi
  cfgs="$(while IFS= read -r p; do [[ -n "$p" ]] && pj_win "$p"; done <<< "$cfgs")"
  # 出すのは4行：セッション ID、その作業フォルダ、それを含む今ある作業場（無ければ空）、動いていればその pid（無ければ空）
  found="$(ROOT="$(pj_win "$root")" SUB="$sub" ORCA="$ORCA" CFGS="$cfgs" \
    LIVE="$(git -C "$root" worktree list --porcelain 2>/dev/null | sed -n 's/^worktree //p' | while IFS= read -r p; do pj_win "$p"; done)" \
    python3 -c "$PY_PATH"'
import glob, json, re, subprocess
E = os.environ
root, sub = norm(E["ROOT"]), os.path.normcase(os.path.normpath(E["SUB"])) if E["SUB"] else ""
def lines(k): return [l for l in E.get(k, "").splitlines() if l.strip()]
live = {norm(p) for p in lines("LIVE")} | {root}
parents = {norm(os.path.join(root, ".claude", "worktrees"))}
def orca(*a):
    out = subprocess.run([E["ORCA"], *a, "--json"], capture_output=True, text=True, encoding="utf-8").stdout
    return json.loads(out or "{}").get("result", {})
wts = []
try:
    repos = orca("repo", "list").get("repos", [])
    names = {r["id"]: {r.get("displayName"), os.path.basename(r["path"].rstrip("/"))} - {None} for r in repos}
    mine = set().union(*[names[r["id"]] for r in repos if norm(r["path"]) == root])
    wts = orca("worktree", "list").get("worktrees", [])
    for w in wts:
        p = os.path.dirname(os.path.normpath(w["path"]))
        if not w.get("isMainWorktree") and os.path.basename(p) in names.get(w.get("repoId"), ()):
            parents |= {norm(os.path.join(os.path.dirname(p), n)) for n in mine}
except Exception:
    pass
def ours(cwd):
    c = norm(cwd)
    if sub:
        if not c.endswith(os.sep + sub):
            return False
        c = c[:-len(sub) - 1]
    return c in live or os.path.dirname(c) in parents
cfgs = lines("CFGS")
sess = {os.path.join(c, "sessions") for c in cfgs}
def alive(pid):
    if os.name == "nt":  # Windows の os.kill(pid, 0) はプロセスを終わらせるので使わない
        out = subprocess.run(["tasklist", "/FI", "PID eq %d" % pid, "/NH", "/FO", "CSV"], capture_output=True, text=True).stdout
        return (chr(34) + str(pid) + chr(34)) in out
    try:
        os.kill(pid, 0)
    except PermissionError:
        return True
    except OSError:
        return False
    return True
def running(sid):
    for d in sess:
        for f in glob.glob(os.path.join(d, "*.json")):
            try:
                s = json.load(open(f, encoding="utf-8"))
            except Exception:
                continue
            if s.get("sessionId") == sid and isinstance(s.get("pid"), int) and alive(s["pid"]):
                return str(s["pid"])
    return ""
files, seen = [], set()
# 設定のフォルダどうしで projects を共有している（リンク）ことがあるので、実体で1回ずつ読む
for d in {norm(os.path.join(c, "projects")) for c in cfgs}:
    files += glob.glob(os.path.join(d, "*", "*.jsonl"))
files.sort(key=lambda f: os.path.getmtime(f), reverse=True)
key = chr(34) + "cwd" + chr(34)
for f in files:
    sid = os.path.basename(f)[:-6]
    if sid in seen or not re.fullmatch("[0-9a-f-]+", sid):
        continue
    seen.add(sid)
    cwd = None
    with open(f, encoding="utf-8", errors="replace") as fh:
        for i, line in enumerate(fh):
            if i > 200:
                break
            if key in line:
                try:
                    cwd = json.loads(line).get("cwd")
                except Exception:
                    continue
                if cwd:
                    break
    if cwd and ours(cwd):
        ws = [w["path"] for w in wts if not w.get("isMainWorktree") and os.path.isdir(cwd) and under(cwd, w["path"])]
        print(sid, cwd, max(ws, key=len) if ws else "", running(sid), sep=chr(10))
        break
')"
  [[ -n "$found" ]] || stop "$cont で続けるセッションの記録が無い。新しく開くなら -c を付けずに開く"
  { IFS= read -r sid; IFS= read -r scwd; IFS= read -r wt; IFS= read -r pid; } <<< "$found"
  scwd="$(pj_posix "$scwd")"
  # 動いているセッションを別の端末で再開すると、2つが同じ記録に書き込む。Orca の端末なら前に出し、
  # そうでなければ（Orca のチャット、Orca の外の窓）止める
  if [[ -d "$scwd" && -n "$(claude_terminal "$scwd")" ]]; then
    focus="$scwd"
  elif [[ -n "$pid" ]]; then
    stop "直近のセッション $sid はまだ動いている（pid $pid、$scwd）。その窓で続ける"
  else
    resume="$sid"
    # 作業場が残っていればそこで、片付いていれば新しい作業場の同じ下位フォルダで再開する（--resume の流れ）
    if [[ -n "$wt" ]]; then dir="$scwd"; else dir="$PROJECTS/$cont"; fi
  fi
fi

# ---- --focus: 動いている claude の端末を前に出す ----
if [[ -n "$focus" ]]; then
  handle="$(claude_terminal "$focus" "$match")"
  [[ -n "$handle" ]] || { echo "pj-orca.sh: $focus で動いている claude の端末が Orca に無い" >&2; exit 1; }
  "$ORCA" terminal switch --terminal "$handle" >/dev/null 2>&1 \
    || { echo "pj-orca.sh: 端末を前に出せなかった: $handle" >&2; exit 1; }
  if [[ -n "$prompt_file" ]]; then
    "$ORCA" terminal send --terminal "$handle" --text "$(cat "$prompt_file")" --enter >/dev/null 2>&1 \
      || { echo "pj-orca.sh: 端末は前に出したが、依頼文を送れなかった: $prompt_file" >&2; exit 0; }
  fi
  done_msg "→ 動いているセッションを Orca で前に出しました"
fi

# 作業場を新しく作り、パスを出す。登録していないリポジトリはその場で登録する
new_workspace() {  # <root> <name> [extra args...]
  local root; root="$(pj_win "$1")"; local name="$2"; shift 2
  if ! orca_json repo list | ROOT="$root" python3 -c "$PY_PATH"'
import json, sys
sys.exit(0 if any(norm(r["path"]) == norm(os.environ["ROOT"]) for r in json.load(sys.stdin)["result"]["repos"]) else 1)
'; then
    "$ORCA" repo add --path "$root" --json >/dev/null 2>&1 \
      || { echo "pj-orca.sh: Orca への登録に失敗した: $root" >&2; return 1; }
  fi
  orca_json worktree create --repo "path:$root" --name "$name" --no-parent --activate "$@" \
    | python3 -c "$PY_PATH"'
import json
print(json.load(sys.stdin)["result"]["worktree"]["path"])
'
}

run_in() {  # <worktree> <command> [端末の題名]
  local sh=()
  if (( PJ_WIN )); then
    if command -v pwsh.exe >/dev/null 2>&1; then sh=(--shell pwsh.exe); else sh=(--shell powershell.exe); fi
  fi
  "$ORCA" terminal create --worktree "path:$1" --title "${3:-claude}" ${sh[@]+"${sh[@]}"} --command "$2" --focus --json >/dev/null 2>&1 \
    || { echo "pj-orca.sh: 端末の起動に失敗した（作業場は残っている: $1）" >&2; return 1; }
}

resume_in() {
  local cmd=("$agent")
  case "$agent" in
    claude) cmd+=(--resume "$resume") ;;
    codex) cmd+=(resume "$resume") ;;
    agy) cmd+=(--conversation "$resume"); [[ -z "$prompt_file" ]] || cmd+=(-i) ;;
  esac
  run_in "$wt" "$(launch_line "$1" "${cmd[@]}")" "$agent"
}

# ---- --resume: 作業場の中で claude --resume ----
if [[ -n "$resume" ]]; then
  [[ "$resume" =~ ^[0-9a-f-]+$ ]] || { echo "pj-orca.sh: セッション ID の形ではない: $resume" >&2; exit 2; }
  # --continue は作業場を探し済み（空なら片付いている）
  [[ -n "$cont" ]] || wt="$(workspace_of "$dir")"
  if [[ -n "$wt" && -d "$dir" ]]; then
    # 作業場の中の dir は、元のリポジトリの位置に直して案件を決める
    top="$(git -C "$dir" rev-parse --path-format=absolute --git-common-dir 2>/dev/null)"
    sub="$(git -C "$dir" rev-parse --show-prefix 2>/dev/null)"; sub="${sub%/}"
    top="$(dirname "$top")"
    [[ "$top" == "$PROJECTS/"* ]] && resolve_claude_env "${top#"$PROJECTS"/}${sub:+/$sub}"
    resume_in "$dir" || exit 1
    done_msg "→ セッション $resume を Orca の作業場 $(basename "$(pj_posix "$wt")") で再開しました"
  fi
  [[ "$dir" == "$PROJECTS/"* ]] || { echo "pj-orca.sh: Orca の作業場でも ~/Projects の中でもない: $dir" >&2; exit 1; }
  relpath="${dir#"$PROJECTS"/}"
fi

relpath="${relpath#/}"; relpath="${relpath%/}"
d="$PROJECTS/$relpath"
resolve_claude_env "$relpath"
root="$(git -C "$d" rev-parse --show-toplevel 2>/dev/null)" || { echo "pj-orca.sh: git リポジトリではない: $d" >&2; exit 1; }
sub="$(git -C "$d" rev-parse --show-prefix 2>/dev/null)"; sub="${sub%/}"
name="$(basename "$relpath")-$(date +%m%d-%H%M%S)"

# ---- 作業場の基点 ----
# Orca の既定の基点は origin の既定ブランチ（作る前に Orca が fetch する）。ローカルの既定
# ブランチにしか無いコミットは作業場に入らず、それが作った下位フォルダへ cd できずに起動が
# 失敗していた。ローカルと origin のどちらが他方を含むかで、何も失わない側を選ぶ。分岐して
# いれば origin を基点にし、下位フォルダの中だけに触れるローカルのコミットを載せる。判定は
# ローカルの参照だけで行い、fetch はしない（pj-worktree.sh と同じく速度のため）。何を失うかの
# 整理は README「Orca で開く」
base_args=() picks=() base_ref="" base_note="" def="" gap="" blocked=""
plan_base() {
  local l r c f
  def="$(git -C "$root" symbolic-ref --quiet --short refs/remotes/origin/HEAD 2>/dev/null)"
  def="${def#origin/}"; [[ -n "$def" ]] || def=main
  l="$(git -C "$root" rev-parse -q --verify "refs/heads/$def^{commit}")" || return 0
  r="$(git -C "$root" rev-parse -q --verify "refs/remotes/origin/$def^{commit}")" || return 0
  base_ref="origin/$def"
  [[ "$l" != "$r" ]] || return 0
  read -r c f < <(git -C "$root" rev-list --left-right --count "$r...$l")
  if (( f && c )); then gap="ローカルの $def は origin より $f 件進み、$c 件遅れている"
  elif (( f )); then gap="ローカルの $def は origin より $f 件進んでいる"
  else gap="ローカルの $def は origin より $c 件遅れている"
  fi
  if git -C "$root" merge-base --is-ancestor "$r" "$l"; then
    base_args=(--base-branch "$def"); base_ref="$def"
    base_note="（origin に無いコミットが $f 件あるので、ローカルの $def を基点にした）"
    return 0
  fi
  git -C "$root" merge-base --is-ancestor "$l" "$r" && return 0
  base_note="（${gap}。origin を基点にした）"
  [[ -n "$sub" ]] || return 0
  # 載せるのは origin に同じ変更が無いもの（--cherry-pick）。下位フォルダの外にも触れるものが
  # 1件でもあれば載せない。一部だけを載せると壊れ、外の変更を載せるとこの作業場から push される
  picks=($(git -C "$root" rev-list --reverse --no-merges --cherry-pick --right-only "$r...$l" -- "$sub"))
  for c in ${picks[@]+"${picks[@]}"}; do
    while read -r f; do
      [[ "$f" == "$sub/"* ]] || { picks=(); blocked=1; return 0; }
    done < <(git -C "$root" diff-tree --no-commit-id --name-only -r "$c")
  done
}
plan_base

if [[ -n "$sub" && -n "$base_ref" ]] && (( ${#picks[@]} == 0 )) \
   && ! git -C "$root" cat-file -e "$base_ref:$sub" 2>/dev/null; then
  if git -C "$root" cat-file -e "$def:$sub" 2>/dev/null; then
    [[ -n "$blocked" ]] \
      || stop "$sub は origin/$def で移動か削除をされている（${gap}）。$root の同期を直してから開く"
    stop "$sub は $base_ref に無く、ローカルの $def にしか無い（${gap}）。$def のコミットが $sub の外にも触れているので、作業場へ載せられない。$root の同期を直してから開く"
  fi
  stop "$sub は $def にも origin/$def にも無い（未コミットか、別のブランチにだけある）。コミットしてから開く"
fi

# 作業場を作り、載せるコミットを載せ、下位フォルダがあることを確かめる。無ければ作業場を消して止める
open_workspace() {
  wt="$(new_workspace "$root" "$name" ${base_args[@]+"${base_args[@]}"})" && [[ -n "$wt" ]] \
    || { echo "pj-orca.sh: 作業場の作成に失敗した" >&2; exit 1; }
  if (( ${#picks[@]} )); then
    # 作りたての作業場は Orca も git を読みに来るので、衝突ではない失敗（index.lock 等）は1回やり直す
    local try conflict=""
    base_note="（${gap}。$sub に触れるローカルのコミット ${#picks[@]} 件は、作業場に載せられなかった）"
    for try in 1 2; do
      if git -C "$wt" cherry-pick -x "${picks[@]}" >/dev/null 2>&1; then
        base_note="（${gap}。$sub に触れるローカルのコミット ${#picks[@]} 件を作業場に載せた）"
        break
      fi
      git -C "$wt" rev-parse -q --verify CHERRY_PICK_HEAD >/dev/null 2>&1 && conflict=1
      git -C "$wt" cherry-pick --abort >/dev/null 2>&1
      [[ -z "$conflict" ]] || { base_note="（${gap}。$sub に触れるローカルのコミット ${#picks[@]} 件は、衝突したので作業場に載せていない）"; break; }
      sleep 1
    done
  fi
  [[ -z "$sub" || -d "$(pj_posix "$wt")/$sub" ]] && return 0
  "$ORCA" worktree rm --worktree "path:$wt" --delete-branch --json >/dev/null 2>&1
  stop "作業場に $sub が無い（基点 ${base_ref:-既定}${base_note}）。作った作業場は消した。$root の同期を確かめてから開く"
}

if [[ -n "$resume" ]]; then
  open_workspace
  resume_in "${sub:+$(pj_posix "$wt")/$sub}" || exit 1
  done_msg "→ セッション $resume を Orca の新しい作業場 $name で再開しました$base_note"
fi

if [[ -n "$request" ]]; then
  prompt_file="$(python3 "$SCRIPT_DIR/pj-router.py" request "$request" "$relpath" ${prompt_file:+--body-file "$prompt_file"} --file)"
fi

# 専用アカウントの案件は、Orca の agent 起動（選択に従う）ではなく端末の起動に CLAUDE_CONFIG_DIR を付ける
if [[ -z "$sub" && -z "$claude_env" && "$agent" != agy ]] && (( ! PJ_WIN )); then
  args=(--agent "$agent" --surface terminal)
  [[ -n "$model" ]] && args+=(--model "$model")
  [[ -n "$effort" ]] && args+=(--effort "$effort")
  [[ -n "$prompt_file" ]] && args+=(--prompt "$(cat "$prompt_file")")
  new_workspace "$root" "$name" ${base_args[@]+"${base_args[@]}"} "${args[@]}" >/dev/null || { echo "pj-orca.sh: 作業場の作成に失敗した" >&2; exit 1; }
else
  open_workspace
  agent_args=()
  [[ "$agent" == agy && -n "$prompt_file" ]] && agent_args+=(-i)
  [[ -n "$model" ]] && agent_args+=(-m "$model")
  [[ -n "$effort" ]] && agent_args+=(-c "model_reasoning_effort=$effort")
  run_in "$wt" "$(launch_line "$(pj_posix "$wt")${sub:+/$sub}" "$agent" ${agent_args[@]+"${agent_args[@]}"})" "$agent" || exit 1
fi
done_msg "→ $relpath を Orca の作業場 $name で起動しました${model:+（$agent $model${effort:+/$effort}）}$base_note"
