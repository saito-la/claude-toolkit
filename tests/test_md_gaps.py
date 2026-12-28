"""和文と半角英数の間の空白を、書いた行だけから除き、変えてはいけない所を残すことを確かめる。"""
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

HOOK = Path(__file__).resolve().parents[1] / "hooks/md-heading-convention.py"
spec = importlib.util.spec_from_file_location("md_heading", HOOK)
hook = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hook)


class Gaps(unittest.TestCase):
    def fix(self, line):
        return hook.close_gaps(line, {line}, True)[0]

    def test_removed(self):
        self.assertEqual(self.fix("これは CDISC の標準で 13:05 JST に Claude Code が書いた 3 件"),
                         "これはCDISCの標準で13:05 JSTにClaude Codeが書いた3件")

    def test_kept(self):
        for line in ("「AMED の PO」", "- [ ] 本文", "1. 本文", "`git push する`", "> 引用 of の行", "[表](a/東大 2026.md)",
                     "~/Desktop/東大 2026/資料.pdf", "東大 2026.pdf", '"原文 is ここ"', "英語 / 日本語", "| a | 表 |"):
            self.assertEqual(self.fix(line), line)

    def test_code_and_frontmatter(self):
        text = "\n".join(["---", "description: これは AI の説明", "---", "```", "echo これは AI の例", "```", "これは AI の本文"])
        fixed, count = hook.close_gaps(text, set(text.split("\n")), True)
        self.assertEqual((count, fixed.split("\n")[-1]), (2, "これはAIの本文"))
        self.assertEqual(fixed.split("\n")[:-1], text.split("\n")[:-1])

    def test_only_written_lines(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "a.md"
            before = "# 前の AI の題\n前の AI の行\n"
            new = "足した AI の行\n## 足した AI の節\n"
            p.write_text(before + new, encoding="utf-8")
            data = {"tool_input": {"file_path": str(p), "old_string": "前の AI の行\n", "new_string": "前の AI の行\n" + new},
                    "tool_response": {"originalFile": before}}
            with patch("sys.stdin", io.StringIO(json.dumps(data))):
                self.assertEqual(hook.main(), 0)
            self.assertEqual(p.read_text(encoding="utf-8"), before + "足したAIの行\n## 足した AI の節\n")

    def test_shell(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "b.md"
            p.write_text("前の AI の行\n足した AI の行\n", encoding="utf-8")
            data = {"tool_name": "Bash", "cwd": tmp, "tool_input": {"command": "cat >> b.md <<'E'\n足した AI の行\nE"}}
            for want in ("前の AI の行\n足したAIの行\n",):
                with patch("sys.stdin", io.StringIO(json.dumps(data))):
                    self.assertEqual(hook.main(), 0)
                self.assertEqual(p.read_text(encoding="utf-8"), want)


if __name__ == "__main__":
    unittest.main()
