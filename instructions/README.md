# instructions

`~/.claude/CLAUDE.md` に `@import` で取り込むグローバル指示の断片。インストーラが `~/.claude/instructions/` へ配置する。**配置しただけでは読まれず**、`~/.claude/CLAUDE.md` に次のような行があって初めて有効になる。CLAUDE.md が無ければインストーラが作り、あれば書き換えずに足りない行を表示する（取り込むかは各自の判断）。

```markdown
@instructions/language.md
@instructions/tools.md
@instructions/principles.md
@instructions/scenes.md
```

ここの断片は、毎回効かせる規則だけを持つ「核」である。場面ごとの規則は `guides/` と `conventions/` に置き、`scenes.md` の索引から読ませる。核は Codex CLI と Antigravity CLI（`agy`）にも同じものを読ませるので（`guides/MULTI-HARNESS.md` の段階3）、断片を足すときは、作業の種類が分かる前から効いていなければならない規則かを先に考える。場面ごとの規則なら索引に1行足して `guides/` か `conventions/` に置く。

## 断片に相対 @import を書かない

**この規則を破ると、書いた import が黙って読まれない。**

Claude Code の相対 `@import` は、読み込み元ファイルの実体が許可ルート（設定ディレクトリ）の外にあると解決できない。ここの断片は `~/.claude/instructions/` に symlink またはコピーで置かれ、symlink の場合は実体が別リポジトリ＝許可ルート外になる。

したがって、**`~/.claude/CLAUDE.md` が全断片をフラットに列挙するルーターになり、断片自身は import を持たない葉にする。** 断片を増やしたら、ルーター側に1行足す。

## ローカル補足

個人・組織に固有の内容はここへ入れず、`~/.claude/instructions/` に自分のファイルを置いてルーターから import する。共有される断片と混ぜない。
