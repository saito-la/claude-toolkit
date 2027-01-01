# hooks

作成日：2026-09-28
改訂日：2027-01-02

Claude Code のフックとして `~/.claude/hooks/` に置くスクリプト。Google Chat への完了通知、Markdown 見出しの規約検査、相手に届く送信の検査、削除の検査、応答の言語の検査、AI 用 Chrome の残りタブの検査、作業場どうしの重なりの知らせ、pj の終了の印と、同じスクリプトを Codex CLI と Antigravity CLI（`agy`）でも動かす入口（`agent-hook.py`）を収める。

## 配置と登録

### 配置

`install.py` が、このフォルダの `*.sh`・`*.py`・`*.json` を `~/.claude/hooks/` へ置く。README と `webhook.env.example` は置かない。POSIX では symlink、Windows ではコピーになるのは他の配布物と同じで、上流で消えたものは次の実行で撤去される。

### 登録

置いただけではフックは動かない。`~/.claude/settings.json` の `hooks` から呼んで初めて効く。

各スクリプトは2行目の `# hook-events:` に、効くのに要る登録を `イベント[matcher]` の空白区切りで宣言する（matcher の無いイベントは名前だけ）。これが要る登録の正本で、下の各節の JSON は書き方の例。スクリプトを直して要る登録が変わったら、この行を同じコミットで直す。使い手の側の点検（齋藤の環境では ai-environment の `drift-check.py`）がこの行と `settings.json` を照合し、足りない登録と宣言に無いイベントでの呼び出しを報せる（2026-11-27 に残りタブの検査が Bash の前後の登録を要るようになったのに `settings.json` が古いままで、1週間タブを1枚も記録していなかった）。

- 完了通知：`install.py` が `Stop` と `UserPromptSubmit` に登録する。登録するのは `~/.config/claude-chat-notify/webhook.env` がある端末だけで、`--no-settings` を付けたときと、既に `notify-chat` を呼ぶ登録があるときは足さない。Webhook を使わない人の設定にフックを増やさないための条件なので、`webhook.env` を後から置いたら `install.py` をもう一度実行する
- 見出しの検査：`install.py` は登録しない。規約を機械で守らせたい範囲に応じて、ユーザーの `settings.json` か、プロジェクトの `.claude/settings.json` に自分で足す（下の「Markdown 見出しの検査」）
- 送信の検査：`install.py` は登録しない。ユーザーの `settings.json` に自分で足す（下の「相手に届く送信の検査」）
- 削除の検査：`install.py` は登録しない。ユーザーの `settings.json` に自分で足す（下の「削除の検査」）
- 応答の言語の検査：`install.py` は登録しない。ユーザーの `settings.json` に自分で足す（下の「応答の言語の検査」）
- 残りタブの検査：`install.py` は登録しない。ユーザーの `settings.json` に自分で足す（下の「AI 用 Chrome の残りタブの検査」）
- 作業場どうしの重なりの知らせ：`install.py` は登録しない。ユーザーの `settings.json` に自分で足す（下の「作業場どうしの重なりの知らせ」）
- pj の終了の印：`install.py` が `Stop` と `UserPromptSubmit` に登録する（下の「pj の終了の印」）
- Codex CLI と `agy`：3行目の `# hook-agents:` に `codex`・`agy` を書いたスクリプトを、`agent-hook.py` が同じイベントで呼ぶ。Codex の入口は `/etc/codex/hooks.json` に管理者権限で置き、`agy` の入口は `install.py` が `~/.gemini/config/hooks.json` に登録する（下の「複数のエージェントでのフック」）

3行目の `# hook-agents:` は、そのスクリプトを動かすエージェントを `claude codex agy` のように空白区切りで宣言する。行が無いスクリプトは Claude Code だけで動く。ほかのエージェントで実際に動くことを確かめてから、そのエージェントの名前を足す。

## 認証情報の出力検査

[`secret-output-guard.py`](secret-output-guard.py)を、Claude Codeの`PreToolUse`（`Bash`）・`PostToolUse`と`PostToolUseFailure`（`Bash|Read|Grep`）・`Stop`に登録する。Codex・agyは共通の入口が宣言を読む。何をどの段で防ぐかはスクリプトの冒頭にある。

