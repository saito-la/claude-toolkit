# claude-chrome

作成日：2026/11/26
改訂日：2026/12/26

## 1. 目的

### 1.1. 何をするか

AI（Claude Code）がブラウザを操作するための Chrome と Microsoft Edge を、人が使うブラウザと分けて起動・操作する macOS の呼び出し口。`install.py` が `~/.local/bin/claude-chrome` に置く。

- プロファイルは `~/.config/claude-chrome/<フォルダ>` に保存して使い回す（3.2節）。端末ごとに番号が変わる Chrome の「Profile 3」に頼らず、どの Mac でも同じパスになる
- 専用の user-data-dir なので、remote debugging（CDP）が使える。既定の user-data-dir では Chrome 136 以降これが拒否される（`DevTools remote debugging requires a non-default data directory`）。Playwright は `chromium.connectOverCDP('http://127.0.0.1:<ポート>')` で後から接続し、プロファイルをロックしないので、人が開いたタブと自動の処理が同居できる
- Dock と Cmd+Tab のアイコンに「AI」の印とプロファイル名の帯を付け、人が使うブラウザと、プロファイルどうしを見分けられるようにする（4節）

### 1.2. 使う場面

Claude がブラウザでログインの要るサービスを読む・操作するとき、人に一度ログインしてもらい、その後の操作を Claude が続けるとき。ログインはプロファイルに残るので、次からは人の手が要らない。

## 2. 使い方

`--<呼び名>` は `profiles.conf` の1列目（3節）。省くと1行目のプロファイルを使う。

```bash
claude-chrome start                      # 起動（起動済みなら空タブの補充とアイコンの掛け直しだけ）
claude-chrome --private open <URL>       # URL を開いて前面に出す。人がログインするときの入口
claude-chrome tab <URL>                  # 前面へ出さずにタブを開き、targetId を出す（スクリプト用）
claude-chrome tabs                       # 開いているタブの URL
claude-chrome release [--match <正規表現>] [targetId...]   # 後始末（6節）
claude-chrome status                     # CDP に応答するか
claude-chrome stop                       # 終了（プロファイルは消さない）
claude-chrome --<呼び名> port            # CDP のポートだけを出す（スクリプトが接続先を設定から引く）
claude-chrome profiles                   # 設定されたプロファイルと起動の有無
```

Playwright からは、`start` の後に `connectOverCDP` で接続する。新しいタブは `ctx.newPage()` ではなく、CDP の `Target.createTarget` に `background: true` を付けて開く（5節）。

## 3. プロファイル

### 3.1. 設定

`~/.config/claude-chrome/profiles.conf` に、1行に1つのブラウザのインスタンスを書く。列は空白で区切り、`#` で始まる行は読まない。書き方の見本は [profiles.conf.example](profiles.conf.example)。

```
# 呼び名   フォルダ          CDPポート  帯の文字  帯の色    ブラウザ
work      profile           9222      Work      #D97757
private   profile-private   9223      Private   #1A73E8
ms        edge-work         9224      Work      #0F6CBD  edge
```

- 呼び名：`claude-chrome --<呼び名>` で選ぶ名前
- フォルダ：`~/.config/claude-chrome/` の下の user-data-dir。1つのフォルダには1つの Google アカウント（組織）だけをログインさせる
- CDP ポート：プロファイルごとに変える
- 帯の文字・帯の色：アイコンの下の帯（4節）。文字に空白は使えない
- ブラウザ：`chrome`（省いたときの既定）か `edge`。Microsoft のサインインで「管理されたデバイス」を求める組織のサイトは、Intune の入った Mac の Edge なら通る（Chrome は通らない）

ファイルが無ければ、`~/.config/claude-chrome/profile`・ポート 9222 だけを使い、帯はフォルダ名を灰色で出す。

どのアカウントをどの呼び名にするかは使い手ごとに違うので、このリポジトリには置かない。配布する側の非公開のリポジトリに置き、そこから `~/.config/claude-chrome/profiles.conf` へリンクを張る。

環境変数 `CLAUDE_CHROME_PROFILE`（フォルダの絶対パス）・`CLAUDE_CHROME_PORT`・`CLAUDE_CHROME_LABEL`・`CLAUDE_CHROME_COLOR`・`CLAUDE_CHROME_BROWSER` は、`--<呼び名>` を付けないときに設定より優先する。`CLAUDE_CHROME_PROFILE` だけを渡したときは、そのフォルダの行のポートと帯を使う。`CLAUDE_CHROME_CONF` で設定ファイルの場所を変えられる。

### 3.2. 保存して使い回す

AI 用のプロファイルは、使い捨てにせず保存して使い回す。拡張（`chrome://extensions`・`edge://extensions` から入れたもの）、Cookie とログイン、サイトごとの許可がプロファイルに残り、次の起動でそのまま使える。

- 処理のたびに一時フォルダ（`mktemp`・`$TMPDIR`・scratchpad など）に user-data-dir を作らない。その場で作ったプロファイルは拡張もログインも持たず、人にログインを頼み直すことになる
- 新しい用途も、同じアカウントなら既存の行を使う。別のアカウント（組織）が要るときだけ `profiles.conf` に行を足す
- `stop`・`release` は Chrome を終わらせるだけで、プロファイルは消さない。Chrome を終了してもログインは残る
- 自前でブラウザを起動しているスクリプトも、`claude-chrome --<呼び名> start` と `port` で起動と接続先をこの設定に寄せる

