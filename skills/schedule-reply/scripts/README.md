# schedule-reply — 日程調整メール自動回答

シングルユーザー向け・要個別セットアップ。Gmail の inbox を定期ポーリングし、**tonton / Nextonton / 調整さん / よていくん**
の日程調整入力依頼を検知して、Google カレンダーの空きを `config.availability` で設定した
営業時間で判定し、回答欄を `config.displayName` の名義で自動入力する。処理済みメールは `Scheduling` ラベルへ
移動して既読化する。

他の同梱スキルと異なり、本ツールは **Google Calendar/Gmailへの書き込み・自動送信を伴う** ため、
自動セットアップの対象外（`install.py`はSKILL.md自体のコピーのみ行う）。導入する場合は本READMEに沿って手動で
`config.json` を作成し、自分の氏名・除外条件・認証情報を設定すること。

## フロー

```
in:inbox 検索 ─▶ 分類/除外 ─▶ 回答ページを開く ─▶ 候補取得 ─▶ 空き判定(◯/△/✕)
   │                                                            │
   └── config.exclude の送信者/件名パターンに一致 → スキップ       ▼
                                          config.displayName の名義で入力・送信
                                                    │
              変更可能URLをブラウザで開く ◀── 送信完了 ──▶ Scheduling へ移動＋既読
```

## 対応ツールと自動化レベル

| ツール | 候補取得 | 空き判定 | 入力・送信 |
|---|---|---|---|
| **調整さん** (chouseisan.com) | 埋め込みJSON `choices` から取得 | ◯/△/✕（枠単位） | **全自動**：名前入力→各候補を alt 属性で ◯/△/✕ クリック→フォーム送信 |
| **tonton** (tonton.amaneku.com) | グリッド見出しの日付から取得 | 日単位◯/△/✕（ログ表示）＋30分枠単位 | **全自動**：`/add.php` へ回答フォームを直接POST（`mtgtime_flg_N` 文字列） |
| **Nextonton** (nextonton.inotai.net) | 公開API `GET /api/events/<ID>` の `days[]` | 日単位◯/△/✕（ログ表示）＋30分枠単位（●/▲/×） | **全自動**：ブラウザを使わず API へ登録・上書き→読み直して一致を確認 |
| **よていくん** (yotei-kun.jp) | ページが公開する `window.S`（期間・時間帯・刻み・回答）から算出 | 日単位◯/△/✕（ログ表示）＋枠単位（○か空欄の2値） | **全自動**：表の空き枠を選択→「回答を送信する」→別のブラウザで読み直して一致を確認 |

tonton のタイムラインはセルがクリック不能（0サイズspan・JS不透明）のため、UI操作ではなく
**回答を直接POST**する。各日 `mtgtime_flg_N`（48文字、位置=00:00からの30分刻み）で、空き＝`5`(○)・
予定あり／時間外＝`1`(×)・非提案＝`-`。**全提案枠を○か×で明示**（空白を残さない）。ログの日単位◯/△/✕は
概況で、実体は30分枠単位。tonton は後から編集するため `browser.tontonEditPassword` の設定必須
（同名＋パスワードで既存回答を削除して上書きするため。未設定だと再回答が重複登録になる）。

よていくんは Firebase で動く1ページのアプリで、`/s/<ID>` は `/#event/<ID>/answer` に移る。アプリが状態を
`window.S`（期間 `startDate`〜`endDate`、`excludeWeekends`、時間帯 `tStart`〜`tEnd`、刻み `step`、回答 `answers`）に、
操作を `window.startAnswering` 等に出しているので、文字ではなくそれを読む。回答は表のキー `<日の番号>-<枠の番号>` の集合で、
選んだ枠＝参加できる、の2値しか無い（△・×は無い）。業務時間内で空いている枠だけを選び、他は空欄にする。
回答は端末の localStorage の `yotei_uid` ごとに1行で、同じ uid なら上書き、新しい uid なら行が増える。毎回新しいブラウザで
開くため、`displayName` と同じ名前の回答が既にあればその uid を使い回して上書きする（tonton と同じく名前で同一人物とみなす。
パスワードは要らない）。送信後は、保存がローカルに留まっても結果画面へ移るアプリなので、別のブラウザで開き直して
サーバー側の回答が送った枠と一致することを確かめる。1on1（枠の予約）形式は未対応で、エラーにして手で回答させる。

