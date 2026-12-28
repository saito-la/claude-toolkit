---
name: markdown-to-gdocs
description: 「Google Docsにアップして」「共有ドライブにドキュメント化して」。mdやdocxを、テンプレートの体裁のGoogle Docsにする。docxをDriveへ直接上げると体裁が崩れるので、必ずこのスキルを通す。
---

# Markdown → Google Docs 変換・アップロード・体裁適用

ローカルの markdown を、テンプレート準拠の体裁を持つ Google Docs として Google ドライブ（共有ドライブ可）へ作成する3ステップパイプライン。[markdown-export](../markdown-export/SKILL.md) スキルの `md2docx.py` と対になる。

**このSKILL.mdが置かれているディレクトリを基準に、`scripts/upload-gdoc.mjs`・`scripts/format-gdoc.mjs` を実行すること。**

## パイプライン

```bash
cd <mdのあるフォルダ>
python3 <markdown-exportのディレクトリ>/scripts/md2docx.py foo.md -o foo.docx --page-numbers
node <このSKILL.mdのディレクトリ>/scripts/upload-gdoc.mjs foo.docx <folderID> --account <account>   # → 新DocのURL/IDを表示
node <このSKILL.mdのディレクトリ>/scripts/format-gdoc.mjs <docID> --account <account> --preset formal-ja  # 体裁適用（在り物Docにその場で適用）
```

- mdのGoogle Docs化は、この3段を必ず通す。3段を通さないdocxのDriveへの直アップロード（`files.create`/`files.update`のmedia）は体裁が崩れるので禁止。
- `--account <name>` は認証情報ファイル `~/.config/gdrive-mcp/.gdrive-credentials-<name>-rw.json` を切り替える。省略時は `default`。
- 体裁の再調整は `format-gdoc.mjs <docID>` を再実行するだけ（再アップロード不要）。
- 内容を変えたら 1→3 を再実行して新Docを作る（旧Docは Drive API でゴミ箱へ）。
- `--preset` は `format-gdoc.mjs` 冒頭の `PRESETS` オブジェクトで定義。既定は `formal-ja`（余白1.5cm・全文メイリオ・行間0.85・タイトル中央/サブタイトル右詰め）。用途別プリセットを増やす場合はここに追記する。
- **余白だけ変えたいときは `--margin <cm>`**（例: `--margin 2`）。プリセットを複製するとフォント・行間・サイズが二重管理になるため、余白違いのプリセットは作らない。
- `format-gdoc.mjs` が当てるのは本文への直接書式であり、**名前付きスタイル（標準テキスト・見出し）は Docs API では変更できない**。既定の書式は docx テンプレート側が決めるため、`md2docx.py` の既定テンプレート `meiryo` と `formal-ja` プリセットは同じ値に揃えてある。片方を変えるならもう片方も合わせる。

## セットアップ

自分の Google Cloud プロジェクトと OAuth クライアントが必要。未認証・トークン切れで失敗するときは `references/setup.md`。

## 設計上の要点・ハマりどころ

- **md の構成の前提**：1行目の `# 見出し` がタイトル、その直後から最初の `##` までの段落がサブタイトル、`##` 以下が本文の見出しになる（`format-gdoc.mjs` が段落の位置で決める）。本文の段落を `#` と `##` の間に置かない。「作成日：」「改訂日：」を md の先頭に書く規約の文書は、`md2docx.py` がこの2行をサブタイトルの末尾へ移してから変換する。先頭段落がタイトルでない Doc には `format-gdoc.mjs` が整形を止める（2026-09-30、日付がタイトルに、本来のタイトルが見出しになった実害による）。
- **フォントは最後に当てる**：名前付きスタイル（タイトル/見出し）を後から適用すると直接指定のフォントが消える。フォントは段落スタイル変更の後に全文へ適用する。
- **文書言語ロケールは Docs API で変更できない**：変換後の Doc が英語になるのは、docx の docDefaults 主言語が en-US（テンプレ既定）のため。`md2docx.py` が docDefaults の主言語を書き換えて解決（`--lang` 既定 ja-JP）。
- **見出しのブックマークは源流で抑止**：pandoc の見出しID（auto_identifiers）が docx の bookmark になり Google で「ブックマーク」印になる。Docs API では検出・削除できないため、`md2docx.py` の pandoc 呼び出しに `-f markdown-auto_identifiers` を付けて生成させない。
- **行間は 1.0 未満（0.85 等）も指定可**：`lineSpacing` は百分率。密度は「2ページ目の開始位置」で校正する。
