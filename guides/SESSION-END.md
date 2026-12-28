# セッション終了ルーチン

「セッションを終わります」「終えます」「終了します」等の発言を検知したら、以下を**確認なしに順番に実行**する。Claude Code から実行しても Codex から実行しても手順は同じで、違うのは Step 2 のトランスクリプト取得と Step 6 だけ（該当箇所に分岐を書いてある）。

**cwd が worktree の中（`.claude/worktrees/<名前>/` 配下、または Orca の作業場 `~/orca/workspaces/<リポジトリ>/<名前>/` 配下）なら、末尾の「worktree セッション」を読み、該当 Step を上書きする。**

**`~/.claude/SESSION-END-local.md` があれば併せて読み、そこで指定された追加ステップ・上書きを指示された位置に挿入して実行する**（無ければスキップ）。個人・組織に固有の手順はそちらにある。

## Step 1: テンポラリファイルの自動整理

> ポリシー詳細: `~/.claude/conventions/session-end-auto-file-move.md`

- セッション中に `~/Desktop/` または `~/Downloads/` 内のファイルを**参照した場合のみ**実行（参照なければスキップ）
- 参照したファイルを**確認なし**で `<作業プロジェクト>/attachments/YYYYMMDD/` に `mv`。作業プロジェクトは本体（作業場の元になった clone）の中で、worktree（Orca の作業場など）の中には置かない。worktree の中の git 管理外のファイルは統合されず、作業場を消すと一緒に消える。本体の位置は `$(dirname "$(git rev-parse --path-format=absolute --git-common-dir)")/$(git rev-parse --show-prefix)` で求める。同名のファイルがあれば中身を比べ、違えば別名にして上書きしない
- 移動後、移動元の親フォルダが空になった場合は削除（`~/Desktop/` と `~/Downloads/` 本体は削除しない）
- 移動したファイル一覧を作業ログ（Step 2）に記録する
- 生ファイル（HEIC等）は `.gitignore` 対象なのでgit管理外でよい
- `docs/` は作成ドキュメントの置き場なので、生ファイルの移動先には使わない

## Step 2: 作業ログの作成・更新
- 日付付きファイル `docs/work-logs/YYYYMMDD-work-log.md` に当日の作業内容をまとめる。既存の当日ログがあれば追記、なければ新規作成
- **【必須・recency bias 対策】ログは「現在の文脈の記憶」からではなく、必ず当セッションの全トランスクリプト(JSONL)から作業トレースを抽出して再構成する。** `/compact` 後はセッション前半が要約で圧縮され記憶が後半に偏るため、記憶だけで書くと前半作業が欠落する。次のコマンドで全期間の成果物・調査・意思決定を抽出してから書く：
  Claude Code から実行している場合：
  ```bash
  # ディレクトリ名は英数字以外がすべて `-` になる（`/`・`.`・`_`・日本語も）。`.` を
  # 落とすと worktree セッション（パスに `/.claude/` を含む）で必ず空振りする。
  # Windows の Git Bash は `pwd` が `/c/Users/...` を返すが、ディレクトリ名は
  # `C:/Users/...` の形から作られる（`C--Users-...`）ので、`pwd -W` を先に試す。
  # Mac・Linux では `pwd -W` が失敗して `pwd` に落ちる
  TX=$(ls -t ~/.claude/projects/"$( (pwd -W 2>/dev/null || pwd) | sed 's#[^A-Za-z0-9]#-#g')"/*.jsonl 2>/dev/null | head -1)
  [ -n "$TX" ] || echo "トランスクリプトが見つからない — ディレクトリ名の変換を疑う" >&2
  jq -r 'select(.type=="assistant").message.content[]?|select(.type=="tool_use" and (.name=="Write" or .name=="Edit"))|.name+"  "+.input.file_path' "$TX" | sort -u      # 作成/編集ファイル
  jq -r 'select(.type=="assistant").message.content[]?|select(.type=="tool_use" and .name=="Bash")|.input.description' "$TX" | sort -u                                     # Bash 経由の作業
  jq -r 'select(.type=="assistant").message.content[]?|select(.type=="tool_use" and (.name=="WebSearch" or .name=="WebFetch"))|(.input.query // .input.url)' "$TX"      # 調査
  jq -r 'select(.type=="assistant").message.content[]?|select(.type=="tool_use" and .name=="AskUserQuestion")|.input.questions[]?.header' "$TX"                            # 意思決定
  ```
  Codex から実行している場合（セッション記録は `~/.codex/sessions/YYYY/MM/DD/rollout-*.jsonl`。起動時の cwd が `session_meta` に入るので、現在のディレクトリに一致する最新の記録を選ぶ）：
  ```bash
  TX=$(for f in $(ls -t ~/.codex/sessions/*/*/*/rollout-*.jsonl 2>/dev/null); do
         jq -e --arg cwd "$PWD" 'select(.type=="session_meta" and .payload.cwd==$cwd)' "$f" >/dev/null 2>&1 && { echo "$f"; break; }
       done)
  [ -n "$TX" ] || echo "トランスクリプトが見つからない — cwd が session_meta.payload.cwd と一致しない" >&2
  jq -r 'select(.type=="response_item" and .payload.type=="custom_tool_call")|.payload.input' "$TX"                                    # exec 経由の作業。ファイルの作成・編集もシェル経由なのでここに出る
  jq -r 'select(.type=="response_item" and .payload.type=="function_call")|.payload.name+"  "+(.payload.arguments|tostring|.[0:200])' "$TX"   # exec 以外のツール呼び出し（apply_patch・web 検索等）
  jq -r 'select(.type=="response_item" and .payload.type=="message" and .payload.role=="user")|.payload.content[]?.text? // empty' "$TX" | head -c 4000   # ユーザーの指示（意思決定の手がかり）
  ```
  **`Write`・`Edit` の行だけでは足りない。** `sed -i`・スクリプト実行・`git mv`・インストーラなど Bash 経由の書き換えはファイルパスとして現れないため、Bash 行（`description`）を併せて読む。コマンド文字列そのものはリダイレクトや `2>/dev/null` を拾ってノイズになるので、`description` を使う。
  抽出結果を**作業ストリーム単位**でまとめ、セッション全期間を網羅する。**書き終えたら `git status --porcelain` と `git log --stat -3` で実際の変更と突き合わせ、ログに挙げた成果物と食い違わないか確認する**（JSONL 側は「やろうとしたこと」、git 側は「実際に残ったもの」で、失敗・巻き戻しがあると両者はずれる）。