Nextonton は tonton の後継を名乗る別サービスで、URL は `https://nextonton.inotai.net/e/<ID>`。ページは公開 JSON API の
薄い画面なので、ブラウザを開かず API を直接呼ぶ（`/js/event.js`・`/js/common.js` を読んで確かめた、2026-11-11）。
`days[].slots` は48文字で、06:00 から翌05:30 までの30分枠（`1`＝候補）。回答 `marks` は日ごとの48文字で、`s`★希望・`o`●可・
`m`▲未定・`x`×不可・`-`候補外。候補の各枠を `judge()` にかけ、空き＝`o`、一部重複＝`m`、予定あり・時間外＝`x` にする（★は使わない）。
24:00 以降の枠は翌日の枠として判定する。登録は `POST /api/events/<ID>/participants` に `{name, comment, marks, pwSalt, pwKey}`
（`pwKey`＝PBKDF2-SHA256、salt＝`'nittei-awase:' + pwSalt`、30万回、256bit を base64url）。同名の回答があれば
`browser.tontonEditPassword` から作った `pwKey` で `.../verify` を通してから `PUT` で上書きする。パスワードが未設定（4文字未満）・
合わない・同名が2件以上のときは、重複を作らずエラーで止める。無料枠切れ（Cloudflare 1027・`overLimit`、毎朝9時に戻る）と
回数制限（429・1015）もエラーとして飛ばし、次回に再試行する。消えた・期限切れのイベント（404）はスキップする。

## コードと個人データの分離

スクリプト本体はリポジトリ、個人データはリポジトリ外に置く。

- **コード（正本）** — このディレクトリ（`skills/schedule-reply/scripts/`）。git 管理。
- **個人データ** — `~/.config/schedule-reply/`（`XDG_CONFIG_HOME` があればそちら）。`config.json`・`state.jsonl`（処理済み記録）・`logs/` の3点。

`poll.mjs` は `~/.config/schedule-reply/config.json` があればそれを既定の config とし、**`state.jsonl` と `logs/` も config と同じディレクトリに置く**。無ければスクリプト同梱の `config.json` にフォールバックするので、単体で自己完結させたい使い方も従来どおり動く。

分けておく理由＝`git pull`・再 clone・skill の再配置（symlink ⇄ copy）で、個人設定と「どのメールに回答済みか」の記録が巻き添えにならないため。処理済み記録が消えると同じ日程調整に二重回答する。

## セットアップ

```bash
SCRIPTS=~/.claude/skills/schedule-reply/scripts   # skill の配置先

# 1) 依存（Playwright）。ネットワーク不可時はグローバル版をリンク（下記フォールバック）
cd "$SCRIPTS" && npm install

# 2) 設定ファイル（個人データ側に作る）
mkdir -p ~/.config/schedule-reply
cp "$SCRIPTS/config.example.json" ~/.config/schedule-reply/config.json
chmod 700 ~/.config/schedule-reply && chmod 600 ~/.config/schedule-reply/config.json
#   - displayName / addressee.names（宛名での自分の名前の書かれ方）/ 除外リスト / businessStart-End を自分の値に設定
#   - gmail/calendar の credentialsPath を自分のGoogle OAuth認証情報のパスに合わせる
#   - Gmail の検索条件は書かない（対応ツールの一覧 tools.json から組み立てる）。遡る日数だけ gmail.newerThanDays（既定14）で変えられる
#   - flags.dryRun を false にすると送信あり（既定運用）。true なら判定のみ

# 3) 実行（cwd 非依存。config は自動で ~/.config/schedule-reply/config.json が使われる）
node "$SCRIPTS/poll.mjs"            # 送信あり（config.flags.dryRun=false のとき）＋送信後にブラウザで確認
node "$SCRIPTS/poll.mjs" --send     # config に関わらず強制的に送信
node "$SCRIPTS/poll.mjs" --dry-run  # 送信せず判定のみ（安全確認・冪等）
node "$SCRIPTS/poll.mjs" --send --only <Gmailメッセージid> --addressed  # 本人宛でないメールにも答える（本人が答えると決めたときだけ）
node "$SCRIPTS/poll.mjs" --send --only <Gmailメッセージid>  # 該当の1通だけを ID で取って処理（検索の条件・受信トレイの有無によらない。他の未処理案件を巻き込まない）
```

