# claude-toolkit

Claude Code用の汎用Skill・規約集。プロジェクト非依存のツール群。

## 収録規約

`conventions/` は「どの組織・どの案件でも通用する作業規約」を置く。Claude Code から `~/.claude/conventions/<name>.md` として参照される前提で書き、個人・組織固有の絶対パス・実名・内部文書の節番号は含めない。

| 規約 | 内容 |
|---|---|
| [living-doc-structure](conventions/living-doc-structure.md) | mdの書き方（見出し・章番号・日付・URL・相対リンク）と、生きた文書（`overview.md` 等）の構成。見出しは名詞句のみ・連番は1始まり・履歴を本文に溜めない |
| [action-items-convention](conventions/action-items-convention.md) | `action-items.md` の運用と完了項目のアーカイブ |
| [sop-manual-authoring](conventions/sop-manual-authoring.md) | SOP・手順書・業務マニュアルの標準構成と記述作法 |
| [spreadsheet-structure](conventions/spreadsheet-structure.md) | スプレッドシート設計（入力層／表示層の分離・tidy table・権限境界でファイル分割） |
| [file-naming-and-folder-hygiene](conventions/file-naming-and-folder-hygiene.md) | 共有ファイル・フォルダの命名と配置 |
| [copy-paste-output-format](conventions/copy-paste-output-format.md) | コピペ前提テキストの出力作法（URL単独行・`.txt`/`pbcopy`） |
| [session-lifecycle](conventions/session-lifecycle.md) | セッションと作業場を閉じてよい時と、残す条件 |
| [session-end-auto-file-move](conventions/session-end-auto-file-move.md) | セッション終了時のテンポラリファイル自動移動ポリシー |
| [email-draft-conventions](conventions/email-draft-conventions.md) | メール返信下書きの起案作法（起案フロー・下書きの単一性・スレッドと引用・宛先の決め方・送信前の確認） |
| [email-address-ledger](conventions/email-address-ledger.md) | 確認済みメールアドレスの索引の持ち方（既定はプロジェクトの `AGENTS.md` に箇条書き・育てば CSV へ） |
| [case-record-single-location](conventions/case-record-single-location.md) | 案件（出張・イベント・治験など）の情報を1案件1フォルダに集める置き場の決め方 |
| [secret-handling](conventions/secret-handling.md) | APIキー・トークン・パスワードを画面にもリポジトリにも出さない扱い方 |
| [numbering-starts-at-one](conventions/numbering-starts-at-one.md) | 人が読む番号は1から始め、0番を作らない |
| [calendar-events](conventions/calendar-events.md) | Google Calendar の予定の場所の欄・作業の備忘を予定にしない・終日の予定を「予定あり」にする |

配置は `install.py` が行う（下記「インストール」）。`instructions/principles.md` を `~/.claude/CLAUDE.md` から読み込むと、その「作業種別ごとの規約」の節に従って、Claude が作業種別に応じて読みに行く。

### メール規約の使い方

メール関連の3ファイルは役割が分かれている。**Claude がどの場面でどれを読むか**で覚えるのが早い。

- **`email-draft-conventions.md`（配布物）** — 返信の下書きを作るときの作法。誰にでも当てはまる部分だけが入っている。送信は本人の明示の指示があるときだけ・推敲で下書きを増やさない・引用を刈り込まない、といった規律
- **`email-draft-conventions-local.md`（自分で作る）** — 自分の文体。宛名の敬称・挨拶・結び・署名・「初稿から何を削るか」。**このファイルは配布物に含まれない**ので、上流を `git pull` しても上書きされない
- **`email-address-ledger.md`（配布物）** — 「誰のアドレスが何か」を確定するたびにプロジェクトの `AGENTS.md` へ書き足す運用。メール検索は人名ではなくアドレスで絞らないと同姓同名・引用スニペットで取り違えるため

**使い込むほど価値が出るのは後者2つ**——つまり `-local` の文体ファイルと、各プロジェクトの台帳。ここが自分の資産として溜まる場所で、配布物側（この 2 ファイル）は誰が使っても同じ内容のまま更新されていく。

**育て方は次の3つの往復に尽きる。**

1. **初回に文体ファイルの初版を作る。** 推測で書かず、自分の送信済みメール直近数十通を Claude に走査させ、実際に使っている宛名・挨拶・結び・署名を数えさせる。一般的なビジネスメールの定型に寄せると実態より丁寧になり、毎回直すことになる。ある利用者の実測では、宛名の敬称は「先生」21件・「さん」19件・「様」3件で、一般的な既定である「様」がほぼ使われていなかった
2. **Claude の初稿を直したら、何を削ったかを1行足す。** 「相手が文脈を共有している社内通知では、理由説明を削って結論だけ書く」「面談前に確認事項リストを送らない——相手の負荷になり面談の主目的をぼかす」といった調子で、削った理由まで書く。次の初稿がそこから始まる
3. **メール検索で新しいアドレスを確定したら、その場で台帳へ追記する。** セッション末にまとめると取りこぼす。1行 `` `tanaka@example.co.jp` `` — 田中一郎（例社・渉外）2026-07-25確認 で足りる

