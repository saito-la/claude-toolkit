# Box と Dropbox

作成日：2026-12-12
改訂日：2026-12-12

BoxのURL・ファイル、Dropbox を扱うときに読む（`instructions/scenes.md` の索引から）。2026-12-12に `instructions/tools.md` から移した。

## 1. Box ファイルへのアクセス

Box URL（`*.app.box.com/file/<ID>`）は **WebFetchで読まず `box`（`tools/box`）で読む**（`box <アカウント> get files/<ID>`・`box <アカウント> download <ID> <保存先>`）。WebFetch は OAuth2 認証を通れずログインページへ飛ばされる。docx 等はダウンロード後に `pandoc -t markdown` で読む。

**`box <アカウント> <コマンド>` で扱い、アカウントを毎回名指しする。** 設定済みは `box accounts`、追加は `box login <アカウント>`（テナントにOAuth 2.0のPlatform Appが要る）。共有の既定アカウントを持たずトークンはアカウントごとのファイルなので、同時に動かしてもsshからでもよい。使い方の正本は `tools/box/README.md`。

Box CLI（npmの `@box/cli`）は新しく使わない（並行に動くと全アカウントの設定を空で上書きする。理由は同README）。同じ `box` の名前なので1台に両方を置かない。

## 2. Dropbox へのアクセス

**Dropboxは自前実装のMCPサーバー（`dropbox-personal` 等）だけを使い、「claude.ai Dropbox」（Dash、`mcp__claude_ai_Dropbox__*`）は使わない。** 接続済みと表示されても動かないので、繋がって見えることを根拠に呼ばない。繋がらなければDashへ迂回せず、claude-toolkitの `tools/dropbox-mcp/README.md`「接続の不具合」で自前実装を直す。
