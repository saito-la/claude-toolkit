# Orca Bots で秘書の bot を作る

作成日：2026-11-22
改訂日：2026-12-04

## 1. 目的

Orca の bot 機能（Orca Bots）で、全プロジェクトのセッションを立ち上げ、指揮し、進み具合を知らせる秘書の bot を1つ作り、Mac と iPhone・iPad から話しかけられるようにする。作業する端末が複数あり、端末どうしがつながらないときの置き方は9節。bot は専用の AI を持たず、置いた Mac に入っている Claude Code（または Codex）で動き、費用はそのサブスクに乗る。仕組みは公式の [Bots](https://orca.dev/docs/bots)・[Security](https://orca.dev/docs/bots/security)・[Mobile](https://orca.dev/docs/mobile) にある。Orca そのものの入れ方と画面での設定は [README.md](README.md)。

## 2. 前提

- Orca 1.4.265 以降（2026-11-19 に bot 機能が入った）。Claude Code が入っていて、ログイン済みであること
- bot は置いた Mac が起きている間だけ動く。普段使う Mac に置くなら、蓋を閉じても眠らない設定にしておく（`sudo pmset -a disablesleep 1`。鞄の中で熱を持つことがあるので、使い方に合わせて決める）。常時動く Mac があれば、そちらに置いてもよい
- iPhone・iPad から使うなら、App Store の Orca Mobile と、Orca のアカウント（Relay を使うため）

## 3. bot を作る

1. Orca のサイドバーの + から New bot を選ぶ
2. 名前と、役割の1行を書く。例：「〇〇の秘書・執事・相棒。全プロジェクトのセッションを立ち上げ、指揮し、進み具合を知らせる。実作業は各セッションに任せる」
3. 置く機（Local Mac）とエージェント（Claude Code）を選び、Create bot を押す。bot は人がこのボタンを押したときだけ作られる

bot のフォルダは `~/.orca/bots/<名前の小文字>/` にできる。中身は次のとおり。

- `SOUL.md`：役割。持ち主が書くファイル（5節）
- `MEMORY.md` と `memory/`：記憶。1行に1つの事実
- `AGENTS.md`・`CLAUDE.md`・`bot.json`：Orca が書く。手で直しても戻される

## 4. 設定

bot を選び、設定の画面で次のようにする。

- Permissions：Approve for me。既定の Full access は、確認なしで何でも実行させる。Approve for me は Claude Code の auto mode に当たる（設定の値が `auto` になる）
- Who can ask：Only you。他人が頼めるようにすると、その人が持ち主の Mac を持ち主の権限で使えることになる
- Memory upkeep：知識を別の正本（手順書・wiki など）に置いているなら止める。記憶が正本と2か所になり、ずれるため。記憶を使う場合、`MEMORY.md` の行を消すには `orca bot memory forget --fact "<その行の文>"` を使う。ほかの方法で消すと戻される
- Look around：初めは既定のまま（平日の日中に4時間おきの見回り）。見回りは読むだけで、書き込み・実行・送信はできない。何を知らせてくるかを見て、うるさければ止める
- Notifications：完了・許可待ち・失敗の3つを受ける
- Connectors：初めは足さない。Slack・GitHub・Linear・Webhook からの依頼は Orca のクラウドを経由する

## 5. SOUL.md

`SOUL.md` は bot の役割を書くファイル。作った直後は、役割の1行と、Orca の既定の禁止（持ち主が許すまで、ここ以外への投稿や変更をしない）だけが入っている。

持ち主に依らない秘書の役割（受け持つこと・しないこと・返事の形）は、このフォルダの [bot-SOUL.md](bot-SOUL.md) に書いてある。bot の `SOUL.md` をこれへの symlink に置き換えて使う。Orca が作った `SOUL.md` は、念のため名前を変えて残す。

```bash
BOT=~/.orca/bots/<名前の小文字>
TOOLKIT=<claude-toolkit の clone>   # 配布パッケージなら ~/Projects/saito-la/claude/vendor/claude-toolkit
mv "$BOT/SOUL.md" "$BOT/SOUL.orig.md"
ln -s "$TOOLKIT/tools/orca/bot-SOUL.md" "$BOT/SOUL.md"
mkdir -p "$BOT/.claude" && ln -s "$TOOLKIT/tools/orca/bot-settings.json" "$BOT/.claude/settings.json"   # 10節
```

Windows は symlink の作成に権限が要るので、symlink ではなくコピーにする。最初の1回だけ手で写せば、あとは claude-toolkit の更新（pull の後の `install.py`。配布パッケージなら `install.ps1`）が、`SOUL.md` と `.claude/settings.json` を正本に合わせて置き直す。対象にする bot と、持ち主が直した設定を触らない決まりは `install.py` の `place_orca_bots` にある。bot 機能は Mac 限定ではない。公式の文書は OS に触れていないが、1.4.265 以降の各版に Windows 版（`orca-windows-setup.exe`）があり、ソース（2026-11-22 の `af76ca77`）の bot のコードは OS で機能を絞らず、Windows 向けの扱い（プロジェクトの結び付けを junction で張る、MCP サーバーの `.cmd` の起動など）を持つ。Mac にだけあるのは、眠りかけの間の動き方の扱いである。

持ち主が誰か、何を大事にしているかは書かず、グローバルの指示（`~/.claude/CLAUDE.md`）に任せる。bot は Claude Code として動くのでそれを読む。効いているかは8節で確かめる。持ち主に固有の受け持ち（別の機に開く、など）が要るなら、`bot-SOUL.md` を写して直すのではなく、グローバルの指示の側に書く。

## 6. iPhone・iPad をつなぐ

### 6.1. つなぎ方の選び方

Settings → Mobile の Connection は2つある。

- Orca Relay：携帯の回線でも、どの Wi-Fi でも届く。Orca のアカウントへのサインインが要る
- LAN：同じ Wi-Fi か Tailscale でしか届かない。アカウントは要らない

Relay はスマホのアプリ用で、別の PC の Orca からはつながらない。別の PC から bot を置いた機を見るには Remote Orca Server（Settings → Remote Orca Servers、ベータ）を使い、こちらは LAN か Tailscale などの経路が要る（[公式](https://orca.dev/docs/remote-servers)）。

移動中に使うなら Orca Relay にする。LAN でペアリングすると、スマホはそのときの Mac のアドレス1つにつなぐので、Mac のアドレスが変わると（テザリング、出先の Wi-Fi）届かなくなる。

Relay の作りは次のとおり（2026-11-22、Orca のソースで確かめた）。

- Relay で作るペアリングのコードには、Mac への直結の宛先と Relay の両方が入る。スマホは直結を先に試し、届かなければ Relay に回る
- 中身は、直結でも Relay でも、スマホと Mac の間で暗号化され、Orca のクラウドは中身を読めない。確かめたのは作りの名前と型までで、暗号の実装の監査はしていない
- Mac は Orca のクラウドへ外向きにつなぎに行くので、Mac の口を外に開けておく必要は無い

### 6.2. 手順

1. Mac の Orca の Settings → Orca Account でサインインする
2. Settings → Mobile の Paired devices に、LAN で作った古いペアリングがあれば、ゴミ箱のボタンで消す。新しく作るものも「Mobile <日付>」の名前になり見分けられないので、先に消す。スマホの Orca Mobile からも古い Mac を消す
3. Connection で Orca Relay を選ぶ。This computer's address は既定のままでよい（Tailscale のアドレスが出ていれば、スマホの Tailscale が生きているときだけ直結に使われる）
4. Generate QR code を押し、iPhone の Orca Mobile の Pair Desktop で読む。iPad も同じようにする
5. iPhone の Wi-Fi を切り、携帯の回線だけで Mac のセッションと bot が見えることを確かめる

### 6.3. Mac の口

Orca はスマホ用の口（6768番）を、Mac がつないでいるすべての網で待ち受ける。ペアリングの鍵と暗号化で守られてはいるが、Relay でつなぐなら LAN からの直結は要らない。病院や出先の網につなぐ Mac では、macOS の pf で Tailscale（100.64.0.0/10 と fd7a:115c:a1e0::/48）と自機だけに絞るとよい。設定には管理者のパスワードが要る。絞る仕組み（LaunchDaemon）は、まだこの配布物に入っていない。

## 7. 声で使う

- 話して頼む：Orca Mobile の入力欄のマイクで口述する（iOS 26 以降は端末の中で文字にする）。Mac では Settings → Voice
- 返事を聞く：Orca に読み上げは無い。iPhone・iPad の Speak Screen（Settings → Accessibility → Spoken Content → Speak Screen をオンにし、画面の上から2本指で下へなぞる）で読ませる
- 声だけで対話する機能は、2026-11 の時点で Orca に無い

## 8. 作ったあとに確かめること

- bot のチャットで、グローバルの指示が効いているか（言葉づかい、決まりごと）
- 1通の返事にかかる時間。セッション開始時のフックが重いと遅れる
- 許可の確認が出る操作と出ない操作（Approve for me が auto mode に当たるか）
- bot から `orca` のコマンドと、手元の道具が呼べるか
- iPhone・iPad から、携帯の回線で bot と話せるか

## 9. 複数の端末で使う

### 9.1. 端末ごとに置く場合

bot が開き、見張れるのは、置いた機のセッションだけである。普段の作業が1台にまとまっていれば、bot はその1台に1つでよく、これがいちばん簡素である。作業する端末が複数あり、端末どうしが Remote Orca Server で届かない（Tailscale を入れられない網など、6.1）ときは、作業する端末ごとに bot を1つずつ置く。届く経路ができたら、常に動いている1台の bot にまとめる。

### 9.2. 決まり

- 名前は端末ごとに変える。iPhone・通知・セッションの記録の上で、どの端末の bot かが名前で分かるようにする
- アイコンも端末ごとに変える。用意した PNG は `python3 <このフォルダ>/orca-bot-avatar.py <bot の名前> <PNG>` で設定できる（条件と仕組みはスクリプトの冒頭）
- 役割はどの端末も同じ `bot-SOUL.md` にする。グローバルの指示も同じものを読むので、振る舞いは揃う
- bot に覚えさせない（4節の Memory upkeep を止め、`MEMORY.md` に規則を書かない）。端末をまたいで要る情報は、リポジトリ・wiki・共有のストレージに置く。端末を離れる前に push し、次の端末では pull してから続ける
- 「いま動いているのは」に答えるのは、各 bot の端末の分だけになる。全体は秘書の仕組みの台帳と today.md で見る
- 1台でしか動かしてはいけない仕事（常駐の自動処理、二重に処理すると困るもの）は、決めた1台でだけ行う。どれがそうかは、持ち主の秘書の仕組みの設定と計画に従う
- iPhone・iPad は、常に動いている1台とだけペアリングする。眠る端末とつなぐと、返事の来ない bot が並ぶ

## 10. 使用量を抑える

秘書の bot のチャットは、放っておくと何日も1本で続き、文脈が数十万トークンまで膨らむ。Claude Code はプロンプトのキャッシュを1時間だけ残すので、1時間を超えて間が空くたびに、次の応答は膨らんだ文脈を丸ごと書き直す。ある bot の6日分（依頼50件）を測ると、使用量の約7割がこの書き直しで、前の文脈を使った依頼（「はい」「進めて」のような返事・続き）は、どれも直前のやり取りから30分以内だった。秘書の依頼はほぼ独立していて、長く続けても役に立たない。

- Home Chat を、60分動きが無ければ新しくする。[orca-bot-fresh-chat.py](orca-bot-fresh-chat.py) を `python3 <このフォルダ>/orca-bot-fresh-chat.py --install`（Windows は `py -3`）で定期実行に入れると、10分おきに見て `orca bot new-chat` を呼ぶ。Mac は LaunchAgent、Windows はタスクスケジューラのタスク `orca-bot-fresh-chat` に入る。bot に頼まず CLI で切り替えるのでトークンを使わず、作業中・返事待ちのチャットは待つ。続く仕事は Items に置けば、新しいチャットでもそこから続く。毎朝決まった時刻に bot に新しくさせる自動処理（Automations）は要らない。bot の応答を1回走らせる分だけ使用量を食う。同じ記録での見積もりは、60分で新しくすると今の約2割、毎朝1回なら約3割、依頼ごとなら約4割（始めの文脈を毎回書くうえ、続きの依頼が切れる）
- 秘書が使わない道具の説明を外す。新しいチャットは始めに8万トークンほど読み、うち2万トークンほどは秘書が使わない道具（成果物のページ・ワークフロー・子エージェントなど）の説明である。[bot-settings.json](bot-settings.json) を bot のフォルダの `.claude/settings.json` に張ると（5節）、`permissions.deny` で丸ごと禁じた道具は説明ごと外れる。実作業は開いた先のセッションで行うので、bot から外して困らない
- モデルは Sonnet 5.5 にする。秘書の仕事は行き先を決めて開くことが主で、Opus ほどの判断は要らない。Sonnet 5.5 はどの単価も Opus 5.5 の半分。推論の強さは使用量にほとんど効かない（出力は全体の2%ほど）。モデルは bot の設定の画面で替える
- 効き目は、bot のセッションの記録（`~/.claude/projects/` の下の、bot のフォルダの名前のもの）の usage で見られる
