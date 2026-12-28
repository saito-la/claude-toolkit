# Orca

作成日：2026-11-04
改訂日：2026-12-27

## 1. Orca の性質

- Stably の Orca。複数の AI エージェントを並べて動かすデスクトップアプリで、MIT ライセンスのオープンソースである。[公式サイト](https://www.onorca.dev/)、[GitHub](https://github.com/stablyai/orca)
- 1つの作業ごとに git worktree を1つ作り（作業場）、その中で Claude Code や Codex の CLI を動かす。モデルを売るものではなく、手元に入っている CLI と契約をそのまま使う。Claude Code は `~/.claude` の設定を読むので、今のフックもそのまま効く
- 作業場は `~/orca/workspaces/<リポジトリ>/<名前>` に置かれ、ブランチ名には設定の接頭辞（既定は git のユーザー名）が付く。作業場には git に入っているファイルしか無い
- 初回の起動で、`~/.claude/settings.json` の hooks の15のイベントに状態を知らせるフックを足す（Codex には `~/.codex/hooks.json`）。送る先は手元の Orca（127.0.0.1）だけで、Orca の外で動くセッションでは何もしない。止めるときは Settings → Agents → Agent status hooks をオフにするか、`orca agent hooks off`
- CLI（`orca`）があり、pj（`skills/pj`）はこれを使って作業場を作り、claude を起動する
- 匿名の利用統計を PostHog（米国）へ送る。プロンプト、端末の中身、パス、リポジトリ名は送らないと書かれている。止め方は Settings → Privacy の「Share anonymous usage data」をオフにするか、環境変数 `ORCA_TELEMETRY_DISABLED=1` か `DO_NOT_TRACK=1` を付けて起動する。環境変数で止めて起動している間は、画面のスイッチは動かせない

## 2. 入れ方

### 2.1. Homebrew が使える Mac

```bash
brew tap stablyai/orca
brew trust --cask stablyai/orca/orca
brew install --cask stablyai/orca/orca
```

外部の tap は信用されないので、この cask だけを信用する（tap 全体は信用しない）。アプリは Developer ID（Lovecast LLC、6CX3WHS9HZ）で署名され、公証も済んでいる。`orca` CLI は `/opt/homebrew/bin/orca` に入る。入れた後、普通に起動して Settings → Privacy で利用統計をオフにする。

### 2.2. 管理者権限も Homebrew も無い Mac

```bash
bash <このフォルダ>/orca-install-user.sh
```

GitHub の配布物を取り、署名と公証を確かめて `~/Applications/Orca.app` に置き、`orca` を `~/.local/bin` に張る。GUI へ `ORCA_TELEMETRY_DISABLED=1` と、TLS を傍受する網なら `NODE_EXTRA_CA_CERTS` を渡す LaunchAgent（`com.saito.orca-env`）を入れる。最後に Orca を起動し、リポジトリを登録する。何度実行しても同じ状態になる。初回は Orca の画面で確認を求められることがあり、そのときは画面で済ませてからもう一度実行する。

### 2.3. Windows

```powershell
pwsh -NoProfile -File <このフォルダ>/orca-install-windows.ps1
```

管理者権限は要らない。GitHub の `orca-windows-setup.exe` を取り、Authenticode の署名（SignPath Foundation）を確かめて `/S` で入れる。入る先は `%LOCALAPPDATA%\Programs\orca` で、`orca` CLI はその `resources\bin` にあり、利用者の PATH に足す。利用者の環境変数 `ORCA_TELEMETRY_DISABLED=1` を置き、最後に Orca を起動してリポジトリを登録する。何度実行しても同じ状態になる。

- TLS の傍受への対処は、利用者の環境変数（`NODE_EXTRA_CA_CERTS` か `NODE_OPTIONS=--use-system-ca`）がそのまま Orca に受け継がれる。Mac の LaunchAgent に当たるものは要らない
- Claude Code の中から Orca を起動すると、Orca が `CLAUDE_CODE_CHILD_SESSION` などを受け継ぎ、Orca の画面から開いた claude が記録を残さない。スクリプトはそれらを外して起動する。手で起動するならスタートメニューから起動する
- 網（Cisco Umbrella など）が部分取得の要求にファイル全体を返す端末では、Orca の差分更新が数十GBに膨らむ。[orca-updater-guard.py](orca-updater-guard.py) を `py -3 <このフォルダ>/orca-updater-guard.py --install` で定期実行に入れると、更新が全体取得になる。部分取得が効く端末では登録されない。仕組みと決まりは同スクリプトの冒頭
- 作業場は Mac と同じく `~/orca/workspaces/<リポジトリ>/<名前>` に置かれる。pj から開くときの違いは `skills/pj/README.md`「9. Windows」

## 3. 画面での設定

入れたら Orca の画面で次を行う。設定は端末ごとに持つ。初回の起動で「デフォルトの Agent を選択」が出たら Claude を選び、Yolo モードはオフのままにする（1 と同じ理由）。

1. Settings → Agents → Permissions を「Each agent's own settings」にする。既定の Full access は Claude Code を `--dangerously-skip-permissions` で起動し、確認なしで何でも実行させる。各エージェントの設定（Claude Code は `settings.json` の `permissions.defaultMode`）に従わせ、権限の決まりを Orca 側に二つ目として持たない。Bypass Permissions の確認画面が出たら No, exit を選ぶ
2. Settings → Git & Source Control（日本語の表示は「Git とソース管理」）で「Keep local main up to date」（「ローカル main を最新の状態に保つ」）をオンにする。作業場を作るたびにリモートの元のブランチを取り直し、ローカルの main（master 等）を fast-forward する。そのブランチに未コミットの変更やローカルだけのコミットがあれば、更新を飛ばす
3. 左の一覧の Workspace options（「ワークスペースのオプション」）で次のようにする。括弧内は日本語の表示
   - Group by（グループ化）：None（なし）
   - Sort by（並べ替え）：Agent Activity（Agent のアクティビティ）
   - Hide sleeping（スリープ中を非表示）：オン
   - Except default branch（デフォルトのブランチを除く）：オフ。Hide sleeping をオンにしたときだけ、その下に字下げして出る
   - Hide default branch（デフォルトのブランチを非表示にする）：オン
   - Hide bot workspaces：オフ。botの下に並ぶのは、動いているものと、止まっているもの2件までで、残りは「Show more」の中に畳まれる。オンにすると、畳まれた作業場がProjectsにも出ない

   この組み合わせでは、端末・ブラウザのタブ・エージェントのいずれかが開いている作業場だけが並び、登録したリポジトリの本体（デフォルトのブランチ）の行は常に隠れる。入れた直後は作業場が無いので、一覧は空になる（5 節の初めの作業場を作れば並ぶ）

   項目名は stablyai/orca のソース（2026-11-09 のコミット a1734552）の英語と日本語の表示で確かめた
4. Settings → Agents の「Open agents as」（「Agent の開き方」）を Terminal（「ターミナル」）にする。Chat にすると、作業場のエージェントがターミナルの CLI でなく Orca のチャットの画面で開く。初回の起動で「Chat or Terminal」（「チャットまたはターミナル」）を聞かれたら Terminal を選ぶ。設定は端末ごとで、Remote Orca Server（tesla など）の分はその Host を選んで別に決める（設定の値は `agentDefaultSurface`）
5. 左下の「Add a setup script」は使わずに閉じてよい

作業場の左の黄色い回る輪は、その作業場のエージェントのどれかが動いていることを示す。裏で動くサブエージェントが残っていても回り続け、フックが30分届かなければ止まる。

## 4. リポジトリの登録

```bash
python3 <このフォルダ>/orca-register-projects.py [--dry-run]
```

pj の索引（`~/Projects` の下で `AGENTS.md` を持つフォルダ）を git リポジトリの最上位にまとめ、未登録のものを Orca に登録する。別の一覧を使うときは `--stdin` で `~/Projects` からの相対パスを渡す。Orca が動いていなければ何もしない。登録を外すコマンドは無く、外すときは画面で行う。一覧から隠すだけなら `orca repo hide --repo id:<ID>` でよい（初回の起動で勝手に入るホームフォルダ `~` など）。pj は未登録のリポジトリを開くときにその場で登録するので、この一括登録は一覧に並べるためのものである。

## 5. 使い方

- 初めて使うときは、左の一覧の上の「＋」（New workspace／新規ワークスペース）を押し、リポジトリに planner を選んで作業場を作り、そこで claude を起動する。planner の入手と渡し方は秘書の仕組みのエンジン（`skills/assistant`）が決めており、ここには書かない
- 作業を始めるときは pj（「〇〇のプロジェクトを開いて」、`/pj`）を使う。Orca が動いていれば Orca の作業場で claude が起動し、動いていなければ iTerm2（Windows では Windows Terminal）で開く
- Claude のアカウントを Orca に登録して切り替えるときは [accounts.md](accounts.md)（起動の仕方ごとの設定の置き場、プロファイルが `~/.claude` から受け継ぐもの、System default の意味、どのアカウントで動いているかの確かめ方）
- 全プロジェクトのセッションを取り仕切る秘書の bot（Orca Bots）を作り、iPhone・iPad から話しかけるときは [bots.md](bots.md)
- 作業を終えるときは、作業場の中のセッションで「セッションを終わります」と言う。セッション終了の手順が `skills/pj/scripts/wt-finish.sh` を呼び、作業場の成果を既定ブランチへ統合して push し、作業場に終了の印を置く。その応答を終えた直後に、作業場は閉じて消える（決まりは`conventions/session-lifecycle.md`）。サイドバーから1つずつ消す必要は無い。終了の後に続けたいときは、閉じる前に何か打てば印が外れる（印のフックは `install.py` が登録する）
- Settings の作業場の片付けのルール（Merged・Unchanged・Inactive など）は、人が使う作業場には有効にしない。会話を続けている作業場や、統合を待つ作業場まで消し得るため。閉じるのは上の終了の印に任せる
- メールの添付やダウンロードした原本など、git に入れないファイル（`attachments/` 等）は、作業場の中ではなく本体（作業場の元になった clone）の同じ位置に置く。作業場の中に置くと、統合されず、作業場と一緒に消える（終了の印での片付けは、そうしたファイルが残る作業場を消さずに残す）