- 内容: 概要・決定事項・**当セッションで作成/更新したファイル**・次回アクション
- **参照のみのファイルは原則ログに列挙しない**（決定の根拠として必要な場合は本文中で引用するに留める）

### Step 2b: アクションアイテムの専用ファイル化
- **規約**：積み残し（next action）は narrative ドキュメントに埋め込まず、専用ファイルに切り出して管理する。元の記載は専用ファイルへの**参照だけ**残し、各 `AGENTS.md` から参照させる。配置・命名と導入判定の正本は `~/.claude/conventions/action-items-convention.md`。
- **セッション末の動作**：当セッションで新たなアクションアイテムが生じた／既存が narrative に埋め込まれたままの場合、規約の判定基準に照らして**確認なしに自動で**、専用ファイルを作成/更新し元を参照化する（判定が「作らない」なら work-log の次回アクションに残して終える）。帰属先サブプロジェクト・トピックが自明でないときだけユーザーに確認する。
- 完了済みは `[x]`、不要は削除。
- **`[x]` を付け終えたら、完了項目を隣の `action-items-archive.md` へ退避する**（未完了だけを残して見通しを保つ）。退避の手順・仕様は `~/.claude/conventions/action-items-convention.md` の「完了項目のアーカイブ」が正本。

## Step 3: 整合性確認
- プロジェクト内の関連ファイル間で寸法・数値・方針が一致しているか確認
- 作業がプロジェクト外（llm-wiki、他プロジェクト）に影響する場合はそちらも確認

## Step 4: llm-wiki 更新
- `~/.claude/LLM-WIKI.md`「セッション終了時」を行う（関与・言及した各 entity への反映と、索引・点検の2本の実行）。人物は PERSON-PROTOCOL の R3・R4（書き方は schema「ページの更新」）に従う

### Step 4b: 枠組みの蓄積の更新
- **規約**：工程ごとに手順・機械検査・蓄積の3点セットを持つ枠組み（臨床試験の立案・構築・固定・解析・納品など）は、工程を1回通すたびに欠陥を型として返すことで育つ。返さなければ、次に同じ箇所で止まる。
- **セッション末の動作**：当セッションで枠組みの工程を回した場合、その工程で見つかった欠陥を該当する欠陥事例のファイルへ**確認なしに型として追記する**。欠陥とは、人の判断待ちで止まった原因・機械検査をすり抜けた誤り・規定の隙間の3つを指す。止まった点は、止まった原因と、事前に何を決めておけば止まらなかったかを併記する（この併記が次回の立案時レビューの項目になる）。
- **置き場の一覧・書き方・昇格の判定は枠組みリポジトリの `findings/README.md` が正本。** 追記の前にそれを読み、判定もそこに従う。ここには写さない。枠組みリポジトリの所在は作業中プロジェクトの `AGENTS.md`・`README.md` が示す。
- **参照先の `findings/README.md` に辿り着けないプロジェクトではスキップする。** 枠組みを持たない作業で、この段を理由に新しい蓄積ファイルを起こさない。
- Step 4（llm-wiki）との使い分けは、他分野にも効く概念は llm-wiki、工程の手順・規則・欠陥の型は枠組みの蓄積。**同じ事実を両方に書かない**。