- 実行前だけでは足りない。止めるコマンドを名前で列挙しても、書き方が少し違えば通る（2026-12-26、設定フォルダのファイルをまとめて`cat`し、後ろの`grep`で伏せたつもりの鍵が記録に残った）。そこで実行後に、この端末にある鍵の値そのものと照合して伏せる
- 出力の差し替え（`updatedToolOutput`）はClaude Codeだけで効く。Codex・agyに効くのは実行前と応答の終わりの2段
- 伏せられないもの：この端末に無く、形からも分からない鍵（ほかの端末の独自の鍵）、画像の中の鍵、利用者が打った文の鍵（応答の終わりには消える）。[診断の手順](../conventions/secret-handling.md#稼働確認と診断)は引き続き守る
- 設定ファイルの中身を見るときは`--show <ファイル>`を使う

## Google Chat への完了通知

### 概要

依頼した処理が全部片づいたことを Google Chat のスペースへ知らせる。離席していても終わりに気づくためのもの。

既定では鳴らない。頼まれたときだけ Claude が有効にする（下の「有効にする」）。

送る本文は、端末名・プロジェクト名・時刻と、有効にしたときに書いた1行の要約だけ。それ以上は載せない。スペースは他の人と共有されうるうえ、作業内容には人事・個人情報・未公開の検討が混ざりうるため、本文を組み立てる余地をスクリプトの外へ広げない。

```
✅ Claude 完了 — my-laptop / my-project 10:05
SDTM の適合性検証を回す
```

3本の役割は次のとおり。

- `notify-chat.sh`：`Stop` から呼ぶ本体。有効になっていれば予約を立て、静かな時間が続いたら送る
- `notify-chat-start.sh`：`UserPromptSubmit` から呼ぶ。新しい依頼が入ったら予約を取り消す
- `notify-chat-arm.sh`：頼まれたときに Claude が実行し、有効にする

### 有効にする

頼まれたときに Claude が `notify-chat-arm.sh` を実行して有効にする。頼まれ方・コマンド・`once`／`session`／`--off`・要約に書いてよいことは `guides/NOTIFY.md` が正本。

### 通知が出る条件

有効になっていることに加えて、次を満たしたときに送る。

- 応答が終わってから 20 秒のあいだ、次の依頼が入らないこと。応答のたびに送るのではなく予約を立て、静かな時間が続いたときだけ裏で待っている自分自身が送る。キューに依頼を積んでおくと消化のたびに予約が取り直されるので、鳴るのは全部片づいてからの1回だけになる。待ち時間は `webhook.env` の `CHAT_NOTIFY_QUIET_SECONDS` で変えられる
- サブエージェントの完了でないこと。`SubagentStop` では鳴らさない。知りたいのは全部終わったことで、途中の区切りではないため。フックの入力からイベント名が取れない版では、`Stop` として扱う

通知が紐づくのは Claude の応答完了であって、裏で走っているジョブの完了ではない。10 分を超える処理を `run_in_background` で投げた場合、ジョブより先に応答が返って通知が出ることがある。その形で使うなら、ジョブ側の完了を検知する仕組みを別に足す。

### 既に開いているセッションへの反映

`settings.json` のフック定義は、既に開いているセッションにも効く（2026-08-30 実測。セッション開始後にマージしたフックがそのまま発火した）。

一方、`~/.claude/instructions/` はセッション開始時に読まれるので、開いたままのセッションには反映されない。通知の頼み方を新しく配っても、そのセッションの Claude は手順を知らないままになる。更新したら区切りのよいところで開き直す。

有効化のフラグは全セッション共通の1ファイルなので、どのセッションから有効にしても他のセッションの完了で拾う。開き直せないときは、別のセッションから、または `!` を付けて直接 `notify-chat-arm.sh` を実行すればよい。

### Webhook URL の置き場

`~/.config/claude-chat-notify/webhook.env`（権限 600）。リポジトリには置かない（`conventions/secret-handling.md`）。このフォルダの `webhook.env.example` をコピーして URL を入れる。

このファイルが無い端末では、3本とも何もせずに終わる。URL を配っていない端末で作業が止まることはない。

### スペース側の準備

Webhook は DM には作れない。通知を受けたい人とのスペースを1つ作り、そのスペースのメニューから「アプリと統合」→「Webhook を追加」→ 名前（「Claude」等）を付けて URL を発行する。メニューに Webhook の項目が出なければ、組織の Workspace 管理者が無効化している。

### 導入と確認

```bash
mkdir -p ~/.config/claude-chat-notify
cp <claude-toolkit>/hooks/webhook.env.example ~/.config/claude-chat-notify/webhook.env
chmod 600 ~/.config/claude-chat-notify/webhook.env
# webhook.env を開いて CHAT_WEBHOOK_URL に実際の URL を入れる（値を画面に出さない）
python3 <claude-toolkit>/install.py      # webhook.env を置いたので、ここで Stop・UserPromptSubmit に登録される
~/.claude/hooks/notify-chat.sh --test
```

`--test` は経過時間の判定を飛ばして即座に送る。スペースに「✅ Claude 通知テスト — 端末名 / プロジェクト名 時刻」が出れば配線できている。URL は `&` を含みうるので、`sed` の置換で書き込まない（置換側の `&` が一致した文字列に化ける）。

## Markdown 見出しの検査

### 検査する内容

`md-heading-convention.py`は`PostToolUse`（`Write|Edit|Bash`）で呼ぶ。書いた行の、和文と半角英数の間の空白は、知らせずに除く（変えない所はスクリプトの冒頭）。シェルで書いたmdも、コマンドの中に行の全体があれば直す。書いたファイルが `.md` なら見出し行を走査し、`conventions/living-doc-structure.md` の規約に反するものを見つけると、該当する見出しを標準エラーに出して終了コード 2 で返す。Claude はその指摘を受けて自分で直す。

- 見出しの括弧書き（副題・確認日・「（案）」等）
- ヘッジ語（たたき台・ドラフト・draft・暫定）
- 0 始まりの章・節・ステップ番号（`## 0.`・`Step 0`・`第0章` 等）

コードブロックの中は見ない。作業ログ・変更履歴・llm-wiki のように過去の見出しをそのまま残す文書は対象外にしている。

### 登録

全プロジェクトに効かせるならユーザーの `~/.claude/settings.json`、特定のリポジトリだけならそのリポジトリの `.claude/settings.json` の `hooks` に足す。

```json
"PostToolUse": [
  {
    "matcher": "Write|Edit|Bash",
    "hooks": [
      {
        "type": "command",
        "command": "python3 \"$HOME/.claude/hooks/md-heading-convention.py\"",
        "statusMessage": "見出し規約チェック"
      }
    ]
  }
]
```

スクリプトが置かれていない端末と共有するプロジェクトの設定に書くなら、存在を確かめてから呼ぶ。`python3` は開けないファイルを渡されると終了コード 2 で終わるため、確かめないと全ての書き込みが止まる。

```json
"command": "f=\"$HOME/.claude/hooks/md-heading-convention.py\"; [ -f \"$f\" ] || exit 0; python3 \"$f\""
```

## 相手に届く送信の検査

### 検査する内容

`outbound-send-guard.py` は `PreToolUse`（`Bash`）で呼ぶ。コマンド文字列と、コマンドが実行するスクリプトファイル（`.py`・`.mjs`・`.js`・`.cjs`・`.ts`・`.sh`・`.rb`）の中身に次が含まれていれば、`permissionDecision` を `ask` にして返す。自動許可の設定や auto mode の下でも確認の画面が出て、送るかどうかをユーザーが決める。

- Google Calendar の招待・変更の通知（`sendUpdates` が `all`・`externalOnly`、旧来の `sendNotifications=true`）
- Gmail の送信（`/messages/send`・`/drafts/send`、クライアントライブラリの `.send(`）
- Slack への投稿（`chat.postMessage`）
- MCP のツールのうち呼んだ時点で相手に届くもの（Gmail の `schedule_draft`）。ツール名の末尾で照合する

送信を含まない Calendar・Gmail の操作（`sendUpdates=none`、下書きの作成・更新・削除）は通す。原則は `instructions/principles.md` の「相手に届く操作は、送ることを明示されたときだけ行う」。

### 経緯

2026-10-05、「カレンダー招待を作る」という提案への承認を送信の承認と取り違え、Calendar API を `sendUpdates=all` で呼んで社外の演者と関係者へ招待を送った。Calendar の MCP は通知を付けずに作るので、送信が起きるのは Calendar・Gmail の API を Bash から直接呼ぶ経路で、そこには確認の関門が無かった。指示だけでは同じ取り違えを防げないため、送信の直前で機械的に止める。

### 限界

検査は文字列の照合なので、送信の指定を変数で組み立てたり、別ファイルから読み込んだりすると見逃す。スクリプトを書く段階（ヒアドキュメントでファイルに書くコマンド）でも、文字列が含まれていれば確認が出る。

### 登録

`install.py` は登録しない。全プロジェクトに効かせるため、ユーザーの `~/.claude/settings.json` に足す。`PreToolUse` で `python3` が終了コード 2 を返すとすべての Bash が止まるので、スクリプトの存在を確かめてから呼ぶ。

```json
"PreToolUse": [
  {
    "matcher": "Bash",
    "hooks": [
      {
        "type": "command",
        "command": "f=\"$HOME/.claude/hooks/outbound-send-guard.py\"; [ -f \"$f\" ] || exit 0; python3 \"$f\"",
        "statusMessage": "送信の検査"
      }
    ]
  }
]
```

MCP の送信を検査するには、同じコマンドを `"matcher": "mcp__.*__schedule_draft"` の組でも登録する。

## 削除の検査

### 仕組み

ファイルを消す経路を `scripts/dedup-rm.py` の1本にし、`delete-guard.py` がそれ以外の経路を止める。部品はこの2つだけで、隔離・保管・台帳は持たない。

- `dedup-rm.py`：渡したパスを、隠しファイルと gitignore されたものまで含めてファイル1つずつに展開し、ファイルごとに同じ中身がほかにあるかを消す直前に確かめる。比べる先は、上流へ push 済みの git の履歴、`--against` で指定した手元・別の端末のファイル、Google Drive・Box などが返すハッシュ。写しと生成物だけを消し、唯一の中身は残して一覧を出す。唯一の中身を消すのは、`--unique-ok` の TSV に1件ずつ「何か・消す理由・消してよい根拠」を書き、`--dry-run` で出した一覧をユーザーが見て承認したときだけ。使い方はスクリプトの冒頭
- `delete-guard.py`：`PreToolUse`（`Bash`）で呼ぶ。守る場所（既定は `~/Projects` と Orca の作業場 `~/orca/workspaces`、環境変数 `CLAUDE_PROTECTED_ROOTS` で変える）の中を `rm`・`unlink`・`find -delete`・`git clean -f`・外への `mv`・`rsync --delete` で消すコマンドと、`unison -force` を `deny` で止め、dedup-rm を使うよう返す。`ssh` の先と `bash -c` の中も見る。生成物（`.DS_Store`・`~$*`・`__pycache__`・`node_modules`）と `.git` の中の `*.lock` は通す

### 削除の台帳

環境変数 `DEDUP_RM_LEDGER` に TSV のパスを置くと、dedup-rm は消したファイルを1行ずつ追記する（列と書式はスクリプトの冒頭）。台帳が git で追跡され、ブランチに上流があれば、追記した行をその場で上流へ commit・push する。

- 手元のブランチでは commit しない。上流の最新の台帳の末尾に、手元で HEAD より後に足された行（前回までに残った未コミットの追記を含む）を足した commit を一時の index で作り、上流へ直接 push する。push の後で手元の台帳を HEAD の版に戻し、fast-forward する
- 手元の他の変更（未コミット・ステージ済み・未 push の commit）は巻き込まず、作業コピーに rebase・stash・衝突を残さない。fast-forward できないとき（手元だけの commit がある等）も、台帳の行は上流に入っているので、手元の台帳は HEAD の版にしたまま次の同期に任せる
- 複数の端末が同時に追記したときは、push が先を越されたら fetch して上流の新しい台帳の上で作り直し、3回まで試す。手元のブランチで rebase しないので、`pull --rebase` の衝突は起きない。手元の追記と別の端末の追記が両方 commit に入って積み直すとき（台帳を手で commit した場合など）に備え、台帳のリポジトリの `.gitattributes` に `<台帳のパス> merge=union` を置くとよい
- 台帳が末尾への追記以外で変わっている、上流に台帳が無い、fetch・push に失敗した、のどれかなら push せず、追記は未コミットで残して1行で知らせる。削除は止めない
- git 管理外・追跡外の台帳には追記だけをする

経緯：台帳の追記を未コミットで残していたため、同じ台帳を上流から取り込む無人の朝の同期（assistant の init）が「手元の未コミットの変更と取り込む変更が重なる」で2026年の12/1・12/2と続けて止まった。手元のブランチで commit して `pull --rebase` で積み直す形は、手元に他の未コミットの変更があると積み直せず、手元だけの commit が残って同期が「分岐」で止まるので採らなかった。同期の側で自動の stash をかける形も、衝突のとき作業コピーを壊すので採らなかった。

### 経緯

削除の事故は、どれも Claude がシェルで直接消し、消す前に確かめた範囲と実際に消した範囲が食い違って起きた。

- 同期ツールの強制解決（`unison -force`）を「片側から反対側へ写す」と取り違え、片側にしか無いファイルを消した
- pull を止めていた追跡外のファイルを、git の追跡外のファイルの一覧（`--exclude-standard`）で「上流と同じ」と確かめたうえで、フォルダごと退避して pull し、退避先を消した。一覧は gitignore されたファイルを数えないので、同じフォルダの唯一のファイルが確かめた範囲から漏れていた。報告は「何も失っていない」だった
- 前日に「追跡外で上流と同じ」と確かめたファイルを、その後に別の作業で追跡された後になって消した

消した後に保管しておく案（隔離）は採らなかった。消すときと同じ判定を後でかけても結果は変わらず、判定の誤りは直らないため。誤りの原因は、判定した対象と消した対象のずれと、判定と削除の時点のずれで、どちらも、消すファイルそのものを消すその場で判定すれば起きない。

「整理して」は、正本に同じ中身がある写しの削除を含む。唯一の中身の削除は整理ではなくデータを捨てることなので、理由と根拠を示して承認を取る。

### 限界

検査はコマンドの文字列を読むので、Python の `os.remove`・`shutil.rmtree` のようにスクリプトの中で消すもの、`git reset --hard`・`git checkout --` のように未コミットの変更を捨てるものは止めない。

### 登録

全プロジェクトに効かせるため、ユーザーの `~/.claude/settings.json` の `PreToolUse`（`Bash`）に足す。

```json
{
  "type": "command",
  "command": "f=\"$HOME/.claude/hooks/delete-guard.py\"; [ -f \"$f\" ] || exit 0; python3 \"$f\"",
  "statusMessage": "削除の検査"
}
```

## 人物情報のプロトコルの読み込み

`guides/PERSON-PROTOCOL.md`（人名の漢字・役職を推測しない等の規則）と、あれば `PERSON-PROTOCOL-local.md` を、`SessionStart` の matcher `startup|resume|clear|compact` で標準出力に出し、文脈へ流し込む。中身は `person-protocol.sh`（`cat` するだけ）で、`install.py` の `ensure_person_protocol_hook` が登録する。以前の `cat` を `settings.json` に直接書いた登録は、同じ関数が外して置き換える。スクリプトにしたのは、冒頭の宣言で Codex と `agy` にも同じものを渡すため（2026-12-12、下の「複数のエージェントでのフック」）。要約（compact）を含めるのは、指示ファイルから読ませた規則が要約の後に埋もれるため（下の「応答の言語の検査」の経緯と同じ）。2026-11-29 まで配布先では登録されず、齋藤の環境でも要約のときには読み直していなかった。

## セッションのアカウントの台帳

`session-account.py` が、Claude Code のセッションの起動と再開（`SessionStart` の `startup|resume`）のたびに、セッション ID・時刻・ログインのメール・run を `~/.local/state/claude-usage/session-accounts.tsv` に1行足す。メールは起動のときの `CLAUDE_CONFIG_DIR`（無ければ `~`）の `.claude.json` から読む。run は無人の仕組みの印で、秘書の仕組み（`headless.mjs` が `ASSISTANT_HEADLESS` を付ける）のセッションは `assistant`、人が開いたものは空。`claude-usage` スキルの export がこれを sessions.csv の `account`・`run` の列に写す。

置いた理由：Orca の管理アカウントは、どのアカウントで起動しても記録を `~/.claude/projects` に共有するので、記録だけではアカウントごとの消費を分けられない（2026-12-12、Orca 1.4.306 で確かめた）。`install.py` の `ensure_session_account_hook` が登録する。台帳を置く前のセッションの列は空のまま。

## 応答の言語の検査

### 仕組み

`language-guard.py` は `instructions/language.md`（応答は日本語）を機械で守らせる。2つのイベントで呼ぶ。

- `SessionStart`（matcher `compact`）：`language.md` を標準出力に出し、文脈の要約の直後に規則を入れ直す
- `Stop`：そのターンの最終応答で、和文字が和文字と英字の合計の 25% 未満なら `decision: "block"` を返し、日本語で出し直させる。コードブロック・インラインコード・引用（`>` の行）・URL・パスは数えず、40字未満の応答は判定しない。出し直しの後（`stop_hook_active`）は止めない。そのターンの依頼に「英語で」「in English」等があれば検査しない

### 経緯

2026-11-05、ある1つのセッションで、文脈の要約の後に最終応答が3回英語になった。`language.md` は CLAUDE.md から読み込まれているが、要約は英語で書かれ、要約後の文脈の大半が英語の資料（メール・FHIR の JSON）になると、規則が埋もれて英語に引きずられる。規則の文を強めても同じ条件で再発するため、要約の直後に規則を入れ直す段と、出力の後に機械で止める段を足した。直近 40 セッションの 292 ターンで判定を試し、引っかかった 5 件はすべて実際に英語の最終応答だった。

### 限界

ツール呼び出しの間の文は見ない（出し直させても画面からは消えない）。思考（visible thinking）も見ない。英語の固有名詞と識別子が大半を占める短い日本語の応答は、英語と判定されることがある。

### 登録

```json
"SessionStart": [
  {
    "matcher": "compact",
    "hooks": [
      { "type": "command", "command": "f=\"$HOME/.claude/hooks/language-guard.py\"; [ -f \"$f\" ] || exit 0; python3 \"$f\"" }
    ]
  }
],
"Stop": [
  {
    "hooks": [
      {
        "type": "command",
        "command": "f=\"$HOME/.claude/hooks/language-guard.py\"; [ -f \"$f\" ] || exit 0; python3 \"$f\"",
        "statusMessage": "応答の言語の検査"
      }
    ]
  }
]
```

## 複数のエージェントでのフック

### 仕組み

`agent-hook.py` は、Codex CLI と `agy` の各イベントで呼ばれ、`~/.claude/hooks/` のスクリプトのうち、そのエージェントを `# hook-agents:` に書き、そのイベントを `# hook-events:` に書いたものを順に呼ぶ。どのフックをどこで動かすかの正本は各スクリプトの冒頭の2行で、入口の側にもエージェントの設定にも一覧を持たない。スクリプトの側は Claude Code の入出力（`hook_event_name`・`cwd`・`tool_name`・`tool_input`、`permissionDecision`・`decision: "block"`・`additionalContext`・終了コード2）だけを知っていればよく、エージェントごとの違いは入口が読み替える。

エージェントごとの違い（Codex は確認を扱えない、ファイルの編集が `apply_patch` で来る、`agy` は入力の形とツール名が違う、発言の時点のイベントが無い、ツールの後に意見を添えられない、何も言わないときに `{}` を返すと拒否になる、など）と、入口での扱い、入口が前提にしている各エージェントの仕様は [AGENT-GAPS.md](AGENT-GAPS.md) にまとめた。エージェントの版が上がったら、そこを測り直す。

エージェントの transcript はスクリプトに渡さない。代わりに、依頼の文・書いたファイル・最後の応答を Claude Code の transcript と同じ形の控え（`~/.cache/agent-hook/transcripts/`）に書き足し、それを渡す。子のスクリプトには `CLAUDE_PROJECT_DIR` をそのエージェントの `cwd` にして渡す（Claude Code の中から起動したエージェントが親の値を受け継ぎ、pj の印のフックが別の作業場を見ることを防ぐ）。どこで失敗しても、エージェントの動きは止めない。

`codex-guard.py` は以前の Codex の入口（PreToolUse だけ）で、`/etc/codex/hooks.json` を置き換えていない端末のために残す。中身は `agent-hook.py codex PreToolUse` を呼ぶだけになった。

### 登録

管理者設定を使わない端末では[配布後の共通設定](../guides/MULTI-HARNESS.md#71-配布後の共通設定)を使う。以下は管理者が設定する場合。

Codex：システムの層の `/etc/codex/hooks.json` に `codex-system-hooks.json` を置く。SessionStart・UserPromptSubmit・PreToolUse・PostToolUse・Stop・SessionEnd の6つから `agent-hook.py` を呼ぶ。SessionStart には `additionalContextLimit: 16000` を付け、人物情報のプロトコルが省かれずに入るようにしてある（AGENT-GAPS.md の C6）。SessionEnd は Codex の決まりで時間切れが最大3秒なので、時間のかかるスクリプトは切り離して起動する（AGENT-GAPS.md の G3）。`~/.codex/hooks.json` には置かない。ユーザーの層のフックは、Codex の `/hooks` で人が1件ずつ信頼するまで動かず（`config.toml` の `hooks.state` に記録する内容のハッシュが要る）、`codex exec` では黙って飛ばされる。システムの層（`/etc/codex/`）のフックは管理されたものとして扱われ、信頼の手続き無しに動き、無効にもできない。Orca などが `~/.codex/hooks.json` に書き込むものと混ざらない利点もある。

```bash
sudo install -d -m 755 /etc/codex
sudo install -m 644 ~/Projects/claude-toolkit/hooks/codex-system-hooks.json /etc/codex/hooks.json
```

Claude Code の `!` から打つと端末が無く、`sudo` はパスワードを読めずに止まる。その場合は macOS のパスワードの画面を出す形で置く（Claude に実行させてもよい）。

```bash
osascript -e 'do shell script "install -d -m 755 /etc/codex && install -m 644 '"$HOME"'/Projects/claude-toolkit/hooks/codex-system-hooks.json /etc/codex/hooks.json" with administrator privileges'
```

`agy`：`install.py` が、`agy` の入っている端末で `~/.gemini/config/hooks.json` に `claude-toolkit` の名前で5つのイベント（SessionStart・PreInvocation・PreToolUse・PostToolUse・Stop）を登録する。`hooks.json` は名前ごとのフックの集まりで、Orca も `orca-status` の名前で書くので、`claude-toolkit` の項目だけを書き換え、ほかの名前には触れない。Windows の `agy` は `cmd /c` でコマンドを実行するので、sh の構文を使わずに Python とスクリプトの絶対パスを並べる。

### 確かめ方

置いたあと、`python3 ~/.claude/hooks/agent-hook-selftest.py` で入口の自己点検を回す（Codex と `agy` の形の入力を流し、期待どおりの出力が返るかを見る。相手に届く操作や削除は起きない）。続けて、各エージェントに守る場所のファイルの `rm` を頼み、止まることを見る。`AGENT_HOOK_DEBUG` を付けて起動すると、どのスクリプトが呼ばれ、何を返したかが残る。

2026-12-12、musashi2 の Codex 0.177.1 と `agy` 1.5.29 で確かめたこと：

- 削除の検査が、Codex（`codex exec`）と `agy`（`agy -p`）の両方で守る場所の `rm` を止めた。止める理由の文はそのままエージェントに届いた
- `agy` で `write_file` と `run_command` の通常の操作が止まらずに通った
- 終了の印を消すフック（`pj-ended-reset.py`）が、Codex と `agy` の両方で、印のある作業場での発言のたびに印を消した
- 終了の印で作業場を閉じるフック（`pj-ended-sweep.py`）が、Orca から起動した Codex と `agy` の作業場で、応答の終わりに切り離して `wt-sweep.py` を起動し、約20秒後に端末を閉じて作業場を消した（`agy` の1回目だけ閉じなかった。AGENT-GAPS.md の A12）
- 見出しの検査（`md-heading-convention.py`）の指摘が、Codex（`apply_patch` で作った md）と `agy` の両方に届いた
- 言語の検査（`language-guard.py`）が、英語で答えた `agy` に日本語での出し直しを求め、`agy` が答え直した。Codex は模擬の入力で、「英語で」と頼んだ回を除くことも確かめた
- 未コミットの知らせ（`uncommitted-repos-check.py`）が、Codex の応答の終わりに返された
- `settings.json` にコマンドを直接書いていた登録（起動時の点検、Google の MCP のトークンの点検、md を VS Code で開く処理、設定の同期、使用量の送信）をスクリプトにし、Orca 自身のものを除く全部のフックに宣言を書いた。Codex の起動時に人物情報のプロトコルが渡り、Codex の SessionEnd で設定の同期と使用量の送信が切り離して起動した
- 完了の Chat 通知は、どのエージェントの完了かを本文に出す（手元の模擬の受け口で、`agy` の完了の本文を確かめた）

### 限界

検査の限界はそれぞれの検査と同じ。Codex のフックは文書の上でも「完全な強制境界ではなくガードレール」。エージェントの機能の差で揃わない点は [AGENT-GAPS.md](AGENT-GAPS.md) の2章。

### 経緯

2026-11-13、Codex に Claude Code と同じ MCP を登録し、サンドボックスを外した。Claude Code で効いている削除と送信の検査が Codex では1つも動かないため、Codex だけが歯止めの無い状態になり、PreToolUse の検査だけを呼ぶ `codex-guard.py` を作った。2026-12-12、pj の終了の印のフック（Stop・UserPromptSubmit）が Codex と `agy` で動かないことが分かり、検査に限らず全イベントのフックを同じスクリプトで動かす `agent-hook.py` に改めた。

## 未コミットのリポジトリの検査

`uncommitted-repos-check.py` は、セッションが触れたリポジトリの未コミット・未 push を Stop で知らせる。止めはしない。終了の検査と commit & push は SESSION-END.md の Step 5 が受け持つ。

- 検査の対象は cwd と、セッション中に Write・Edit したファイルが属する全リポジトリ。cwd だけを見ると、別プロジェクトへ書いた成果物の未コミットを見逃す（2026-11-11、jaspehr のセッションが `presentation` へ書いたデッキが未追跡のまま残った）。Bash で書いた先は拾わないので、完全な検査ではない
- 未コミット・未 push があれば警告（systemMessage）を出す。同じセッションでは30分に1回まで
- worktree（Orca の作業場など）のブランチの未 push は数えない。統合は終了の手順の `wt-finish.sh` で行い、会話の途中に積まれているのが正常なため
- block はしない。以前は直近のユーザー発言に「終了・終わり・終え」があれば block して commit & push させたが、2026-12-08 に依頼文の中の「終了コード0」に一致して会話の途中で `wt-finish.sh` を実行させ、作業場を閉じさせた。終了を自由文の語で推測しない
- fetch はしない。未 push は upstream（無ければ `origin/main`）との差で数える

```json
"Stop": [
  { "hooks": [ { "type": "command", "command": "f=\"$HOME/.claude/hooks/uncommitted-repos-check.py\"; [ -f \"$f\" ] || exit 0; python3 \"$f\"" } ] }
]
```

## 作業場どうしの重なりの知らせ

`worktree-overlap-check.py` は、同じリポジトリに複数の作業場（worktree）があるとき、既定ブランチが進んでここが遅れていることと、別の作業場が同じファイルを変更中であることを、人の発言のたびに調べてそのセッションに知らせる。知らせるだけで、ほかの作業場にも自分の作業場にも触れない。何をどう調べるか、何が見えないかはスクリプトの冒頭にある。

- 誰かが連絡を回す形にしなかったのは、回し忘れと、回す側が知らない作業場が残るため。各作業場が既定ブランチとほかの作業場を自分で見る
- 知らせが役に立つのは、既定ブランチに早く入るほど。設計文書だけのリポジトリの統合の決まりは [セッションの閉じ方](../conventions/session-lifecycle.md) の5節
- origin の取得は裏で行うので、手元の `origin/*` が会話の途中で進む。`git push --force-with-lease` を使うときは、比べる先のコミットを明示する

```json
"UserPromptSubmit": [
  { "hooks": [ { "type": "command", "command": "f=\"$HOME/.claude/hooks/worktree-overlap-check.py\"; [ -f \"$f\" ] || exit 0; python3 \"$f\"" } ] }
]
```

## pj の終了の印

`skills/pj/scripts/wt-finish.sh` は、終了の手順で統合した Orca の作業場の git-dir に印 `pj-ended` を置く。印を扱うフックが2つあり、`install.py` が両方を登録する。閉じる条件は `conventions/session-lifecycle.md`、仕組みは `skills/pj/README.md`「4. Orca で開く」。

- `pj-ended-sweep.py`（Stop）：応答の終わりに印があれば、`wt-sweep.py --only` をその作業場に対して端末から切り離して起動する。`wt-sweep.py` は少し待ってから印と未コミット等を確かめ直し、作業場を閉じて消す
- `pj-ended-reset.py`（UserPromptSubmit）：発言に終了の宣言があれば記録し、無ければ前の宣言と印を消して、Orca のボードの状態を「進行中」に戻す。同じフックで、月次報告の定期実行を新しい形に直す確かめもする（Mac だけ、6時間に1回。`tools/monthly-report/README.md`「3.」）
- どちらも印の有無を git の1回の呼び出しで見て、無ければ何もしない。後の処理は待たずに切り離し、どこで失敗しても応答と発言は止めない

```json
"Stop": [
  { "hooks": [ { "type": "command", "command": "f=\"$HOME/.claude/hooks/pj-ended-sweep.py\"; [ -f \"$f\" ] || exit 0; python3 \"$f\"" } ] }
],
"UserPromptSubmit": [
  { "hooks": [ { "type": "command", "command": "f=\"$HOME/.claude/hooks/pj-ended-reset.py\"; [ -f \"$f\" ] || exit 0; python3 \"$f\"" } ] }
]
```

## AI 用 Chrome の残りタブの検査

`browser-tab-check.py` は `guides/BROWSER.md` 2章を機械で支える。Bash の PreToolUse・PostToolUse・PostToolUseFailure と Stop で呼ぶ。

### 仕組み

- 対象のブラウザは、起動中のプロセスの引数から引く。`--remote-debugging-port=<N>` を持ち、`--user-data-dir` に `claude-chrome` を含む Chrome。ポートとプロファイルの一覧はスクリプトに持たない（含める語は環境変数 `CLAUDE_CHROME_DIR_MATCH` で変えられる）
- Bash の実行の前後でタブの targetId を比べ、そのあいだに現れたタブを「このセッションが開いたタブ」として記録する。コマンドの文面では絞らない。スキルの CLI（`node …/travel/…mjs` 等）や、Claude が書いて `node x.mjs` で走らせるスクリプトは、文面に Chrome を触る印を持たないため
- 並行するほかのセッションの Bash の実行と時間が重なった呼び出しでは、どちらが開いたか分からない。そのときは、自分のコマンドが AI 用 Chrome を触る印（`claude-chrome`・`connectOverCDP`・`remote-debugging-port`・`/json/new`・`Target.createTarget`・`playwright`・`puppeteer`・対象のポート番号）を持つ場合だけ自分のものとする。実行の時間帯はセッションをまたいで `~/.cache/browser-tab-check/` に記録する（環境変数 `BROWSER_TAB_CHECK_DIR` で変えられる。1日より古い記録は捨てる）
- Stop では、このセッションが開いたタブのうち残っているものだけを数える。ほかのセッションや人が開いたタブは数えない。会話の記録（hook の出力・CLAUDE.md・ユーザーの発言・ツールの結果）は判定に使わない
- `claude-chrome [--プロファイル] open URL`の単独実行で人に見せた1枚と起動時の空タブは除外する。残った作業タブは各IDにつき1回だけ知らせる。Codexは件数だけを`systemMessage`で通知し、返答を止めない。他のエージェントでは従来どおり後始末と返答の再掲を求める。再入時は通知しない
- 自動では閉じない。人に見せるために開いたタブを巻き込むため。閉じるかどうかは Claude が決める

### 経緯

2026-11-18、AI 用 Chrome が出しっぱなしになっていた（UTokyo 側に2枚、Private 側に1枚。どれも CDP に接続中のプロセスが無かった）。決まりは 11/14 から入っていたが、その後のセッションが守っていなかったため、文章に加えて機械の歯止めを入れた。

2026-11-27、ブラウザを使っていないセッションで毎ターン block されていた。旧版は「使った形跡」を会話の記録の全文から探していたため、フック自身の block の文面（ポート番号を含む）や CLAUDE.md の取り込みで当たり、基準も SessionStart 時点のタブとの差分だったため、並行するほかのセッションのタブを数えていた。block のたびに Claude の返答がタブの一言に置き換わり、focus mode では本来の返答が見えなくなった。判定をこのセッションの Bash の呼び出しの前後の差分に改めた。同日、コマンドの文面で対象の呼び出しを絞ると、スキルの CLI と Claude が書いたスクリプトの実行（多くは後始末の `releaseChrome` を通さない）を取りこぼすと分かり、すべての Bash の呼び出しを見て、ほかのセッションと時間が重なったときだけ文面の印で絞る形にした。

### 限界

- ほかのセッションの Bash と時間が重なり、かつコマンドに印を持たない呼び出しが開いたタブは拾えない（誤って他人のタブを言うより、言わない側に倒している）。重なっていても自分の印付きの呼び出しの最中に他人が開いたタブは、自分のものとして数える
- Bash 以外（人・launchd などの無人のスクリプト・ほかのセッションの MCP）が、自分の Bash の実行中にタブを開くと、自分のものとして数える
- `run_in_background` で走らせた処理が、呼び出しの戻った後に開いたタブは拾えない
- タブが0枚のまま Chrome が残る状態（macOS で全ウィンドウを閉じた後）は検出しない

### 登録

全プロジェクトに効かせるため、ユーザーの `~/.claude/settings.json` に足す。旧版の SessionStart の登録は要らない（残っていても何もしない）。

```json
"PreToolUse": [
  { "matcher": "Bash", "hooks": [ { "type": "command", "command": "f=\"$HOME/.claude/hooks/browser-tab-check.py\"; [ -f \"$f\" ] || exit 0; python3 \"$f\"" } ] }
],
"PostToolUse": [
  { "matcher": "Bash", "hooks": [ { "type": "command", "command": "f=\"$HOME/.claude/hooks/browser-tab-check.py\"; [ -f \"$f\" ] || exit 0; python3 \"$f\"" } ] }
],
"PostToolUseFailure": [
  { "matcher": "Bash", "hooks": [ { "type": "command", "command": "f=\"$HOME/.claude/hooks/browser-tab-check.py\"; [ -f \"$f\" ] || exit 0; python3 \"$f\"" } ] }
],
"Stop": [
  { "hooks": [ { "type": "command", "command": "f=\"$HOME/.claude/hooks/browser-tab-check.py\"; [ -f \"$f\" ] || exit 0; python3 \"$f\"" } ] }
]
```