`--verbose` を付けると、実際に読んだ config のパスが1行目に出る。config を複数使い分けるときは `--config <path>` で指定する（`state.jsonl`・`logs/` もそのパスの隣に作られる）。

都度手動で回す場合は上記コマンドを実行するだけ（launchd 不要）。送信すると回答ページを既定ブラウザで開き、内容確認を促す。

**会話経由で「このメールに回答して」と特定の1通を指定されたときは、必ず `--only <Gmailメッセージid>` を付ける。** 省略すると inbox 内の他の未処理案件（別件の日程調整）も一括で自動送信されてしまう。

Claude Codeスキルとしての導入方法は `../SKILL.md` および claude-toolkit トップの README を参照。

### Playwright フォールバック

`npm install` がネットワークで失敗する場合、グローバル導入済みの Playwright をローカルにリンクする
（ブラウザ本体は共有キャッシュを利用）：

```bash
mkdir -p node_modules
ln -sf /opt/homebrew/lib/node_modules/playwright node_modules/playwright
node -e "import('playwright').then(m=>console.log('OK', !!m.chromium))"
```

## 本番投入の順序

1. **`--dry-run` で判定表を確認**（誤検知・除外もれがないか）。
2. **送信を有効化**：`config.json` の `flags.dryRun` を `false` に（調整さん・tonton・Nextonton・よていくんとも送信経路は検証済み）。
   - tonton は後から編集できるよう `browser.tontonEditPassword` を設定推奨。Nextonton は登録に必須（4文字以上）。
3. **ラベル移動・既読化を有効化**：Gmail に `gmail.modify` スコープを追加（下記）。
4. **定期実行を登録**（launchd、任意）。

### Gmail スコープ拡張

relabel / 既読化に必須。使用中のGmailトークンが `gmail.readonly + gmail.compose` のみの場合、
**ラベル移動・既読化はできない**。Gmail認証スクリプトの `SCOPES` に
`https://www.googleapis.com/auth/gmail.modify` を追加して再認証する。

未付与のままでも判定・入力・送信は動作し、relabel だけ自動スキップ（警告表示）。

### launchd 定期実行

15分間隔でポーリングする（任意・省略可）。`schedule-reply.plist.example` の `YOUR-USERNAME` を自分のものに置き換えてから使う。

```bash
cp schedule-reply.plist.example ~/Library/LaunchAgents/com.schedule-reply.plist
# ~/Library/LaunchAgents/com.schedule-reply.plist 内の YOUR-USERNAME を置換してから：
launchctl load  ~/Library/LaunchAgents/com.schedule-reply.plist   # 登録・起動
launchctl list | grep schedule-reply                                # 稼働確認
tail -f ~/.config/schedule-reply/logs/launchd.log                   # 実行ログ

# 停止・解除
launchctl unload ~/Library/LaunchAgents/com.schedule-reply.plist
```

`config.flags.dryRun=true` の間は launchd 実行でも判定のみで送信しない（安全既定）。

## 制約・ルール

実装済みの制約は以下。