## Step 5: git commit & push
- 変更ファイルをステージング → コミット → push
- **「コミットしますか？」と聞かない**。セッション終了時は必ず commit & push する
- **cwd のリポジトリだけを見ない。** セッション中に Write・Edit・Bash で書いた先が別のリポジトリ（別プロジェクトの案件フォルダなど）にあれば、そのリポジトリも commit & push する。cwd の `git status` は他のリポジトリの未コミットを映さない。2026-11-11、jaspehr のセッションが `presentation` リポジトリへ岡田先生向けデッキを書いたが、終了の手順が cwd の jaspehr しか見ず、デッキは未追跡のまま残った。次のコマンドで、当セッションが触れた全リポジトリの未コミット・未 push を洗い出す（出力が空でなければ、すべて片付けてから終える）

  ```bash
  TX=$(ls -t ~/.claude/projects/"$( (pwd -W 2>/dev/null || pwd) | sed 's#[^A-Za-z0-9]#-#g')"/*.jsonl 2>/dev/null | head -1)
  { pwd; jq -r 'select(.type=="assistant").message.content[]?|select(.type=="tool_use" and (.name=="Write" or .name=="Edit"))|.input.file_path' "$TX"; } | sort -u | while read -r f; do
    d=$(dirname "$f"); while [ ! -d "$d" ] && [ "$d" != / ]; do d=$(dirname "$d"); done
    git -C "$d" rev-parse --show-toplevel 2>/dev/null
  done | sort -u | while read -r r; do
    git -C "$r" fetch -q 2>/dev/null
    echo "== $r"; git -C "$r" status -sb | grep -E '^(\?\?| M|M |A |D |##.*(ahead|behind))'
  done
  ```
- **終了を宣言した後に作業が続いたら、続けた分も終了の手順を最初からやり直す。** 一度「終了」を実行した同じセッションを resume して作業を足した場合、前回の終了は続きの分を覆わない（上の岡田デッキは、11/9 に終了した会話を 11/11 に再開して作った）。再開したセッションの最後には、改めて Step 5 までを実行する
- コミットメッセージは変更内容を端的に示す（例: `Add taro sprouting plan and 2026-05-09 work log`）

## Step 6: ユーザーへの操作依頼
- Codex から実行している場合はこの Step を省く（`/rename` は Claude Code の機能）。決めた名前だけを本文で示して終える
- セッション内容を表す短い名前（kebab-case、例: `plant-taro-sprouting-plan`, `gas-member-sync-setup`）を決め、`/rename <名前>` の形でクリップボードに入れる（そのまま貼り付けて実行できるように）。入れ方は `~/.claude/conventions/copy-paste-output-format.md`「クリップボードへの入れ方」に従う
- ユーザーへは**決めた名前を省略せず全文で示す**。`/rename ...` のように省略しない——クリップボードは貼り付け前に他のコピー操作で上書きされ得るため、省略形だと何を貼るべきだったか復元できなくなる（規約: `~/.claude/conventions/copy-paste-output-format.md`「クリップボードに入れた内容は本文にも省略せずそのまま書く」）。以下の形で伝える：
```
`/rename plant-taro-sprouting-plan` をクリップボードからそのまま貼り付けて実行してください
```
（`plant-taro-sprouting-plan` は例。実際に決めた名前をそのまま入れる）

## worktree セッション

cwd が `.claude/worktrees/<名前>/` 配下（pj が本体の埋まっているときに作ったもの）か、`~/orca/workspaces/<リポジトリ>/<名前>/` 配下（Orca の作業場）のとき、次の Step を上書きする。設計は `~/.claude/skills/pj/SKILL.md`「worktree」。

- Step 2（作業ログ）：`docs/work-logs/YYYYMMDD-work-log-<名前>.md` に書く。並行して走る別セッションが同じ日付のログを書くため、同名だと統合時に必ず衝突する。冒頭に「この worktree で何をしたか」を1行書き、同日の他セッションのログとは独立して読めるようにする
- Step 5（git commit & push）：commit までは通常どおり。push は自分で打たず、次を実行する。rebase と push を行い、pj の worktree はブランチと一緒に片付ける（Orca の作業場は応答の後に閉じる。下記）。git 管理外の原本が worktree に残っていれば名前を出すので、本体の同じ位置へ移す。未コミットが残っていれば中断するので、先に commit を済ませる。衝突したら worktree の中で解決して再実行する（`--dry-run` で何が起きるか先に見られる）

  ```bash
  bash ~/.claude/skills/pj/scripts/wt-finish.sh
  ```

- 「終了の宣言の記録が無い」と出たら、本人の宣言を確かめる。別の言い方で認めていれば`--declared "<発言の原文>"`を付けて再実行し、宣言が無ければ作業場を残す（`~/.claude/conventions/session-lifecycle.md`）
- 他の Step は通常どおり

Orca の作業場は、`wt-finish.sh` が終了の印を置き、その応答を終えた直後に Stop のフックが閉じて消す（設計は `~/.claude/skills/pj/README.md`「4. Orca で開く」）。片付けが保留なら、残した理由と該当ファイルを伝える。保留がなければ、Step 6の後に、操作は不要で、続けるならすぐに何か打てば閉じないことを伝える。Mac の pj の worktree はその場で消えるので、そのウィンドウは閉じてよい。Windows の pj の worktree は、その claude が終わった後に裏で消える（同 README「9. Windows」）。それ以外では claude を終えてよいことを伝える
