# assistant

作成日：2026-10-24
改訂日：2026-12-20

## 1. 概要

### 1.1. 何をするものか

秘書の仕組みのエンジン。各プロジェクトの台帳（`action-items.md`）・作業用の文書（Google ドキュメント）・予定表・Gmail を読み、その日にやることを優先順位つきで並べた today.md を作る。前日分を記録用の文書へ移し、2週間の予定を作業用の文書へ転記する。

1人の使い手の環境で育てた仕組みを、ほかの使い手でも動かすために 2026-10-24 に切り出し、2026-11-10 に claude-toolkit へ移した。

### 1.2. 文書

- 決まり（何を読み、どう並べ、何を書き換えてよいか）：[docs/design.md](docs/design.md)
- 朝の一式（init）と日中の更新（update）の手順：[docs/daily-and-update.md](docs/daily-and-update.md)
- 呼び出し口：[SKILL.md](SKILL.md)
- 設定の項目：この README の「4. 設定」

### 1.3. 前提

- 台帳の書き方は claude-toolkit の [conventions/action-items-convention.md](../../conventions/action-items-convention.md)。返事待ち・期日・目安の書式はここが正本で、エンジンはそれを読む
- 閉じた行の退避は `archive-action-items.py`（設定の `archiveScript`）

## 2. エンジンとインスタンス

### 2.1. 置き場の分け方

- エンジン（このフォルダ）：コードと手順書だけを持つ。claude-toolkit の `install.py` が `~/.claude/skills/assistant` に置く。自分のフォルダには何も書かない
- インスタンス：使い手ごとのフォルダ。設定・出力・実行の記録を持つ。git のリポジトリにして、使い手の端末どうしで同期してよい

インスタンスに置くもの。

- `assistant.json`：設定（4章）。これがあるフォルダをインスタンスとみなす
- `today.md`：出力。git に入れるかはインスタンスが決める（人事など見せられない件名が混ざるなら入れない）
- `data/`：収集結果と点検の控え（`candidates.json`・`evidence.json`・`today-refs.json`・`run-costs.csv`）、後半の工程の控え（`steps.json`）、無人の入口のロックと出力（`headless.lock`・`headless-claude.json`・`headless-update.json`）。`.gitignore` に入れる
- `keep-in-mind.md`：意識しておく案件（任意。`docs/design.md`「意識しておく案件」）
- `routine.json`：生活パターン（任意。無ければ 06:00〜23:00 を空きとする）
- `conflict-rules.json`：予定の重なりの判定の設定（任意。無ければ重なりを見ない）。項目は `scripts/conflicts.mjs` の冒頭
- `escalation.csv`：督促で宛先を足す規則（任意）
- `attendance-notices.csv`：勤務先への連絡のうち、メールに残らないもの（チャット・口頭）を済ませた記録（`notice-done.mjs` が書く。`attendanceNotices` を使うときだけ）
- `docs/migration-log.md`：作業用の文書から台帳へ移した記録（`doc-migrate.mjs` が書く）
- `overview.md`：その使い手に固有の決まり（任意。`design.md` と併せて読む）
- `.claude/settings.json`：開始時の収集のフック（2.2）

### 2.2. 開始時の収集のフック

インスタンスの `.claude/settings.json` の `hooks.SessionStart` に、セッションを開くたびに候補を集めて要約を文脈に渡すフックを置く。本体は `scripts/session-start.mjs` で、フックはエンジンが無ければ入れ方を言うだけの1行である。1行の正本は `scripts/new-instance.mjs` の `HOOK` で、新しいインスタンスにはこのスクリプトが書く（3.3）。

### 2.3. スクリプトの呼び方

インスタンスのフォルダを作業ディレクトリにして `node ~/.claude/skills/assistant/scripts/<名前>.mjs` で呼ぶ。スクリプトは作業ディレクトリから上へたどって `assistant.json` を探す。見つかったフォルダが git の作業場（worktree。Orca や pj が開く作業場）の中なら、本体の同じ位置のフォルダを使うので、today.md・`data/` はどの作業場から回しても本体に書かれる（`scripts/lib/instance.mjs`）。別の場所から呼ぶときは環境変数 `ASSISTANT_INSTANCE` にインスタンスのフォルダを入れる。

