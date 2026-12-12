# Orca の Claude アカウントと設定の置き場

作成日：2026-12-12
改訂日：2026-12-12

Orca で Claude のアカウントを登録・切り替えて使うときに、Claude Code がどこからログイン・設定・指示を読むか。Orca 1.4.306 のソースと Claude Code 2.1.332（macOS）の実物で確かめた。Codex・Antigravity のアカウントも Orca に保存できるが、ここでは Claude だけを扱う。

## 1. 設定の置き場

Claude Code は、起動したときの環境変数 `CLAUDE_CONFIG_DIR` が指すフォルダを設定の置き場にし、指定が無ければ `~/.claude` を使う。ログイン、`settings.json`、グローバルの `CLAUDE.md`、スキル、フック、セッションの記録は、すべてこの置き場から読む。Claude Code はどこから起動されたかを区別しないので、起動の仕方の違いは、この変数が付くかどうかだけである。

## 2. 起動の仕方ごとの置き場

- iTerm2・ターミナル・VS Code で `claude` を打つ：変数が付かず、`~/.claude` で動く。pj が iTerm2 で開くときも同じ
- Orca の端末で `claude` を打つ：`claude` は Orca が入れたシェルの関数で、起動のたびに選択のファイル（`~/Library/Application Support/orca/claude-profiles/selected-host`）を読む。中身が空なら変数を付けずに `~/.claude` で動き、管理アカウントを選んでいればそのプロファイル（`claude-profiles/<id>/home`）を `CLAUDE_CONFIG_DIR` にする。置き場の `settings.json` に Orca の状態のフックが無ければ、同じ働きのプラグインを `CLAUDE_CODE_PLUGIN_DIRS` で足す
- Orca の画面・`orca agent launch`・pj の Orca の経路：同じ選択に従う。起動の前にプロファイルを取り込み直す（3節）
- 自分で `CLAUDE_CONFIG_DIR` を付けて起動する：Orca の関数もこれを選択より優先する。pj が案件ごとにアカウントを固定する仕組み（`skills/pj/README.md` の `pj-claude-home`）はこれを使う

選択は Mac 全体に1つで、選んだ後に起動した claude のすべてに効く。起動済みの claude は、起動したときのアカウントのまま動き続ける。Orca にはプロジェクトごとにアカウントを固定する設定が無い。

Windows では Orca の置き場が `%APPDATA%\orca\claude-profiles` になる（`skills/pj/README.md`「9. Windows」）。

## 3. 管理アカウントのプロファイル

Orca の Settings で Claude のアカウントを登録すると、アカウントごとにプロファイル `claude-profiles/<id>/home` ができ、ログインはそこに入る。`~/.claude` のログインには触れない。プロファイルの中身は `~/.claude` から次のように作られ、Orca がエージェントを起動する前に毎回取り込み直される。

- フォルダ（`skills`・`hooks`・`commands`・`plugins`・`projects` など）：`~/.claude` へのリンク。中身は共通で、セッションの記録も `~/.claude/projects` に残る
- 直下のファイル（`PERSON-PROTOCOL.md` など）：写し。`~/.claude` 側と中身が違えば上書きされる
- `CLAUDE.md`：`@~/.claude/CLAUDE.md` の1行だけのファイル。グローバルの指示は import の形で読まれる
- `settings.json`：`~/.claude/settings.json` の値を取り込む。プロファイルの中で変えたキー（`/model` で変えたモデルなど）は、`~/.claude` 側でそのキーが変わらない限りプロファイルの値のまま残る。取り込みの基準は `claude-profiles/<id>/settings-sync.json` に置かれる
- `.claude.json`：MCP のサーバー、プロジェクトごとの信頼など決まったキーだけを `~/.claude.json` から足す
- ログイン：プロファイルごとに独立

このため、全アカウントに効かせる設定は `~/.claude/settings.json` に書く。プロファイルの中で `/config` などで変えたものは `~/.claude` へ戻らず、そのアカウントでだけ効く。

## 4. System default

Orca のアカウントの一覧の「System default」は `~/.claude` のことで、決まったアカウントを指す名前ではない。中身は `~/.claude` に最後にログインしたアカウントになる。iTerm2 などで `~/.claude` のまま別のアカウントで `/login` すると、System default もそのアカウントに替わる。管理アカウントを選んでいるときに Orca の端末で `/login` すると、そのプロファイルのログインが替わる。

ふだん使うアカウントを System default に置き、別の枠で回したいアカウントだけを管理アカウントに登録すると、Orca の外と中で同じアカウントになり、取り違えが起きにくい。

## 5. 確かめ方

```bash
orca account list --agent claude              # 登録済みのアカウントと選択（active が付く）
env -u CLAUDE_CONFIG_DIR claude auth status   # System default（~/.claude）のアカウント
claude auth status                            # 今のシェルの置き場のアカウント
```

`orca account list --agent claude --json` の `systemDefaultEmail` にも System default のアカウントが出る。Claude Code の statusline の使用率は、切り替えた直後はしばらく前のアカウントのまま出るので、アカウントの判断に使わない。

ログインを直すときは、置き場を確かめてから打つ。System default を直すなら `env -u CLAUDE_CONFIG_DIR claude auth login`、管理アカウントを直すなら Orca の Settings の該当アカウントから行う。Orca の端末で変数を外さずに `claude auth login` を打つと、選んでいるプロファイルのログインが替わる。

## 6. 指示ファイルへの影響

プロファイルで起動すると、既定の設定のままではプロジェクトの `AGENTS.md` が読まれない（`guides/MULTI-HARNESS.md` 2.1）。`install.py` が `~/.claude/settings.json` に入れる両方を読む設定（`pluginConfigs` の `cc-plugin-agents-md@builtin`）は、3節の取り込みで各プロファイルにも入るので、外さない。プロファイルの中でこのキーを変えると、そのプロファイルだけ別の値で残るので、変えない。