- 対応ツールの一覧は `tools.json` の1か所だけに置く（ツール名・Gmail で探すドメイン・回答ページの URL の正規表現。正規表現の1つ目のグループが調整の ID）。検索条件 `in:inbox (<各ツールのドメイン> を OR) newer_than:<gmail.newerThanDays、既定14>d` も、本文の URL の判別（`lib/classify.mjs`）もここから作る。ツールを足すときは `tools.json` に1行と `lib/adapters/<名前>.mjs` を足し、`lib/browser.mjs` の一覧に登録するだけで、各端末の config を直す必要は無い。受信メールを振り分ける別の仕組みからこのスキルへ回すときも、URL の正規表現を写さずにこのファイルを読ませる。2026-11-11 までは config の `gmail.searchQuery` に端末ごとの写しがあり、ツールを足すたびに全端末で直す必要があった（よていくん・Nextonton が写しから漏れた）。古い config に `searchQuery` が残っていると、無視して警告を出す。
- 対象は **inbox 内のみ**（`in:inbox`）。処理後は `Scheduling` へ移動し inbox から外す＝再検知防止。再検知を防ぐのは inbox から外すことなので、config の `gmail.schedulingLabel` を空にすればラベルを付けずに外すだけになる。
- 空き判定は `config.availability` で設定した営業日・時間帯（既定：平日8:00–17:00）。範囲外は候補にしない。
- 参照カレンダーは `config.calendar.calendarIds` で指定したもののみ。
- **除外**：`config.exclude.senders`（送信者）・`config.exclude.subjectPatterns`（件名パターン）に一致するメール。ログにスキップ理由を残す。
- **本人宛のメールにだけ自動で答える**（`lib/classify.mjs` の「Addressee gate」）。回答は調整の参加者全員に見えるので、他の人に都合を尋ねるメールの Cc に入っているだけで自分の行を入れないため。次のどちらかなら本人宛とみなす。
  - To に自分のアドレスがある。自分のアドレスは Gmail の送信元アドレスの一覧（send-as）から読み、一覧に無い転送元などは `config.addressee.addresses` に足す
  - 宛名の行（「山田先生」「佐藤様、山田太郎様」のように名前と敬称だけの行）に自分の名前がある。`displayName` のほか、宛名での書かれ方を `config.addressee.names`（正規表現）に足す。名前の直後に敬称が要るので、同姓の別人（「山田花子先生」）・署名・cc の行には当たらない
  - どちらでもない通（Cc だけ、メーリングリスト）は答えず、受信トレイに残して理由を出す。処理済みにもしない。本人が答えると決めたら `--only <Gmailメッセージid> --addressed` で答える
  - このうち To にも Cc にも自分のアドレスが無い通は、メーリングリスト経由で届いたものとして理由を分ける（`classify` の `viaList`）。答えるかはリストごとに違い、本人にしか分からないので、呼び出し側（Claude や受信メールの自動処理）は本人に尋ね、答えると決まったら `--addressed` で答える。答えると決まったリストを呼び出し側で覚えておけば、次から尋ねずに済む
- 検知は**メインメッセージ（引用・過去スレッドを除いた本文冒頭）**で判定。対象URLと入力依頼の両方がメイン部にある場合のみ動作。議事録・通知・返信引用にだけ URL があるメールは自動スキップ（メインが日程調整依頼でないため）。
- tonton・Nextonton・よていくんは**ログインしない**（公開ページ扱い）。
- 個人データ（`config.json`・`state.jsonl`・`logs/`）は `~/.config/schedule-reply/` に置きリポジトリに入れない（上記「コードと個人データの分離」）。同名ファイルをこのディレクトリに置いた場合に備えて `.gitignore` にも入れてある。

## 判定ロジック

- **時刻つき候補**（調整さん「10:00〜11:00」等）：時間外/週末→✕、空き→◯、一部重複→△、全重複→✕。
- **日単位候補**（tonton・Nextonton・よていくんの日付列）：会議長（既定60分）以上の空き枠が業務時間内に…
  - 無い/週末 → ✕、有り かつ 業務時間の半分以上空き → ◯、有るが混雑 → △。
- タイムゾーンは Asia/Tokyo 固定。
- **祝日**は時刻の有無によらず ✕（根拠「祝日」）。祝日の予定は Google カレンダー上で空き扱い（transparent）のため freeBusy に出ない。`poll.mjs` が `config.calendar.holidayCalendarId`（既定：Google の日本の祝日カレンダー `ja.japanese#holiday@group.v.calendar.google.com`、空文字で無効）を読み、説明欄が「祭日」で始まる行事（節分・七夕・クリスマス等）は除いて祝日だけを使う。読めなければ警告を出して祝日の判定なしで続ける。
- 空き判定は **freeBusy（config.calendar.calendarIds）** に基づく。予定あり・不在・仮予定（未確定）など不透過イベントは全て busy として反映され、空き時間のみ ◯。判定はポーリング検知時点のカレンダーで行うため、回答後にカレンダーを変更した場合は内容がずれ得る（tonton は同名＋パスワードで再送信すれば既存回答を削除して上書きする）。
- **終日イベントのフォールバック**：Google Calendar は終日イベントを既定で `transparency=transparent`（空き扱い）で作成するため、出張・休暇等の終日イベントを transparency 未設定のまま作ると freeBusy がその期間を素通りする（実例：2026-08-25、10日間の出張イベントが transparent のままで tonton に◯/△回答してしまった）。恒久対策は作る側の決まり（[conventions/calendar-events.md](../../../conventions/calendar-events.md)「終日の予定」）だが、それを徹底できていない場合の保険として、`lib/availability.mjs` の `mergeAbsenceEvents` が対象期間の終日イベントを別途取得し、タイトルが `config.availability.absenceKeywords`（既定：出張・休暇・有給・不在・休み・休業）に一致する transparent イベントを busy へ強制的に合流させる。