- `collect.mjs`：候補を集めて `data/candidates.json` に書く。Gmail の下書きと、受信トレイ・下書き・予約送信の状態（`gmail.drafts`・`mailState`）も入る
- `session-start.mjs`：開始時のフックの本体（Apple Notes の取り込みと `collect.mjs`）
- `evidence.mjs`：前回の today.md の各項目に、その後に起きたことの印を付ける
- `check-today.mjs`：today.md の各項目が済んでいないか、台帳の参照がずれていないか、書き方（1 action 80文字以内・他人ボールの節なし等。`docs/design.md`「今日の一覧の書き方」）に沿うかを点検する
- `check-names.mjs`：today.md の人名の漢字が一次ソースにあるかを点検する（`features.checkNames`）
- `predictions.mjs`：今日の見立ての根拠の入力を出す（`signals`）、見立てを控える（`record`）、翌朝に実績と突き合わせる（`check`）、理由の種類ごとの当たり率を出す（`report`）（`features.forecast`）。`lib/forecast.mjs` が見立ての節の書式の正本、`lib/csv.mjs` が控えの CSV の読み書き
- `close-items.mjs`：済んだ台帳の行を閉じて退避し、commit・push する。閉じた行を `data/closed.csv` に控える（答え合わせの実績）
- `linkify-today.mjs`・`dispatch.mjs`：pj リンクと作業の振り分け（`features.pjLinks`）
- `doc-2w.mjs`：予定表の2週間分を作業用の文書へ転記する。締切のタスクは各日の先頭に入れる
- `deadline-tasks.mjs`：today.md に載った外部の期日（締切の節と「やること」）を Google Tasks のタスクにする（`deadlineTasks`）
- `doc-log.mjs`：作業用の文書の前日分を記録用の文書へ移す
- `doc-done.mjs`：やったことを作業用の文書へ書く（`features.done`。`features.doneDoc` が false なら控えだけ）。書いた行を `data/done-YYYYMMDD.txt` に控える（答え合わせの実績）
- `doc-remove.mjs`・`doc-migrate.mjs`：作業用の文書の行を台帳へ移し、文書から消す
- `notes-to-doc.mjs`・`notes-remove.mjs`：Apple Notes の捕捉用のノートを作業用の文書へ移す（`features.appleNotes`）。Notes の読み書きは `lib/notes.mjs` が小さなアプレットに任せる（5.1）
- `notice-done.mjs`：勤務先への連絡をチャットや口頭で済ませた日を `attendance-notices.csv` に残す
- `mail-file-push.mjs`：ファイルのメール（`mailFiles`）のうち `doc` を持つものを、書き出した端末から Google ドキュメントへ写す。Outlook を読める端末と today.md を作る端末が違うときに使う
- `mail-autopilot.mjs`：受信メールの自動処理。起動されるたびに、受信トレイの印の無い通を古い順に片付けて終わる。既定は試運転（判断だけで、メールに触らず、Chat にも送らない）で、`--live` で本番（`features.mailAutopilot`）。扱いと状態の持ち方は同ファイルの冒頭、部品は `scripts/mail/`（メールの層の Gmail と Outlook、規則の照合、判断、Chat）。返信の下書きと Claude での作業はまだ持たない
- `open-today.mjs`：today.md を最新にして（fast-forward。追随できなければ止まる）から開く。別の端末が作った today.md を古い clone で開かないため（`docs/daily-and-update.md`「8. 別の端末で開く」）
- `headless.mjs`：無人の入口。朝の一式（`init`）、日中の更新（`update`）、起動引数の確認（`check-launch`）、ロックと今日の進み具合を見る（`status`）、インスタンスと台帳のリポジトリを追随する（`sync`）。`docs/daily-and-update.md`「7. 無人の入口」
- `auth-google.mjs`：Google の資格情報を取る（3章）
- `new-instance.mjs`：新しいインスタンスの骨組みを書く（3.3）。これだけはインスタンスの外から、フォルダを引数で渡して呼ぶ
- `ledgers.mjs`：台帳を探し、返事待ちの行を読む。インスタンスの外の道具（受信メールの自動処理など）も import するので、設定を読まない。関数の形を変えるときは、import している道具も直す

