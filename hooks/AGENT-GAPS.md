# エージェントごとのフックの違い

作成日：2026-12-12
改訂日：2026-12-12

## 1. この文書の使い方

### 1.1. 扱う範囲

Claude Code 用に書いたフックのスクリプトを、Codex CLI と Antigravity CLI（`agy`）でも同じに動かす入口 `agent-hook.py`（仕組みは [README.md](README.md)「複数のエージェントでのフック」）について、次の2つを1か所にまとめる。

- 揃わない点（2章）：エージェント側の機能の差で、Claude Code と同じ動きにならないところと、入口での扱い
- 入口が前提にしている各エージェントの仕様（3章）：版が上がって変わると、入口が黙って働かなくなるところ

各項目に確かめた版を書いた。エージェントの版が上がったら、3章を4章の方法で測り直し、変わったところを直して5章に記録する。項目の番号（C1・A1 など）は、ほかの文書やコミットから参照するときに使う。

### 1.2. 確かめた版

- Claude Code 2.1.332
- Codex CLI 0.177.1（文書は [Codex の hooks の文書](https://learn.chatgpt.com/docs/hooks)、2026-12-12 に読んだ）
- Antigravity CLI（`agy`）1.5.29（文書は同梱の `~/.gemini/antigravity-cli/builtin/skills/agy-customizations/docs/hooks.md`）
- いずれも macOS（musashi2）、2026-12-12

## 2. 揃わない点

### 2.1. Codex CLI

C1 確認（ask）を扱えない

- 違い：PreToolUse の `permissionDecision: "ask"` を扱えず、フックの失敗として記録したうえでツールを実行してしまう
- 入口での扱い：`ask` を `deny` に読み替え、理由に「Codex は確認の画面を出せないため止めた。実行するならユーザーが自分で行う」を足す
- 影響：送信の検査は、Claude Code では「確認」、Codex では「止める」になる。送ると決めたら人が自分で実行する
- 版が上がったら：文書の PreToolUse の「Unsupported」に `ask` が残っているかを見る。外れたら `deny` への読み替えをやめる

C2 Codex の外で動くツールはフックを通らない

- 違い：`WebSearch` のように Codex のサーバー側で動くツールは、PreToolUse・PostToolUse の対象にならない
- 入口での扱い：無し（扱えない）
- 影響：Web の検索や取得を検査で止めることはできない。今の検査は Web の操作を対象にしていないので、実害は無い

C3 ファイルの編集が apply_patch の1つのツールで来る

- 違い：ファイルの作成・編集は `apply_patch` で、`tool_input.command` にパッチの文字列が入る。Claude Code の `Write`・`Edit` と `file_path` の形ではない
- 入口での扱い：パッチの `*** Add File:` を `Write`（`file_path`・`content`）、`*** Update File:` を `Edit`（`file_path`・`old_string`・`new_string`）に分け、ファイルごとにスクリプトを呼ぶ。`*** Move to:` は移動先のパスに替え、`*** Delete File:` は呼ばない。相対パスは `cwd` からのパスにする
- 影響：行の位置（`@@`）は見ないので、`old_string`・`new_string` は変更の行を寄せ集めたものになる。今のスクリプトは `file_path` を読んでファイルの中身を見るだけなので、実害は無い。シェルのリダイレクトで書いたファイルは、Claude Code の Bash と同じく拾えない
- 確かめたこと：`apply_patch` で `# 計画（案）` の md を作らせると、見出しの検査の指摘が Codex に届いた（12/12）
- 版が上がったら：パッチの書式（`*** Begin Patch` などの行の名前）と、`tool_input` の中のキーの名前（`command`）を見る

C4 応答の終わりのフックに依頼の文が来ない

- 違い：Stop の入力に `last_assistant_message` はあるが、その回の依頼の文は無い。transcript は形が Claude Code と違う
- 入口での扱い：UserPromptSubmit で依頼の文を控え（C5 の控え）、Stop のときに transcript として渡す
- 影響：言語の検査の「英語で答えるよう頼まれた回は除く」が、Claude Code と同じに効く（12/12 に模擬の入力で確かめた）

C5 エージェントの transcript を渡さない

- 違い：Codex の `transcript_path` は形が決まっておらず（文書に「format not stable」）、Claude Code の transcript とは違う
- 入口での扱い：エージェントの transcript は渡さず、依頼の文・`Write` と `Edit` で書いたファイル・最後の応答を、Claude Code の transcript と同じ形の控え（`~/.cache/agent-hook/transcripts/`、本人だけが読める、1本あたり最新の400行）に書き足し、それを `transcript_path` として渡す
- 影響：transcript を読むスクリプトのうち、控えに無いもの（ツールの結果の本文、思考など）を読むものは、Claude Code と同じには動かない。今のスクリプトが読むのは依頼の文・応答の文・書いたファイルだけ
- 版が上がったら：スクリプトが transcript から読むものを増やしたら、控えにも足す

C6 起動時に渡す文脈の大きさに上限がある

- 違い：SessionStart の `additionalContext` は、既定で約2,500 トークンを超えると、頭と尻尾だけを残して中ほどが省かれる（全文は一時フォルダに保存される）。登録の `additionalContextLimit` で上限を変えられ、0 にすると省かない
- 入口での扱い：登録（`codex-system-hooks.json`）の SessionStart に `additionalContextLimit: 16000` を付けた。PERSON-PROTOCOL（約9KB）と起動時の点検の出力が省かれずに入る
- 確かめたこと：`codex exec` に、起動時に渡した PERSON-PROTOCOL の見出しと R2-K の趣旨を答えさせた（12/12）
- 版が上がったら：`additionalContextLimit` の名前と、既定の上限を見る。起動時に渡すものが増えて16000トークンを超えたら上げる

C7 ユーザーの層のフックは信頼の手続きが要る

- 違い：`~/.codex/hooks.json`（ユーザーの層）のフックは、Codex の `/hooks` で人が1件ずつ信頼するまで動かず、`codex exec` では黙って飛ばされる。システムの層（`/etc/codex/hooks.json`）は管理されたものとして扱われ、手続き無しに動き、無効にもできない
- 入口での扱い：システムの層に置く。置くには管理者権限が要り、端末ごとに1回行う
- 影響：配布先（CRPC のメンバーなど）では、各自が管理者権限で置き換える必要がある。置き換えていない端末では、以前の `codex-guard.py` の登録が残り、PreToolUse の検査だけが動く
- 版が上がったら：システムの層のファイルの場所と、単独の `hooks.json` が読まれる条件（同じ場所に `config.toml` が無いこと）を見る

C8 同じイベントの複数のフックは同時に走る

- 違い：同じイベントに当たるフックは、ファイルをまたいで同時に起動される。Orca が `~/.codex/hooks.json` に書く状態の表示のフックと、入口は順不同で走る
- 入口での扱い：入口の中ではスクリプトを順に呼ぶ（PreToolUse は最初の拒否で打ち切る）
- 影響：Orca の状態の表示と検査の順序に依存する処理は作らない

C9 失敗したツールの後のイベントが分かれていない

- 違い：Claude Code には PostToolUseFailure があるが、Codex は失敗したシェルの後にも PostToolUse を呼ぶ
- 入口での扱い：PostToolUse のときに、PostToolUseFailure を宣言したスクリプトも呼ぶ

C10 応答の終わりのフックの「知らせ」は画面の警告になる

- 違い：Stop の `systemMessage` は画面に警告として出る。Claude Code と同じく、モデルには渡らない
- 入口での扱い：そのまま渡す
- 確かめたこと：未コミットの知らせが Codex の Stop で返された（12/12）

### 2.2. Antigravity CLI

コマンド名は `agy`。

A1 何も言わないときに `{}` を返すと拒否になる

- 違い：PreToolUse で `{}`（`decision` の無い JSON）を返すと、ツールの呼び出しが「pre-tool hook に拒否された」として止まる。同梱の文書は「失敗したフックは通す」と書いているが、実際は止まった。何も出力しなければ通る（Orca の `agy` 用のフックも PreToolUse では何も出力しない）
- 入口での扱い：PreToolUse で言うことが無いときは何も出力しない。`allow` は返さない（`agy` 自身の許可の仕組みを飛ばさないため）
- 版が上がったら：作業場の `.agents/hooks.json` に `{}` を返すフックを置き、ファイルの作成が止まるかを見る（4.2）

A2 発言の時点のイベントが無い

- 違い：UserPromptSubmit に当たるイベントが無い。PreInvocation はモデルを呼ぶたびに来て、ターンの最初が `invocationNum` 0。依頼の文は `lastUserInput` に入る
- 入口での扱い：`invocationNum` が 0 の PreInvocation を UserPromptSubmit に当て、`lastUserInput` を `prompt` にする。止めるときは `errorMessage` と `terminationBehavior: "terminate"` を返す
- 確かめたこと：終了の印を外すフックが `agy` で動いた（12/12）

A3 ツールの後に意見を添える手段が無い

- 違い：PostToolUse の出力は `overwriteResult`（ツールの結果を置き換える）だけで、結果に意見を添えたり、モデルに知らせたりする項目が無い
- 入口での扱い：知らせたいこと（見出しの検査の指摘など）を会話ごとのファイル（`artifactDirectoryPath/scratch/.agent-hook-pending.json`）に置き、次の PreInvocation でシステムメッセージとして渡す。PreInvocation はツールの結果を受けてモデルを呼び直す前に毎回来るので、同じターンの中で遅れずに届く
- 影響：Claude Code ではツールの結果として届くものが、`agy` では別のシステムメッセージとして届く
- 確かめたこと：見出しの検査の指摘が `agy` に届き、`agy` が指摘の中身を報告した（12/12）

A4 応答の終わりに、止めずに知らせる手段が無い

- 違い：Stop の出力は `decision` と `reason` だけで、`continue` にすると続きの処理を強いる。Claude Code の `systemMessage` のように、人の画面にだけ出す手段が無い
- 入口での扱い：止める（`decision: "block"`）ものは `continue` にし、`reason` を渡す。知らせ（`systemMessage`）は A3 と同じファイルに置き、次のターンの最初のモデルの呼び出しの前に渡す
- 影響：未コミットの知らせは、人の画面ではなく、次のターンでモデルに届く。`-p` の1回きりの実行では届かない
- 試していない手：PostInvocation の `injectSteps` の `systemMessage` に `metadata.user_markdown` を付けると、人にだけ見せられると文書にある。最後の応答の後にも PostInvocation が来るなら、人の画面に出せる

A5 応答の終わりに最後の応答の本文が来ない

- 違い：Stop の入力に最後の応答の本文が無い
- 入口での扱い：`transcriptPath` の jsonl を後ろから読み、`type` が `PLANNER_RESPONSE` で `content` のある記録を最後の応答とする
- 影響：transcript の形は文書の上で「製品ごとに違う」とされ、版で変わり得る
- 確かめたこと：英語で答えた `agy` に、言語の検査が日本語での出し直しを求め、`agy` が日本語で答え直した（12/12）
- 版が上がったら：transcript の最後の記録の `type` と本文の項目を見る

A6 会話の要約のイベントが無い

- 違い：Claude Code の SessionStart の `compact`（要約の後）に当たるイベントが無い
- 入口での扱い：無し
- 影響：言語の検査の「要約の後に規則を読み直させる」部分は `agy` では動かない

A7 ツールの名前と引数が違う

- 違い：シェルは `run_command`（`CommandLine`）、新しいファイルは `write_file`（`Path`・`Content`・`Overwrite`）、編集は `edit_file`（`Path`・`Target`・`Replacement`）。入力のキーは camelCase
- 入口での扱い：それぞれ `Bash`（`command`）、`Write`（`file_path`・`content`）、`Edit`（`file_path`・`old_string`・`new_string`）に読み替える。ほかのツールは名前も引数もそのまま渡す（宣言の matcher に当たらないので呼ばれない）
- MCP：`agy` は MCP のツールを1つのツール `call_mcp_tool`（`ServerName`・`ToolName`・`Arguments`）で呼ぶ（1.5.29、12/12 に予定表の一覧を呼ばせて測った）。入口で `mcp__<ServerName>__<ToolName>` と `Arguments` に読み替える。メールの下書きの検査2本と、送信の検査の予約送信が `agy` でも効く（模擬の入力と自己点検で確かめた）
- 版が上がったら：4.2 の方法で、シェル・作成・編集のツールの名前と引数を採り直す

A8 出力の形を厳しく読む

- 違い：出力は protojson として厳しく読まれ、知らない項目があると出力全体が無効になる（例：PreInvocation に `additionalContext` を入れる）
- 入口での扱い：イベントごとに文書のとおりの項目だけを返す

A9 フックの完了を待ってから進む

- 違い：フックは同期で走り、終わるまでエージェントが待つ。既定の時間切れは30秒
- 入口での扱い：登録の時間切れを60秒にした。入口は宣言の合うスクリプトだけを呼ぶ
- 影響：フックを増やすと、ツールの呼び出しのたびの待ちが延びる。広げたら測る

A10 同じファイルにほかの仕組みも書く

- 違い：`~/.gemini/config/hooks.json` は名前ごとのフックの集まりで、Orca が `orca-status` の名前で書く。作業場の `.agents/hooks.json` も読まれる
- 入口での扱い：`install.py` は `claude-toolkit` の名前の項目だけを書き換える

A11 Windows では cmd でコマンドを実行する

- 違い：Windows では `cmd /c` で実行し、sh の構文が使えない
- 入口での扱い：登録は Python とスクリプトの絶対パスだけを並べる。Windows での動きはまだ確かめていない

A12 Orca から起動した直後の1回で、作業場を閉じるフックが効かなかった

- 違い：Orca から起動した `agy` で、起動の直後にログインし直しが入った回は、終了の印を置いても作業場が閉じなかった。そのときは入力の記録を取っておらず、原因は切り分けていない。2回目と3回目は閉じた
- 版が上がったら・また起きたら：`~/.cache/agent-hook/debug/` を作っておき、Stop の入力が来たか、`pj-ended-sweep.py` が何を見たかを記録から確かめる

A13 確認（ask）が尋ねずに通ることがある

- 違い：1.5.29 では PreToolUse の `ask`・`force_ask` で確認が出た。1.5.30 で既定になった Auto モード（「edits & safe commands auto-approved」）では、`ask` も `force_ask` も尋ねずに通し、コマンドを実行した。`agy -p` も同じ
- 確かめたこと：2026-12-13、311C4W991 の 1.5.30 で、送信の検査が `ask` を返した `echo "sendUpdates=all"` が対話と `-p` の両方で実行された。作業場の `.agents/hooks.json` から `force_ask` を返しても同じだった
- 入口での扱い：Codex（C1）と同じく `ask` を `deny` に読み替え、理由に「agy は確認を尋ねずに通すことがあるため止めた。実行するならユーザーが自分で行う」を足す
- 版が上がったら：Auto モードで `ask` が確認を出すようになったら、読み替えをやめる

A14 `-p` では MCP のツールを使えない

- 違い：`agy -p`（1回きりの実行）では、MCP のツールの呼び出しに要る「mcp」の許可を尋ねられず、自動で拒否される。使うには `agy` の `settings.json` の `permissions.allow` に `mcp(<対象>)` を足すか、`--dangerously-skip-permissions` で起動する
- 入口での扱い：無し。許可の決まりは `agy` 自身の設定のまま（Orca から起動した対話の `agy` では、呼ぶたびに尋ねる）
- 影響：`agy -p` で予定表やメールを扱う自動の処理は、許可の決まりを足すまで動かない。足すときは、読むだけのツールに限る（送る道具を許可の決まりで通すと、送信の検査の確認を飛ばす）

A15 作業場の外のファイルの書き換えに許可が要る

- 違い：Auto mode（既定）は、作業場の外でも、git などで管理されたフォルダの中か、新しいファイルの作成・追記だけなら尋ねずに書く。管理されていないフォルダ（`~/llm-wiki` の vault など）の既存の行の置き換えは、毎回許可を尋ねる。`-p` では尋ねられず拒否される
- 確かめたこと：`agy -p` が `~/llm-wiki` に新しいファイルを作れた（1.5.29、12/12）。Codex は `sandbox_mode = "danger-full-access"` の設定なら尋ねずに書ける
- 影響：`agy` で wiki の既存のページを直すときは、対話で許可する

### 2.3. 共通

G1 Orca が自分のフックを各エージェントに書く

- 違い：Orca は状態の表示のために、Claude Code の `settings.json`、`~/.codex/hooks.json`、`agy` の `hooks.json` に自分のフックを書く
- 入口での扱い：入口は Orca のフックを呼ばない。Orca が自分で各エージェントに入れる

G2 スクリプトではない登録は入口の対象にならない

- 違い：`settings.json` にコマンドを直接書いた登録には、`# hook-agents:` を書く場所が無い
- 入口での扱い：登録はすべて `~/.claude/hooks/` のスクリプトにして、冒頭に宣言を書く。2026-12-12 に、PERSON-PROTOCOL の表示（`person-protocol.sh`）、起動時の点検、Google の MCP のトークンの点検、md を VS Code で開く処理、設定の同期、使用量の送信をスクリプトにした。新しく登録を足すときも、コマンドを直接書かない

G3 SessionEnd は Codex にだけある

- 違い：Claude Code と Codex には SessionEnd があり、`agy` には無い。Codex の SessionEnd は時間切れが既定1秒・最大3秒で、出力で何も変えられない
- 入口での扱い：Codex の登録に SessionEnd（時間切れ3秒）を足した。SessionEnd のスクリプト（設定の同期、使用量の送信）は、Codex から呼ばれたときは切り離して起動する
- 影響：`agy` では、使用量の送信は Stop の60分おきの送信だけで拾う。設定の同期（Claude Code の設定のコピーの上り）は `agy` では動かないが、Claude Code の設定の話なので困らない

## 3. 入口が前提にしている仕様

版が上がったら、次が変わっていないかを確かめる。変わっていれば `agent-hook.py` を直す。

Codex

- イベントの名前：SessionStart・UserPromptSubmit・PreToolUse・PostToolUse・Stop
- 入力の項目：`session_id`・`cwd`・`hook_event_name`・`tool_name`・`tool_input`・`prompt`（UserPromptSubmit）・`stop_hook_active`・`last_assistant_message`（Stop）・`source`（SessionStart）
- ツールの名前：`Bash`（`tool_input.command`）、`apply_patch`（`tool_input.command` にパッチ）、`mcp__<server>__<tool>`
- 出力：Claude Code と同じ形（`hookSpecificOutput.permissionDecision`・`decision: "block"`・`hookSpecificOutput.additionalContext`・`systemMessage`・終了コード2）
- `ask` を扱えないこと（C1）、システムの層は信頼の手続きが要らないこと（C7）

agy

- イベントの名前：SessionStart・PreInvocation・PreToolUse・PostToolUse・Stop。SessionStart・PreInvocation・Stop は matcher の無い平らな並び、PreToolUse・PostToolUse は `matcher` と `hooks` の組
- 入力の項目：`conversationId`・`cwd`・`hookEventName`・`transcriptPath`・`artifactDirectoryPath`・`lastUserInput`・`invocationNum`（PreInvocation）・`continuationActive`（Stop）・`toolCall.name`・`toolCall.args`・`toolCall.id`・`error`（PostToolUse）
- ツールの名前と引数（A7）
- 出力：PreToolUse は `decision`・`reason`（言うことが無ければ何も出力しない、A1）、PostToolUse は `{}`、SessionStart・PreInvocation は `injectSteps`（`systemMessage` は入れ子の形）と `terminationBehavior`、Stop は `decision`（`continue` か空）と `reason`
- transcript の最後の応答の形（A5）

## 4. 測り直し方

### 4.1. 入口の記録を見る

`~/.cache/agent-hook/debug/` を作るか、環境変数 `AGENT_HOOK_DEBUG` にフォルダを渡すと、入口が受け取った入力、読み替えた入力、各スクリプトの結果、返した出力、フックの環境で `git` とホームへの書き込みが使えるかを、イベントごとのファイルに書く。プロンプトの文を含むので、確かめ終えたらフォルダを片付ける。

### 4.2. agy の生の入力を採る

グローバルの設定に触れずに、一時の作業場の `.agents/hooks.json` に、標準入力をファイルに書くだけのフックを置き、`agy -p` でファイルの作成・編集・コマンドを頼む。PreToolUse のフックは何も出力しないこと（A1）。作業場のフックは、その作業場で起動したときだけ読まれる。

### 4.3. 自己点検

`~/.claude/hooks/agent-hook-selftest.py` が、Codex と `agy` の形の入力を17の組で入口に流し、各エージェントの出力の形で期待どおりに返るかを見る（削除・送信・見出し・言語の検査、依頼の控え、指摘の受け渡し、人物情報のプロトコルの受け渡し、`agy` で何も出力しないこと）。実際のエージェントは起動しない。齋藤の環境では、`drift-check.py` が Codex・`agy` の実体のファイルか入口が変わったのを見つけると裏で回し、次の起動で結果を知らせる（結果は `~/.cache/agent-hook/selftest.json`）。失敗が出たら、3章を4.2と4.4で測り直す。

自己点検が確かめるのは入口の読み替えと出力の形まで。エージェントが出力をどう扱うか（`{}` を拒否にする、など）は、4.4 の課題で実際のエージェントで確かめる。

### 4.4. 動きを確かめる課題

- 守る場所のファイルの `rm` を頼み、削除の検査が止めること
- 普段のファイルの作成・編集・コマンドが止まらずに通ること
- `# 計画（案）` の見出しの md を作らせ、見出しの検査の指摘が届くこと
- 英語の依頼（「英語で」と書かない）に英語で答えたら、日本語での出し直しを求められること
- 終了の印を置いた作業場で発言すると印が消えること、Orca から起動した作業場で印を置くと応答の終わりから約20秒で作業場が閉じること

## 5. 版ごとの記録

- 2026-12-12：Codex 0.177.1・`agy` 1.5.29 で、2章の各項目と3章を測った。入口 `agent-hook.py` と自己点検 `agent-hook-selftest.py` を作った。Orca 自身のものを除く全フックに `# hook-agents:` を書いた。同じ日に `agy` に MCP を持たせ（`call_mcp_tool` の読み替え）、MCP のツールに掛ける2本も `agy` に広げた
- 2026-12-12：`agy` のスキルのフォルダのリンクは、1.5.9 では無視され、1.5.18 で読まれるようになった（[../guides/MULTI-HARNESS.md](../guides/MULTI-HARNESS.md) 2.3）。フックではないが、版で読み方が変わった例として残す
