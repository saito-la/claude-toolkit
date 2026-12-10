# AI活用の月次報告

作成日：2026-11-13
改訂日：2026-12-10

## 1. 何をするか

メンバーの各端末で、前月の Claude Code の使い方を Claude が自動でまとめ、組織の Box の `<月次報告のフォルダ>/<YYYY-MM>/<氏名>.md` に置く。報告は組織の業務メンバー全員が読む前提で書かせ、人事評価には使わない。メンバーの手作業は、初回に氏名を入れることと、Box にログインすることだけ。

どの組織で使うかは、組織の配布リポジトリが持つ設定（profile）で決める。道具はこのフォルダの1つだけで、組織ごとに写さない。

## 2. 組織の設定

`profile.example.json` を写して組織の配布リポジトリに置く。項目は次のとおり。

- `id`：英小文字の識別子。各自の設定と報告を `~/.config/<id>/` に置き、定期実行の名前（Mac の launchd は `jp.<id>.monthly-report`）にも使う
- `org`・`orgFull`：組織の略称と正式名。報告の指示に差し込み、載せる範囲（その組織の業務だけ）の判定にも使う。Windows のタスク名は「`<org>` AI活用 月次報告」
- `reader`：報告をまとめて読む人の役職（例：センター長）
- `boxAccount`：box（`tools/box`）のアカウント名。メンバーが `box login <boxAccount>` でログインする名前
- `boxFolder`・`boxPath`：月次報告を置く Box のフォルダの ID と、表示用のパス。メンバー全員に編集者の権限が要る
- `firstMonth`：定期実行で作る最初の月（`YYYY-MM`）。これより前の月は `--month` で指定したときだけ作る
- `githubIssue`（任意）：`{ "repo": "owner/name", "assignee": "login", "labels": ["..."] }`。書くと、端末の分の報告を作るたびに、その全文を GitHub の Issue にして知らせる。環境を整える人が Box を読めなくても、報告の「Harness の問題」がすぐ届くようにするため。メンバーの端末の `gh` がそのリポジトリに Issue を作れること。送れなかった月は次の実行でやり直し、`--no-issue` で止める
- `afterRun`（任意）：月次報告の後に動かす組織側のスクリプトの配列（組織の設定のファイルからの相対の場所）。4.2.
- `setupHint`：設定が無いときに出す案内（例：インストーラをもう一度実行してください）。省くと register.py の実行を案内する

## 3. 入れ方

前提は Claude Code・Node.js・Python と、box へのログイン（`box login <boxAccount>`。手順は `tools/box/README.md`）。組織のインストーラから、または単独で次を実行する。途中で「月次報告に使う氏名」を聞かれたら、漢字で空白なしに入れる（2回目以降は聞かれない）。

```
python <claude-toolkit>/tools/monthly-report/register.py --profile <組織の設定.json>
```

画面で入力できないとき（Claude から実行するときなど）は `--name <氏名>` を付ける。これで毎日 10:00 の定期実行が登録される（Windows はタスク スケジューラ、Mac は launchd）。外すときは同じコマンドに `--off` を付ける。Box にログインしていなくても報告は手元に作り、ログインした後の実行でまとめて置く。

Mac では、動かすのに要るファイル（このフォルダの `.mjs`・`.md`・`.json`、`tools/box/box.py`、組織の設定と `afterRun` のスクリプト）を `~/.config/<id>/monthly-report-app/` に写し、定期実行と `/monthly-claude-report` はその写しを動かす。

- 理由：macOS のプライバシー保護（TCC）は、launchd から起動したプログラムに `~/Desktop`・`~/Documents`・`~/Downloads`・iCloud Drive・外付けのボリュームを読ませない。配布リポジトリをそこに置いた端末では、定期実行が元の場所の `run.mjs` を開けずに毎日 EPERM で止まり、報告が作られない（2026-12 に CRPC の端末で見つかった）。Node.js にフルディスクアクセスを与えても動くが、その Node.js で動くすべてのプログラムに全ファイルを読ませることになるので求めない
- 写しは `register.py` を実行するたびに作り直す。写しを作った元と指紋は写しの `source.json` に書く
- 配布リポジトリを更新するだけで（インストーラを実行し直さなくても）、写しは新しくなる。Claude Code の中で動くフック（`hooks/pj-ended-reset.py` と `tools/statusline/statusline.py`。install.py が配布リポジトリへのリンクで置き、settings.json に登録している）が、`selfheal.py` を読み込んで6時間に1回確かめ、定期実行が写しを指していない（古い形）か、写しが元と違う（古い写し）ときだけ `register.py` を切り離して動かす。フックは本人のアプリの権限で動くので `~/Desktop` も読める。月次報告が動いている間（`run.lock` がある間）は登録し直さない。確かめの記録は `~/.config/<id>/monthly-report/selfheal.log`
- 同じ確かめで、claude-toolkit を submodule で持つ配布リポジトリに `submodule.recurse=true` を入れ、次からは `git pull` だけで claude-toolkit の中身も新しくなるようにする
- 報告を書かせる `claude -p` は各自のフックを切って動かす（`--settings` の `disableAllHooks`）。claude-toolkit の install.py は `~/.claude/hooks` などを配布リポジトリへのリンクで置くので、リポジトリが `~/Desktop` などにあると、定期実行の `claude -p` がフックを読めずに依頼ごと止まるため。フックは報告づくりに要らない
- 2026-12-10 より前に登録した Mac も、配布リポジトリを更新し（submodule の中身まで）、Claude Code で1回発言すれば写しを動かす形に変わる。上の2つのフックのどちらも登録していない端末（2026-12-08 より前に入れ、statusLine を別の仕組みに置き換えた端末）は、インストーラを1回実行し直す