## 3. 導入

### 3.1. エンジン

claude-toolkit を clone して `install.py` を流す（claude-toolkit の README「インストール」）。`~/.claude/skills/assistant` にエンジンが置かれる。

- 更新は claude-toolkit の pull で届く。symlink で置く端末（Mac・Linux）は pull だけで効き、コピーで置く端末（Windows）は `install.py` の再実行が要る
- 配布パッケージの submodule として claude-toolkit を持つ端末では、submodule の参照先が進んだときに届く

### 3.2. 資格情報

Google の API を読む資格情報は、設定の `credentialDir` のフォルダに置く。

1. OAuth のクライアントを用意する。種類は「デスクトップ アプリ」。作り方は claude-toolkit の [skills/mcp-setup/references/google-cloud-oauth-setup.md](../mcp-setup/references/google-cloud-oauth-setup.md)。組織で1つ作って配ってもよい。ダウンロードした JSON を `credentialDir` に `oauthClient` の名前（既定 `credentials.json`）で置く
2. インスタンスのフォルダで、アカウントごとに資格情報を取る。権限は使う機能に合わせて並べる

```bash
node ~/.claude/skills/assistant/scripts/auth-google.mjs .google-work.json documents calendar.readonly gmail.readonly --hint taro@example.com
```

3. 取ったファイルの名前を `assistant.json` の各項目の `credential` に書く

使う権限の目安：作業用の文書・記録用の文書は `documents`、予定表は `calendar.readonly`、Gmail は `gmail.readonly`、締切のタスクは `tasks`。資格情報のファイルは git に入れない。

### 3.3. インスタンス

1. インスタンスのリポジトリを作る。持ち主は使い手にし、private にする（today.md にメールの件名と予定の題名が載る）。GitHub なら `cd <置き場> && gh repo create <インスタンス名> --private --clone`（置き場とインスタンス名は使い手が決める。例：`~/Projects/<インスタンス名>`）
2. 骨組みを書く：`node ~/.claude/skills/assistant/scripts/new-instance.mjs <置き場>/<インスタンス名> --account <使い手のアドレス>`。`assistant.json`・`AGENTS.md`・`.gitignore`・開始時のフックを、無いものだけ書く。それぞれの理由はスクリプトの冒頭
3. 資格情報を取る（3.2）。骨組みの設定は、1つのファイル `.google-work.json` に `documents calendar.readonly gmail.readonly` を持たせる前提
4. 作業用の文書と記録用の文書を、使い手の Google ドライブに Google ドキュメントで1つずつ作る。作業用の文書には見出し1の行 `# Capture`・`# Backlog`・`# 2w Schedule`・`# Sink` をこの順に置く（`docs/design.md`「作業用の文書のゾーン」）。それぞれの ID（URL の `/d/` と `/edit` の間）を `workDoc.id`・`logDoc.id` に入れる
5. 設定を見直す（4章）。台帳を読む範囲（`ledgers.roots`・`ledgers.exclude`）と、送信済みから除く自動通知の件名。`features` は空から始め、使う機能だけを足す
6. 確かめる：インスタンスのフォルダで `node ~/.claude/skills/assistant/scripts/collect.mjs` が警告なしで終わり、`data/candidates.json` に予定・Gmail・台帳が入ること。`doc-2w.mjs`（既定は dry-run）が転記する行を出すこと
7. commit・push し、そのフォルダで claude を開いて「init」と言う。Orca を使うなら、リポジトリを登録すると「＋」から作業場を作れる（claude-toolkit の `tools/orca`）。初回は前回の today.md が無いので、台帳の未処理の行をすべて1件ずつ確かめ、時間がかかる

## 4. 設定

### 4.1. 書き方

インスタンスの `assistant.json` に書く。既定値の正本は `scripts/lib/instance.mjs` の `DEFAULTS`。1段目の項目がオブジェクトなら、書いた鍵だけが既定値を上書きする。

項目を足すときは、今の設定のままで動く既定値を `DEFAULTS` に足す。使い手が設定を直さなくても改良が届くようにするため。既定値を置けない項目（文書の ID など、他人の文書を書き換えかねないもの）は、使うスクリプトが起動時に項目の名前を出して止まる。