## 4. アイコン

AI 用のブラウザは人が使うものと同じ `Google Chrome.app`・`Microsoft Edge.app` から起動するので、何もしないと Dock と Cmd+Tab に同じアイコンが並ぶ。`start`・`open`・`tab`は起動済みの場合も、CDPの`Browser.setDockTile`でそのプロセスのアイコンを差し替える。

- 左上の「AI」の丸が AI 用の印で、人が使うブラウザには付かない。下地はそのブラウザのアイコンなので、Chrome と Edge も見分けられる
- 下の帯がプロファイルで、`profiles.conf` の帯の文字と色で描く
- 画像は [icon/make-icon.js](icon/make-icon.js) がアプリのアイコン（Finder と同じもの）から作り、`~/.config/claude-chrome/icons/` に置く。macOS に最初から入っている JXA（`osascript -l JavaScript`）で描くので、Xcode の Command Line Tools が無い端末でも作れる。差し替えは [icon/set-dock-tile.mjs](icon/set-dock-tile.mjs)
- 長時間開いたままで印が消えても戻るように、同じブラウザとの接続が続く間は1分ごとに掛け直す。macOSの`lockf`でポートごとに1つに絞り、接続が切れたら終了する。すぐに戻すには`start`を使う。Cmd+Tab の名前は「Google Chrome」「Microsoft Edge」のままで、変えられるのはアイコンだけ
- 帯の文字か色を変えると、新しい画像を作る。同じ文字と色のまま描き方だけを変えたときは、`icons/` の古い画像を消す

`Google Chrome.app` を `~/Applications/` へ複製して別のアプリにする案は採らない。複製は署名が有効なまま動くが、起動した複製が Google Updater に自分を Chrome の本体として登録し直し、`/Applications/Google Chrome.app` が更新の対象から外れる（2026-10-16 実測。`~/Library/Application Support/Google/GoogleUpdater/prefs.json` の `ecp` と `pv_path` が複製を指した）。Info.plist を書き換えて名前も変える案は、署名が合わなくなり、キーチェーンの「Chrome Safe Storage」へのアクセスの確認が Chrome の更新のたびに出る。

## 5. 前面を取らない

AI がブラウザを操作している間も、人は同じ Mac で別の作業をしている。Chrome が前面に出ると、打っていた文字とフォーカスが Chrome へ移る。

- 起動した Chrome は、`open -g` で起動しても自分で前面へ出る（最初の約5秒に何度か取る）。`start` は、起動の前に前面だったアプリを覚え、その間に Chrome が前面を取ったら戻す。人が自分で別のアプリへ移ったときは触らない。前面の確認と復帰にはAppKitを使う。応答が遅いときは復帰を諦めてブラウザの起動を続ける
- `/json/new` と Playwright の `ctx.newPage()` は、タブを開いた瞬間に Chrome を前面へ出す。`Target.createTarget` に `background: true` を付けて開いたタブは前面を動かさない。`tab` と、`start` が補う空タブはこの形で開く
- 人に見せたいとき（ログインを頼むとき）だけ `open` か `page.bringToFront()` で前面に出す

## 6. 後始末

`connectOverCDP` の `browser.close()` は切断だけで、タブも Chrome も残る。無人のスクリプトは終わりに必ず `release` を通す（`finally` や `trap`）。自分が開いたタブ（targetId か、URL が `--match` に当たるもの）を閉じ、中身のあるタブが1枚も残らなければ Chrome も終了する。人が開いたタブが残っていれば終了しない。Node から呼ぶときは [release.mjs](release.mjs) の `releaseChrome` を import する。規則と限界は同ファイルの冒頭。

`start` は自分で起動した直後、中身のあるタブをすべて閉じる（`release.mjs --leftover`）。起動した直後のタブは前回のプロセスから戻ったもので、動いている誰のものでもない。Chrome にログインしたプロファイルは、人の Chrome の「起動時に前回のセッションを復元」の設定を同期で受け取り（`Secure Preferences` の `account_values.session`。`--disable-sync` では止まらない）、前回のタブを戻す。閉じないと `release` が人のタブとみなして終了せず、起動のたびに戻って Chrome が出たまま残る（2026-12-04、private のプロファイルで Gmail のタブが戻り続けた）。`open` が未起動の Chrome を起動するときも、先に起動してから URL を渡す。

macOS では全ウィンドウを閉じても Chrome のプロセスが残り、CDP も応答し続ける。その状態は browser context が無いため、`connectOverCDP` が `Browser context management is not supported` で失敗する。`start` は空タブを1枚立てて、この状態を解消する。

## 7. 前提と制約

- macOS 専用（`open`・`osascript`・`sips`・Dock を使う）。`install.py` は Windows には置かない
- ブラウザが `/Applications/Google Chrome.app`・`/Applications/Microsoft Edge.app` にあること
- Node.js 22 以降（組み込みの `WebSocket` と `fetch` を使う）と python3
- ssh のセッションからも起動できる。実体を直接起動せず `open` で起動するので、GUI のセッションの Chrome になり、保存済みのログインを読める
- `--load-extension` は効かない。拡張は、起動した窓の `chrome://extensions`（Edge は `edge://extensions`）から手で入れる。プロファイルに残るので、入れるのは1回でよい
- ログイン（Cookie）は Mac ごとに別で、同期しない。Mac ごとに1回ログインする