## ファイル構成

コード（git 管理）:

```
schedule-reply/
├── SKILL.md                     # Claude Codeスキル（呼び出し口）
└── scripts/
    ├── poll.mjs                    # オーケストレータ（エントリ）
    ├── run.sh                      # launchd 起動ラッパ（PATH整備のみ）
    ├── schedule-reply.plist.example # launchd定義のひな型（要パス置換）
    ├── config.example.json         # 設定ひな型
    ├── tools.json                  # 対応ツールの唯一の一覧（名前・ドメイン・回答URLの正規表現）
    └── lib/
        ├── google.mjs              # OAuth更新＋Gmail/Calendar REST（fetchのみ・依存ゼロ）
        ├── classify.mjs            # tools.json の読み込み・検索条件の組み立て・ツール判別・入力依頼判定・本人宛の判定・除外
        ├── availability.mjs        # 平日8-17＋freeBusy＋祝日 → ◯/△/✕
        ├── browser.mjs             # Playwright起動＋アダプタ振り分け＋確認用オープン（needsBrowser=false のアダプタはブラウザを起動しない）
        ├── adapters/tonton.mjs     # tonton（/add.php 直接POST・mtgtime_flg・重複時は削除して上書き）
        ├── adapters/nextonton.mjs  # Nextonton（公開API・ブラウザ不要・同名はパスワードで上書き・送信後にサーバー側を確認）
        ├── adapters/chousei.mjs    # 調整さん（埋め込みJSON＋表UI）
        ├── adapters/yotei.mjs      # よていくん（window.S＋表の選択・同名の uid で上書き・送信後にサーバー側を確認）
        ├── logger.mjs              # 要約出力＋JSONLログ
        └── state.mjs               # 処理済みメールの重複防止
```

個人データ（リポジトリ外・バックアップ対象）:

```
~/.config/schedule-reply/
├── config.json      # 自分の設定（chmod 600 推奨）
├── state.jsonl      # 処理済みメール記録（消すと二重回答の恐れ）
└── logs/scheduler.log
```

## トラブルシュート

| 症状 | 対処 |
|---|---|
| `gmail.modify スコープ未付与` 警告 | 上記「Gmail スコープ拡張」で再認証 |
| `Cannot find package 'playwright'` | 上記フォールバックで symlink、または `npm install` |
| 候補が取れずスキップ | ポーリング締切/リンク切れ。手動対応（state に記録され再試行しない） |
| 調整さんの送信不可 | 先方UI変更。`alt`属性（`<候補>_まる/さんかく/ばつ`）の書式を確認 |
| tonton の入力が反映されない／位置ズレ | `/add.php` の `mtgtime_flg_N` 書式変更を確認（位置=HH×2+MM/30、`5`○/`1`×/`-`非提案） |
| tonton が重複登録される | `browser.tontonEditPassword` 未設定。設定すれば再回答時に旧エントリを削除して上書き |
| Nextonton で「無料枠を使い切った」「回数制限」 | 先方の制限。毎朝9時（無料枠）・1分程度（回数制限）で戻る。メールは処理済みにならず次回に再試行される |
| Nextonton で「編集パスワードが config と合わない」「回答が2件ある」 | 同名の回答を別のパスワードで入れた。回答ページで自分の行を直す・消してから再実行する |
| よていくんで「表の日付が想定と違う」 | 先方の日付の展開（`getEventDates`）が変わった。`app.js` の `getEventDates`・`getSlots` と `adapters/yotei.mjs` の `eventDates`・`slotStarts` を突き合わせる |
| よていくんで「サーバー側の回答が一致しない」 | 保存がローカルに留まった（通信・認証の失敗）か、同名の確認ダイアログで止まった。結果画面を開いて自分の行を確かめ、再実行する（同名の行を上書きするので重複しない） |
