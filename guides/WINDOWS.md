# Windows

作成日：2026-11-29

WindowsのGit BashでClaude Codeがコマンドを組むときの作法。Macでは起きない。

## 非 ASCII の受け渡し

Git Bashからネイティブのexeへ非ASCII を引数で渡すと壊れる（2026-08-30、`curl.exe -d` の日本語と絵文字の JSON が ANSI コードページで化けたまま HTTP 200 で送られた）。ファイルは正しい UTF-8 のままなので `cat -vet` では見つからず、`bash -n` も通る。

- 非ASCIIは引数でなくファイルで渡す（`curl` なら `--data-binary "@$tmpf"`）
- 同じ理由で、Pythonへ渡すコードは `python -c` に書かず `.py` に書き出して実行し、標準入力は `sys.stdin.buffer` で生バイトを受ける（`PYTHONIOENCODING=utf-8` を併用）
