---
name: assistant
description: 「init」「update」「updateして」。秘書の仕組み（その日にやることを並べた today.md を作る）を動かす。assistant.json のあるフォルダのセッションでだけ動く。仕組みの導入・設定の変更にも使う。
---

# assistant

秘書の仕組みのエンジン。このフォルダ（`~/.claude/skills/assistant`）にコードと手順書があり、使い手ごとの設定と出力はインスタンスのフォルダにある。

## 呼ばれたら

1. 作業ディレクトリから上へたどって `assistant.json` を探す。無ければ「秘書の仕組みのインスタンスのフォルダではないので何もしない」と伝えて終える（導入の相談なら下の「導入と設定」へ）
2. 「init」なら [docs/daily-and-update.md](docs/daily-and-update.md)「4. init の手順」、「update」なら同「6. update の手順」のとおりに進める。最初に同「2.2. 新しいセッションで行う」の文脈の大きさの確かめを行い、超えていたら止まる
   - 無人の入口（`scripts/headless.mjs`）から走らせたとき（依頼文にそう書いてある）は、同「7.3. 無人のときの手順の違い」を当てる
3. 承認を挟まず、報告は最後に1回だけ

決まりの正本は [docs/design.md](docs/design.md)。インスタンスに `overview.md` があれば併せて読む。スクリプトはこのフォルダの `scripts/` にあり、インスタンスのフォルダを作業ディレクトリにして `node ~/.claude/skills/assistant/scripts/<名前>.mjs` で呼ぶ。

## 導入と設定

[README.md](README.md)「3. 導入」「4. 設定」。
