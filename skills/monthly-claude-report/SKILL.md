---
name: monthly-claude-report
description: 「月次報告を作って」「月次報告の状態を見て」。AI活用の月次報告を作り直す、組織の Box に置き直す、新しく入れる。ふだんは自動で動くので呼ばなくてよい。
argument-hint: "[--status | --month YYYY-MM [--force] | --no-upload]"
---

# monthly-claude-report

AI活用の月次報告は、`register.py` が登録した定期実行が、毎日 10:00 に前月の分を確かめて自動で作り、Box に置く。このスキルは、その同じ処理を手で動かすためのもの。仕組み・組織の設定（profile）・載せる範囲は claude-toolkit の `tools/monthly-report/README.md` が正本。

1. 各自の設定 `~/.config/*/monthly-report.json` を探す（Windows は `%USERPROFILE%\.config\*\monthly-report.json`）。`run`（run.mjs の場所）と `profile`（組織の設定）を読む
   - 1つも無ければ、まだ入っていない。組織の配布リポジトリのインストーラか、そこにある組織の設定を渡して `python <claude-toolkit>/tools/monthly-report/register.py --profile <組織の設定.json>` を実行するよう伝える。組織の設定の場所が分からなければ、聞く
   - 2つ以上あれば、どの組織の報告かを聞く
2. `node "<run>" --profile "<profile>" $ARGUMENTS` を実行する。引数が無ければ前月の分を作り（作ってあれば作らない）、まだ置いていない報告を Box に置く
   - `--status`：設定と、作った・置いた月の一覧
   - `--month YYYY-MM --force`：その月を作り直して置き直す
   - `--no-upload`：作るだけで Box に置かない
3. 出力の最後の数行を日本語で要約して伝える。作った報告のパスを示し、中身を見たいと言われたら Read で開く。「Box にログインしていない」と出たら、出力にある `box login <アカウント>` を案内する

報告の中身を手で直したいときは、Box の `<月次報告のフォルダ>/<YYYY-MM>/<氏名>.md` を直接直す。複数の端末を使う人は、後から別の端末の分が置かれるとまとめ直しで上書きされるので、そろってから直す。