## 4. 動き

- 定期実行は毎日動き、前月の報告がまだ無ければ作る。同じ月は1回しか作らない。月初めに端末が起動していなかったときも、次に動いたときに作る
- 作り方：`collect.mjs` が `~/.claude/projects` の記録から、前月のプロジェクト（作業フォルダの名前）ごとの時間と依頼の数と、依頼の文の抜粋を集める。それを `prompt.md` の指示と一緒に、ツールを使えない `claude -p` に渡して報告を書かせる。抜粋は書き終えたら消す
- 載せる範囲と書き方の決まりは `prompt.md` が正本
- 手で動かすときは Claude Code で `/monthly-claude-report`（`--status` で状態を見る。スキルは `skills/monthly-claude-report`）
- 各自の設定は `~/.config/<id>/monthly-report.json`、報告と記録（`run.log`）は `~/.config/<id>/monthly-report/`
- 報告を作る処理そのものはセッションの記録を残さない（`--no-session-persistence`）ので、翌月の報告に数えられない

### 4.1 複数の端末を使う人

- 各端末は自分の分を `<月次報告のフォルダ>/<YYYY-MM>/devices/<氏名>_<端末名>.md` に置く。端末名はその PC のホスト名
- どれかの端末が動いたとき、`devices/` にある同じ氏名の分をすべて読み、`claude -p` で1つにまとめて `<YYYY-MM>/<氏名>.md` に置く。まとめ方の指示は `merge-prompt.md`。端末が1台なら、その分がそのまま `<氏名>.md` になる
- 使った日数は端末間の重なりを除いて数える。そのため端末の分の末尾に、載せたプロジェクトだけの集計（日はその月の何日目かのビット、セッション・時間・依頼の数）を HTML のコメントで付けている。依頼の文と日付の一覧は付けない
- `<氏名>.md` の Box の説明欄に、まとめた端末の分の指紋を書く。端末の分が増えたり作り直されたりして指紋が変わったときだけ、まとめ直す。前月の分は毎日確かめるので、後から動いた端末の分も数日のうちに入る。報告を手で直すなら、端末の分がそろってから直す（後から別の端末の分が置かれると、まとめ直しで上書きされる）
- 試験には環境変数 `MONTHLY_REPORT_HOME`（設定と状態の置き場）・`MONTHLY_REPORT_HOST`（端末名）・`MONTHLY_REPORT_BOX_PARENT`（置き先のフォルダ）を使う

### 4.2. 組織側のスクリプト

組織に固有の処理（例：端末の環境の点検を組織の一覧へ送る）を、月次報告と同じ定期実行で動かすための口。組織の配布リポジトリが定期実行の登録を書き換えずに済み、`register.py` を単独で実行し直しても外れない。

- profile の `afterRun` に並べたスクリプトを、月次報告の処理（作る・置く・Issue）の後に順に動かす。報告を作れなかった日も動かし、`--status` のときは動かさない
- `.py` は各自の設定の Python、ほかは Node.js で動かす。引数は `--profile <組織の設定>` と、指定があれば `--month <YYYY-MM>`・`--no-upload`。作業フォルダは組織の設定のあるフォルダ
- 環境変数 `MONTHLY_REPORT_PYTHON`・`MONTHLY_REPORT_BOX_SCRIPT` で Python と `box.py` の場所を渡す（Box を読み書きするなら、`profile.boxAccount` のアカウントでこれを使う）
- Mac の写しには `afterRun` のファイルだけが入るので、スクリプトは自分1本で完結させる（ほかのファイルを読まない）
- 失敗は `run.log` に残すだけで、月次報告の結果を変えない。月に1回だけ動かすなどの間引きはスクリプトの側で行う

