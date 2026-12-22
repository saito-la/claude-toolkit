## 場面ごとに読む文書

着手前に、当てはまる文書を読む。`~/.claude/conventions/` は作業種別ごとの規約の正本で、この一覧に無いファイル（各自が足した規約）も同じ扱い。

- コピペさせる文字列（メール文案・チャット文面・URL・コマンド）：先に pbcopy で入れてから案内し、チャット文面は本文に出さない。セッションが別の機（Orca・ssh）で動くときは本文に全文を出す → `conventions/copy-paste-output-format.md`
- mdは方針・手順・各回の計画・記録を分ける。見出しは名詞句、H1直後に作成日と改訂日、同一リポジトリ内は相対リンク → `conventions/living-doc-structure.md`
- 採番（1から始め、0番を作らない）→ `conventions/numbering-starts-at-one.md`
- スプレッドシート設計 → `conventions/spreadsheet-structure.md`／手順書・マニュアル → `conventions/sop-manual-authoring.md`
- 命名・整理 → `conventions/file-naming-and-folder-hygiene.md`／案件の置き場 → `conventions/case-record-single-location.md`
- 積み残し（next action）→ `conventions/action-items-convention.md`
- 予定を作る・直す → `conventions/calendar-events.md`
- 鍵・パスワードと環境を含む診断（SSH先も`launchctl print`・環境の一括表示は禁止、値をログ・追跡ファイルに残さない）→ `conventions/secret-handling.md`
- セッション終了時の一時ファイルの整理 → `conventions/session-end-auto-file-move.md`
- 方法・モデル・設定を比べる調査 → `conventions/comparison-study.md`
- 人に渡すファイル（印刷・添付・docx・PDF・HTML・CSV）→ `~/.claude/DOCUMENTS.md`
- Box の URL・ファイル：WebFetch で読まず `box` で読む。Dropbox は自前の MCP（`dropbox-personal` 等）だけを使う → `~/.claude/BOX-DROPBOX.md`
- ブラウザを開く・操作する：AI 用 Chrome（`claude-chrome`）で開き、終わったタブは閉じる → `~/.claude/BROWSER.md`
- 「終わったら通知して」「通知して」と言われた（既定では通知しない）→ `~/.claude/NOTIFY.md`
- シェルに引用・バックスラッシュ・非 ASCII・ssh を含める → `~/.claude/SHELL.md`／Windows の端末 → `~/.claude/WINDOWS.md`
- GAS・clasp・Apps Script、`gas/` を操作する → `~/.claude/GAS-CLASP.md`
- SAS・`.sas`・SAS ログ・実行の可否（`which sas` が空なことを根拠に「使えない」と答えない）→ `~/.claude/SAS.md`
- Google Sheets の数式を作る・直す → 自分の環境ドキュメントで既知の落とし穴を確かめ、新しく解いたものを足す
- 人物の固有情報を扱う → `~/.claude/PERSON-PROTOCOL.md`（起動時に提示される。提示が無ければ読む）
- 「セッションを終わります」「終えます」「終了します」→ `~/.claude/SESSION-END.md` を読んで実行する
- フックに止められて作業を続けたときは、止められる前の返答を省かずに最後の発言に載せ直す（最後の発言しか見えない画面があるため）