### 4.2. 項目

- `name`（既定 インスタンスのフォルダの名前）：インスタンスの呼び名。依頼文・開始時の文脈・台帳を閉じたときの記録とコミットに使う。worktree で動いてもフォルダの名前に引きずられないよう書いておく
- `workDoc`（必須）：作業用の文書。`id`（Google ドキュメントの ID）、`credential`（書き込める資格情報のファイル名）、`name`（呼び名。メッセージと見出しに使う。既定「作業用の文書」）
- `logDoc`（`doc-log.mjs` を使うなら必須）：記録用の文書。`id`・`credential`・`name`（既定「Log」）
- `calendars`（既定 空）：予定表の並び。各要素は `label`（表示名）、`credential`（calendar.readonly を持つ資格情報）、`calendarId`（既定 `primary`）。複数あれば1つの並びにまとめる
  - Google の API で読めない予定表は、別の道具が書き出したファイルで渡せる。要素を `type: "file"`・`path`（インスタンスからの相対か `~/` で始まる絶対）・`maxAgeHours`（既定 24。これより古いと警告）にする。ファイルの形と、無いときに飛ばす扱いは `scripts/lib/calendars.mjs` の冒頭。Outlook の予定表などに使う
- `workplaceTitles`（既定 空）：予定ではなく勤務場所の記載として扱う予定の題名（完全一致）。「`<拠点> (オフィス)`」の形は挙げなくても勤務場所として扱う（`docs/design.md`「空き時間の判定」）
- `mailFiles`（既定 空）：Gmail の API で読めないメールボックスを、別の道具が書き出したファイルで渡す。各要素は `label`・`path`（インスタンスからの相対か `~/` で始まる絶対）・`maxAgeHours`（既定 24。これより古いと警告）。書き出す端末と today.md を作る端末が違うときは `doc`（Google ドキュメントでの受け渡し。書き出す端末で `mail-file-push.mjs` を流す）、返事が抜けてはならないメールボックス（部署の代表アドレス）には `cover` を足す。ファイルの形と `doc`・`cover` の書き方は `scripts/lib/mail-files.mjs` の冒頭。`collect.mjs` は `candidates.json` の `mailFiles` に入れるだけで、返事待ちの照合・`evidence.mjs`・`check-today.mjs` は Gmail だけを見る（`check-today.mjs` は `cover` の通の載せ漏れだけを見る）。Outlook のメールなどに使う
- `gmail`（既定 なし）：Gmail。`account`（リンクの authuser に入れるアドレス）、`credential`、`sentExcludeSubjects`（送信済みから除く自動通知の件名の並び）。無ければ inbox・送信済み・返事待ちの返事を見ない
- `ledgers.roots`（既定 `["."]`）：台帳を探す場所。`~/Projects` からの相対で、`"."` は全体
- `ledgers.exclude`（既定 空）：`roots` の下でも読まない場所。`~/Projects` からの相対。使い手の仕事でない台帳（環境整備の積み残しなど）を外す
- `decisions.log`（既定 無し）：一覧を見る画面が書く判断の記録（jsonl）。あれば、画面で「済んだ」「不要」とした行を朝の処理が台帳に反映する（`docs/design.md`「画面の判断を台帳へ」）。`hush` の印の付いた記録の文は、`data/private-log.jsonl` から戻す
- `features`（`todayFile` と `doneDoc` のほかは、既定 false）：使い手によって使わない機能
  - `appleNotes`：Apple Notes の捕捉用のノートの取り込み（Mac のみ）
  - `done`：やったことの記録（`doc-done.mjs`）
  - `doneDoc`（既定 true）を false にすると、やったことを作業用の文書に書かず、`data/done-YYYYMMDD.txt` の控えだけを残す。控えを別の画面で見る使い手向け
  - `sessions`：Claude Code のセッション記録の集計（`sessions.command`）
  - `checkNames`：人名漢字の点検（`check-names.mjs`）
  - `pjLinks`：pj リンクと作業の振り分け（`pjLinks.link`・`pjLinks.open`）
  - `workload`：「やること」に見積を書き、`capacity` に収める点検（`docs/design.md`「業務量」）
  - `forecast`：「今日の見立て」の節と、答え合わせ（`predictions.mjs`。`docs/design.md`「今日の見立て」「記録と答え合わせ」）
  - `fitToday`（既定は無効）は`actionsOnly`と`workload`を併用し、持ち時間を超える候補を折りたたむ。選び方は[本人の行動だけの一覧](docs/design.md#本人の行動だけの一覧)
  - `actionsOnly`（既定は無効）を有効にすると、[本人の行動だけの一覧](docs/design.md#本人の行動だけの一覧)を出す。作業稿は生成端末の`data/`に置く
  - `todayFile`（既定 true）を false にすると、`today.md`を作らず、点検を通った一覧を生成端末の`data/today-view.md`に控えるだけにする。一覧を画面で見る使い手向けで、`actionsOnly`が要る。`open-today.mjs`は使えず、`dispatch.mjs --item`は生成端末だけで動く
  - `mailSections`：「受信トレイ」「下書き」の節（`docs/design.md`「受信トレイと下書きの節」）
  - `mailAutopilot`：受信メールの自動処理の本番（`mail-autopilot.mjs --live`）。試運転はこれが無くても回る
- `appleNotes.title`（既定 `Capture`）：取り込むノートの名前
- `sessions.command`（`features.sessions` なら必須）：セッション記録を集計する道具を呼ぶコマンド。`ctx`（今の文脈の大きさ。10万トークンを超えたら終了コード 2）、`gaps --date <日付>`（作業ログの無いセッションの依頼の文）、`cost --since <時刻> --label <名前> --log <CSV>`（使った時間とトークン）を受けるもの
- `checkNames.sources`（既定 空）：人名漢字の照合に使う名簿のパス。`checkNames.wikiEntities`（既定 なし）：知識ベースの人物ページのフォルダ（frontmatter に `aliases` と `sources` を持つ md）
- `pjLinks.link`・`pjLinks.open`（`features.pjLinks` なら必須）：リンクを作る道具と、プロジェクトを開く道具のパス
- `attendanceNotices`（既定 空）：決まった曜日に働く別の勤務先へ、行けない・遅れる日を連絡したかを見る規則の並び（`docs/design.md`「勤務先への連絡」）。各規則の項目は次のとおりで、既定値の正本は `scripts/notices.mjs` の `RULE_DEFAULTS`
  - `label`（必須）：規則の呼び名。`attendance-notices.csv` の「規則」の列に入る
  - `weekdays`（必須）：対象の曜日（`Tue` のように `routine.json` と同じ書き方）
  - `from`・`to`（必須）：勤務先で働く時間帯。`departBy`（既定 `from`）：そこへ向けて出る時刻。`departBy` から `from` までに重なる予定は「遅れる」
  - `notifyTo`（必須）：連絡する担当者のアドレス。送信済みの照合に使う。`notifyName`（既定「勤務先の担当者」）：today.md に書く呼び名
  - `draftLine`（必須）：連絡の文面の1行。日付の後ろに付く
  - `keywords`（既定 空）：日付を書かずに当日送った連絡を拾う語
  - `skipSides`（既定 `["workplace"]`）：連絡の要らない場所。`conflict-rules.json` の `sides` による予定の場所の判定（`workplace`・`home`・`other`）で言う。`skipPattern`（既定 なし）：連絡の要らない予定の題名
  - `lookaheadDays`（既定 14）：今日から何日先まで見るか
  - 予定の場所の判定に `conflict-rules.json` を使うので、それが無いインスタンスでは警告を出して見ない
- `holidays`：祝日を読む予定表。`calendarId`（既定 Google の「日本の祝日」）、`credential`（既定 `calendars` の最初の Google の予定表のもの）。いまは `attendanceNotices` だけが使う
- `todayLayout`：today.md の構成の上限。`forecastMax`（既定 7。「今日の見立て」の着手する見込み・決めておくことそれぞれの上限）、`inboxMax`・`draftsMax`（既定 各10。「受信トレイ」「下書き」の節の項目数の上限。超えた分は末尾に1行で件数だけ書く）。`docs/design.md`「構成」
- `capacity`：「やること」に載せる量の上限。`dayMinutes`（既定 1080＝18時間。睡眠以外で1日に使える時間）、`days`（既定 2。何日分を載せるか）。`docs/design.md`「業務量」
- `deadlineTasks`：外部の期日を載せる Google Tasks。`credential`（既定 なし＝使わない。スコープ `https://www.googleapis.com/auth/tasks`）、`list`（既定 `締切`。無ければ作る）。タスクは持ち主にしか見えず、共有・公開した予定表に出ない
- `meetingBriefs`（既定 空）：会議の資料の要約の置き場の並び。`~/` で始めてよく、フォルダの名前に `*` を含めてよい（例 `~/work/*/meeting-briefs`）。ファイル名が当日の日付（`YYYYMMDD-`）で始まる md を `candidates.json` の `meetingBriefs` に渡し、today.md の「今日の予定」の会議の行からリンクする（`docs/design.md`「出力」）。要約を作るのはエンジンの外の道具
- `prepPattern`（既定 `講義|講演|レクチャー|発表|セミナー|座長|演者|lecture`）：話す側に立つかもしれない予定の題名の目印。当たった予定は候補で、話す役かは案内の本文で確かめる（`docs/design.md`「1件ずつの完了確認」）
- `headless`：無人の入口（`headless.mjs`。`docs/daily-and-update.md`「7. 無人の入口」）
  - `gmailMcp`（既定 なし＝MCP をつながない）：Claude Code に登録した Gmail の MCP サーバーの名前（`~/.claude.json` の `mcpServers` の鍵）。`search_emails`・`read_email`・`list_drafts`・`create_draft` の名前の道具を持つもの。許すのはこの4つだけ
  - `model`（既定`opus`）と`effort`（省略時はCLIに任せる）は無人のinitとupdateに共通。指定した場合はそれぞれ`--model`と`--effort`で渡す。`headless.mjs check-launch init`または`check-launch update`で、起動や同期をせずに両引数を確認できる。
  - `timeoutMinutes`（既定 55）：打ち切り。呼び手（定期実行）の打ち切りより短くする
- `credentialDir`（既定 `~/.config/gdrive-mcp`）：資格情報のフォルダ。`oauthClient`（既定 `credentials.json`）：OAuth のクライアント
- `archiveScript`（既定 `~/.claude/scripts/archive-action-items.py`）：閉じた行を退避する道具
- `mailAutopilot`：受信メールの自動処理（`mail-autopilot.mjs`）
  - `mailboxes`（必須）：扱うメールボックスの並び。仕事と私用のように1人が複数を持つときは並べ、1回の起動で順に扱う。各要素の `label`（必須）は Chat の文面と `data/mail-autopilot/<label>/` に使う名前。Gmail は `{ "label": …, "type": "gmail", "credential": …, "account": … }`（試運転は gmail.readonly、本番は gmail.modify と gmail.labels の資格情報）。Outlook は `{ "label": …, "type": "outlook", "mailctl": <mailctl.ps1 のパス> }`（まだ無い。`scripts/mail/outlook.mjs` の冒頭）。`rules`・`sinceDays`・`limit` を書けば、そのメールボックスだけ下の値を上書きする。1つが開けなくても、残りは扱う
  - `owner`（既定 なし）：判断のプロンプトに渡す使い手の説明。役職・業務・宛先の傾向を数行で書く
  - `rules`（既定 `mail-rules.json`）：使い手が承認した規則。書き方は `scripts/mail/rules.mjs` の冒頭。判断が「アーカイブしてよさそう」とした形は、形ごとに1回だけ Chat で問い、案を `data/mail-autopilot/<label>/rule-proposals.json` に溜める。承認されたら案をこのファイルへ移す
  - `guidance`（既定 `mail-guidance.md`）：判断に添える使い手の方針。無くてよい
  - `marks`：印の名前。`done`（既定 `秘書/済`）・`archived`（`秘書/自動アーカイブ`）・`attention`（`秘書/要対応`）・`ask`（`秘書/確認`）。Gmail ではラベル、Outlook では分類項目
  - `chat.webhookEnv`（既定 なし＝送らない）：問いと失敗を送る Google Chat の Webhook の URL を `CHAT_WEBHOOK_URL=` で持つファイル。`chat.hideSensitive`（既定 true）：人事・研究対象者の件の用件を Chat に出さない。使い手の組織の中のスペースなら false にしてよい
  - `model`（既定 Sonnet の medium）：判断に使うモデル
  - `sinceDays`（既定 14）・`limit`（既定 20）：何日前の受信まで見るか、1回に何通扱うか

パスは `~/` で始めてよい。

### 4.3. 例

```json
{
  "name": "planner",
  "workDoc": { "id": "<Google ドキュメントの ID>", "credential": ".google-work.json", "name": "ToDo" },
  "logDoc": { "id": "<Google ドキュメントの ID>", "credential": ".google-private.json", "name": "Log" },
  "calendars": [{ "label": "勤務先", "credential": ".google-work.json" }],
  "gmail": { "account": "taro@example.com", "credential": ".google-work.json" },
  "ledgers": { "roots": ["work"] },
  "features": { "done": true }
}
```

## 5. 動作環境

### 5.1. 共通

- Node.js 18 以上（`fetch` を使う）。外部のパッケージは使わない
- Mac と Windows で動くように書く。ホームは `os.homedir()` で取り（PowerShell では `HOME` が未定義のことがある）、パスは `path.join` で組む。today.md と台帳の参照に出すパスは Windows でも `/` で区切る。開始時の収集は bash と jq に頼らない
- `features.appleNotes`・`features.pjLinks` は Mac だけで動く
- `features.appleNotes` の Notes の読み書きは、エンジンが初めて使うときに `~/Library/Application Support/assistant/AssistantNotes.app` を作って任せる。その端末で一度、AssistantNotes に Notes の操作を許す画面が出る。許可はアプレットに付くので、端末のアプリ・定期実行・node の更新のどれから呼んでも効く。理由は `scripts/lib/notes.mjs` の冒頭

### 5.2. Windows

- Node.js は `winget install OpenJS.NodeJS.LTS` で入れる。入れる前から開いていたターミナルと Claude Code には PATH が届かないので、開き直す
- 開始時のフックは sh の書き方の1行（2.2）。Claude Code は Windows ではフックを Git Bash で動かすので、Git for Windows が要る
- `close-items.mjs` は `archiveScript` を Python で呼ぶ。Windows では `python` を呼ぶ（Python の公式の導入は `python3` を作らない）
- エンジンはコピーで置かれるので、claude-toolkit を pull したら `install.py` を流し直す（3.1）
- 確かめていないこと：Windows での開始時のフックの実行、init と update の通し、`close-items.mjs` の Python の呼び出しと、参照のパスの `/` の区切り。Windows の使い手が初めて流すときに確かめ、この節を直す

## 6. 改良するとき

- エンジンのフォルダには実行の出力を書かない。スクリプトが書くのはインスタンスのフォルダだけにする
- 設定の項目を足すときは、`scripts/lib/instance.mjs` の `DEFAULTS` に今の設定のままで動く既定値を足し、4章に書く。既定値を置けない項目は `need()` で止める
- 使い手によって使わない機能は `features` で切る。手順書を使い手ごとに分けない
- `features` に機能を足したら、同じ作業の中で、ほかのインスタンスの持ち主の台帳へ「この機能を使うか」の1行を起こす。既定で切ってあるので、知らせないとほかの使い手には届かない。使うかは、その台帳を次に開いた人が決める
- `scripts/ledgers.mjs` はインスタンスの外の道具も import する。設定を読む処理を入れず、関数の形を変えるときは import している道具も直す
- 直したら、使い手のインスタンスで `collect.mjs --stdout` を直す前と後で流し、意図しない差が無いことを確かめる（実行時刻で変わる空き時間の分数などは除く）
- このフォルダは公開される。使い手の仕事と生活の出来事（誰の何の予定・案件で何が起きたか）は書かない。決まりの理由は一般論で書く。仕組み自身の失敗（読み違い・漏れ）は、使い手の仕事の中身に触れずに書いてよい。人名・組織名・端末名・アカウントは例でも実在のものを使わない
- 作業ログと、決まりの元になった出来事の記録は、このフォルダの外（使い手の private の置き場）に書く