この規約は、Gmail（MCP 経由）と Outlook（COM 経由）という配管のまったく違う2つの運用が独立に同じ結論へ到達した部分を抽出して作られている。したがって**特定のメールクライアントに縛られない**——自分の環境でどのコマンドを叩くかは、この規約の外側の話になる。

## 収録スキル

**グローバル配置**（`~/.claude/skills/` へ配置し全プロジェクトで発見させる）14件：

| スキル | 内容 |
|---|---|
| [markdown-export](skills/markdown-export/SKILL.md) | markdown → Word(.docx) / PDF 変換 |
| [markdown-to-gdocs](skills/markdown-to-gdocs/SKILL.md) | markdown/docx → Google Docs アップロード＋体裁適用（要・自分のGoogle Cloud OAuthセットアップ） |
| [transcribe-meeting](skills/transcribe-meeting/SKILL.md) | 会議録音 → 議事録3点セット（原文・ケバ取り版・凝縮版）自動生成（要・Gemini APIキー） |
| [mcp-setup](skills/mcp-setup/SKILL.md) | Claude CodeへのMCPサーバー接続・セットアップ手順を案内 |
| [format-prompt](skills/format-prompt/SKILL.md) | 粗いプロンプトを7ブロックの型に整形 |
| [rescue-session](skills/rescue-session/SKILL.md) | API Error で続けられなくなったセッションの JSONL から、指示・報告・ツール実行結果を読める Markdown に回収 |
| [speaker-script](skills/speaker-script/SKILL.md) | 読み原稿の md（1スライド1節・開始の目安の時刻つき）から、iPad で読む読み原稿＋残り時間のタイマーの HTML を作る。デッキの発表者ノートにも同じ md を使える |
| [claude-usage](skills/claude-usage/SKILL.md) | セッション記録から端末ごとの使用時間・VS Code と CLI の割合・並行数・依頼の数・トークンを CSV に書き出し、複数端末分をまとめて集計 |
| [assistant](skills/assistant/SKILL.md) | 秘書の仕組みのエンジン。台帳（`action-items.md`）・予定表・Gmail・作業用の Google ドキュメントから、その日にやることを優先順に並べた today.md を作る。使い手ごとの設定と出力はインスタンスのフォルダ（`assistant.json`）に置き、そこで「init」「update」と言うと動く（要・Google の OAuth クライアント） |
| [pj](skills/pj/SKILL.md) | [共通受付](skills/pj/README.md#共通受付)でClaude・Codex・agyの起動先と会話を選ぶ。worktreeの統合も扱う |
| [survey-answer](skills/survey-answer/SKILL.md) | 官公庁・学会などの実態調査・アンケートに、組織の資料から回答案を作り、資料で埋まらない設問は照会メールの下書きにし、確認を取ってから入力・送信して控えを残す。組織ごとの情報源の対応はプロジェクト側の文書に持つ |
| [agents-md-migrate](skills/agents-md-migrate/SKILL.md) | プロジェクトの指示ファイルを `CLAUDE.md` から `AGENTS.md`（Claude Code・Codex・agy が共通に読む名前）へ移す。計画を見せてから git mv・リンクの書き換え・コミットまで行う |
| [notes-send](skills/notes-send/SKILL.md) | まとめ・行程・チェックリスト・md を、iPhone で読みやすい文字の大きさの Apple Notes のノートにして送る。プレビューで確認を取ってから送り、読み戻して確かめる（macOS のみ） |
| [pdf-excerpt](skills/pdf-excerpt/SKILL.md) | 既存の PDF からページをそのまま抜き、読む所に黄色の印を付け、表紙と目次を付けて1本の PDF にまとめる。主張の出典を原資料のページで見せるときに使う。設定の JSON から作り直せ、外に出せない資料を除いた版も同じ設定から作れる |

**用途が特定の業務に閉じるもの**（これも `install.py` が `~/.claude/skills/` へ置く）5件：

| スキル | 内容 | 使う場面 |
|---|---|---|
| [email-to-calendar](skills/email-to-calendar/SKILL.md) | 開催案内メールから日時・場所・URLを抽出しGoogleカレンダーへ登録。差出人別ルールを自己蓄積し継続利用で精度向上（要・`RULES.example.md`を`RULES.md`にコピー） | 秘書業務を行うプロジェクト（例：CRPC秘書業務） |
| [schedule-reply](skills/schedule-reply/SKILL.md) | 日程調整メール(tonton/調整さん/よていくん)にGoogleカレンダーの空きで自動回答（要・個別セットアップ、上級者向け） | 同上 |
| [meishi-rename](skills/meishi-rename/SKILL.md) | 名刺スキャンPDFのファイル名をOCR結果から整形 | 名刺整理を行うプロジェクト |
| [person-research](skills/person-research/SKILL.md) | 人物調査URLからレジストリを横断調査し根拠付きレポートを作成 | 面談の前などに人物を調べるとき |
| [monthly-claude-report](skills/monthly-claude-report/SKILL.md) | AI活用の月次報告（端末の Claude Code の使い方を月1回まとめて組織の Box に置く定期実行）を手で動かす・状態を見る。本体と組織の設定の書き方は [tools/monthly-report](tools/monthly-report/README.md) | 組織でメンバーの AI 活用を月次で共有するとき |

## インストール

```bash
git clone <このリポジトリ> ~/claude-toolkit
python3 ~/claude-toolkit/install.py
```

`install.py` が `~/.claude/` へ配置し、`settings.json` に `statusLine` を追記する（既に設定済みなら壊さない）。POSIX では symlink、Windows では権限の都合でコピーになる。

何を配置するかは `install.py` 冒頭の「配置するもの」が正本。`hooks/` の中身と登録のしかたは [hooks/README.md](hooks/README.md) が正本。同じフックを Codex と `agy` でも動かすときに揃わない点と、エージェントの版が上がったら測り直す項目は [hooks/AGENT-GAPS.md](hooks/AGENT-GAPS.md)。

配置後、Claude Codeが会話の文脈（「Wordにして」「PDFにして」等）から自動的にスキルを発見する。`instructions/` だけは置くだけでは読まれず、`~/.claude/CLAUDE.md` に `@instructions/<名前>` があって初めて効く。CLAUDE.md が無ければインストーラが @行を書いて作り、あれば足りない行を表示する。

### 更新

```bash
git -C ~/claude-toolkit pull
python3 ~/claude-toolkit/install.py
```

**冪等で、消えたものが消える。** 何を配置したかを `~/.claude/.wired-by` に記録しておき、次回そこに無いものを撤去する。上流で廃止したスキル・規約が端末に残り続けることがない。ユーザーが自分の実体に差し替えたファイルは撤去せず残す。何が起きるかだけ見たいときは `--dry-run`。

symlink 配置なら中身の更新は `git pull` だけで反映される（再実行が要るのは、スキルの増減があったときと、コピー配置の Windows）。

**正本はこのリポジトリで、`~/.claude/` は配置先である。** 配置物を直したくなったら、このリポジトリのファイルを直して commit & push する。symlink 配置の端末では `~/.claude/<名前>` を編集しても同じ実体に当たるが、**そこで止めると次の `git pull` や `git submodule update` で消える。** コピー配置の Windows では `install.py` の再実行で上書きされる。どちらも失敗せず静かに消えるので、消えたことは次に読もうとしたときまで分からない。

実際に 2026-08-29、`guides/SESSION-END.md` へ足した段が push されないまま消え、2週間ぶん気づかれなかった。**`~/.claude/` 配下の配置物を編集したセッションは、終了時に配布元の commit & push まで済ませる**（`~/.claude/.wired-by` に名前があるファイルが配置物）。

### 配布リポジトリから呼ぶ場合

**配置ロジックはこのリポジトリの `install.py` が唯一の実装。** 配布側は置き方を書き直さず、submodule として抱えた本スクリプトを呼ぶ。

```bash
python3 vendor/claude-toolkit/install.py --label "<配布元の名前>"
```

主なオプションは `--root`（配布元。既定は本スクリプトの位置）・`--mode symlink|copy`・`--no-settings`（呼び出し側が `settings.json` を管理する場合）・`--force`・`--dry-run`・`--git-default-branch NAME`。

`--git-default-branch NAME` は `git config --global init.defaultBranch NAME` を当てる。指定しなければ git には触らない。既に global へ別の値が入っているときは上書きせず、その旨だけ出す。

`git init` が作る最初のブランチ名は、Git の組み込み既定と Git for Windows のインストーラがどちらも `master`、GitHub 上で作ったリポジトリは 2020-10 以降 `main` で、5年ぶん食い違ったままになっている。設定しない端末があると、そこで `git init` したリポジトリだけ名前が変わる。手元では何も起きず、ブランチ名を書いた URL が別のリポジトリに対して 404 を返して初めて表面化する。

1台のマシンに配布元が複数ある場合（正本 clone と、配布リポジトリの submodule が同居する場合）、**後から走った別の配布元による上書きは中止される。** 参照先が配布用スナップショットへ倒れると、正本を編集しても submodule を bump するまで反映されなくなるため。意図した切り替えなら `--force`、動作確認なら `HOME=$(mktemp -d) python3 install.py` でホームを分ける。

次の2つは、配置のあとに個別のセットアップが要る。

- `schedule-reply` は Google Calendar/Gmail への書き込み・自動送信を伴うため、配置後も `skills/schedule-reply/scripts/README.md` に沿った個別セットアップ（`config.json`作成・Google認証・Playwright）が別途必要。
- `email-to-calendar` は初回のみ `skills/email-to-calendar/RULES.example.md` を同ディレクトリの `RULES.md` にコピーして使い始める（差出人別ルールが蓄積されるファイルのため`.gitignore`済み）。

## 複数のエージェントとの併用

Codex CLI・Antigravity CLI（`agy`）などを Claude Code と同じ指示・スキル・検査で使うための原則と移行の手順は [guides/MULTI-HARNESS.md](guides/MULTI-HARNESS.md) が正本。`install.py` が `~/.claude/MULTI-HARNESS.md` に置く。

## 依存関係

- `markdown-export`：pandoc, python-docx, lxml, pymupdf, Google Chrome（PDF生成）
- `markdown-to-gdocs`：Node.js, 自分のGoogle Cloud OAuthクライアント（詳細はSKILL.md参照）
- `transcribe-meeting`：google-genai, ffmpeg/ffprobe, Gemini APIキー（詳細はSKILL.md参照）
- `mcp-setup`・`format-prompt`・`meishi-rename`・`person-research`：追加依存なし（`person-research`はWebFetch/WebSearch・Agentツールを使用）
- `schedule-reply`：Node.js, Playwright, 自分のGoogle OAuth認証情報（詳細はSKILL.md参照）
- `email-to-calendar`：Gmail/Calendar MCPツール（環境に設定されたもの）。追加ソフトウェア依存なし
- `pdf-excerpt`：pymupdf
- `speaker-script`：Python 3 の標準ライブラリだけ。画面は外部の読み込みの無い1枚の HTML

## その他のツール

Skill（自動発見）ではなく、個別にセットアップして使うツール。

| ツール | 内容 |
|---|---|
| [orca](tools/orca/README.md) | 複数のエージェントを並べて動かす Orca の入れ方（管理者権限の無い Mac・Windows を含む）・画面での設定・リポジトリの登録。秘書の bot（Orca Bots）の作り方とスマホからのつなぎ方は [bots.md](tools/orca/bots.md)、Claude のアカウントの切り替えと設定の置き場は [accounts.md](tools/orca/accounts.md) |
| [claude-chrome](tools/claude-chrome/README.md) | AI が操作する Chrome を人の Chrome と分けて起動する macOS の口（`~/.local/bin/claude-chrome`）。CDP で接続でき、Dock のアイコンに AI の印とプロファイル名が付く |
| [dropbox-mcp](tools/dropbox-mcp/README.md) | Dropbox の MCP サーバーの自前実装。ダウンロードはディスクへ保存し、会話にはパス・サイズ・sha256 だけを返す |
| [statusline](tools/statusline/README.md) | Claude Codeのターミナル下部に使用状況（コンテキスト・レート制限・作業フォルダ・アカウント）を表示 |
| [gmail-message-id-bookmarklet](tools/gmail-message-id-bookmarklet/README.md) | Gmailで開いているメールのMessage-IDをクリップボードにコピーするブックマークレット（Claudeにメールを一意に伝えるため） |
| [title-url-bookmarklet](tools/title-url-bookmarklet/README.md) | 現在開いているページの「タイトル + 改行 + URL」をクリップボードにコピーするブックマークレット |
| [copy-box-path-bookmarklet](tools/copy-box-path-bookmarklet/README.md) | Box.comのファイル/フォルダページで「Box内フォルダパス + URL」をコピーするブックマークレット（Box以外のページではTitle and URLと同じ動作にフォールバック） |
| [rtk](tools/rtk/README.md) | 2026-08-01に廃止。bash出力が静かに別内容へ置き換わり誤った集計を生む障害のため。2026-07-27〜08-01に導入した人は削除手順を参照 |

ブックマークレット3件は [GitHub Pages: bookmarklets](https://saito-la.github.io/claude-toolkit/) からドラッグ&ドロップでインストールできる（手動貼り付け手順は各ツールのREADME参照）。
