"""一時ホームでの配布と更新。実アカウントや外部サービスは使わない。"""
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
import ntpath
import runpy
from types import SimpleNamespace
from unittest.mock import patch
import sys
import tomllib

ROOT = Path(__file__).resolve().parents[1]


class Harness(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="toolkit test ")
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name)
        self.home = home
        env = patch.dict(os.environ, HOME=str(home), USERPROFILE=str(home), CODEX_HOME=str(home / ".codex"),
                         APPDATA=str(home), LOCALAPPDATA=str(home))
        env.start()
        self.addCleanup(env.stop)
        spec = importlib.util.spec_from_file_location("multi", ROOT / "scripts/multi-harness.py")
        self.m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.m)
        self.m.SYSTEM = home / "no-system"
        self.m.shutil = type("Tools", (), {"which": lambda name: name})
        c = home / ".claude"
        (c / "skills/demo").mkdir(parents=True)
        (c / "skills/demo/SKILL.md").write_text("demo")
        (c / "instructions").mkdir()
        (c / "instructions/test.md").write_text("共通", encoding="utf-8")
        (c / "CLAUDE.md").write_text("@instructions/test.md")
        (c / "settings.json").write_text('{"other":1}')
        import shutil
        shutil.copytree(ROOT / "hooks", c / "hooks")
        shutil.copyfile(ROOT / "guides/PERSON-PROTOCOL.md", c / "PERSON-PROTOCOL.md")
        (home / ".gemini/config").mkdir(parents=True)
        self.cfg = home / ".codex/config.toml"
        self.cfg.parent.mkdir()
        self.cfg.write_text("# keep")
        (self.cfg.parent / "hooks.json").write_text('{"hooks":{"Stop":[{"hooks":[{"command":"other"}]}]}}')
        agy = {e: "agent-hook.py" for e in ("SessionStart", "PreInvocation", "PreToolUse", "PostToolUse", "Stop")}
        (home / ".gemini/config/hooks.json").write_text(json.dumps({"claude-toolkit": agy}))
        self.source = home / ".claude.json"
        self.source.write_text(json.dumps({"mcpServers": {"demo": {"command": "node", "args": ["a b"],
                                          "env": {"LABEL": "試験"}}, "other": {"command": "hidden"}}}))

    def invoke(self, *args):
        with patch.object(sys, "argv", ["multi", "--mcp", "demo", *args]):
            return self.m.main()

    def test_refresh_only_managed_instructions(self):
        active = self.cfg.parent / "AGENTS.md"
        active.write_text(self.m.core(), encoding="utf-8")
        other = self.home / ".gemini/AGENTS.md"
        other.write_text("custom", encoding="utf-8")
        (self.home / ".claude/instructions/test.md").write_text("改訂", encoding="utf-8")
        with patch.object(sys, "argv", ["multi", "--refresh-instructions"]):
            self.assertEqual(self.m.main(), 0)
        self.assertEqual(active.read_text(encoding="utf-8"), self.m.core())
        self.assertEqual(other.read_text(), "custom")
        self.assertEqual(self.cfg.read_text(), "# keep")
        self.assertFalse((self.home / ".agents/skills").exists())

    def test_round_trip(self):
        self.assertEqual(self.invoke("--apply"), 1)
        self.assertEqual(self.cfg.read_text(), "# keep")
        self.assertEqual(self.invoke("--apply", "--verified", "codex"), 1)
        self.assertFalse((self.home / ".gemini/config/mcp_config.json").exists())
        self.assertEqual(self.invoke("--apply", "--verified", "agy"), 0)
        files = [self.cfg, self.cfg.parent / "hooks.json", self.home / ".gemini/config/mcp_config.json"]
        before = [p.stat().st_mtime_ns for p in files]
        self.assertEqual(self.invoke("--apply"), 0)
        self.assertEqual(self.invoke(), 0)
        self.assertEqual(before, [p.stat().st_mtime_ns for p in files])
        self.assertIn("other", self.m.read(files[1]))
        self.assertEqual(set(tomllib.loads(self.m.read(self.cfg))["mcp_servers"]), {"demo"})
        self.assertIn("共通", self.m.read(self.cfg.parent / "AGENTS.md"))
        self.source.write_text("{}")
        self.assertEqual(self.invoke("--apply"), 1)
        self.assertEqual(self.cfg.read_text().strip(), "# keep")
        self.assertFalse(self.m.obj(files[2])["mcpServers"])

    def test_empty_agy_mcp_config(self):
        # agyの初回起動が残す0バイトのmcp_config.jsonで止まらない。
        path = self.home / ".gemini/config/mcp_config.json"
        path.write_text("")
        self.assertEqual(self.m.obj(path), {})
        self.assertEqual(self.invoke("--apply"), 1)
        self.assertEqual(self.invoke("--apply", "--verified", "codex"), 1)
        self.assertEqual(self.invoke("--apply", "--verified", "agy"), 0)
        self.assertIn("demo", self.m.obj(path)["mcpServers"])

    def test_codex_drops_marker(self):
        # Codex が config.toml を書き直して begin の印を落としても、管理した項目を外せる。
        self.invoke("--apply")
        self.invoke("--apply", "--verified", "codex")
        self.invoke("--apply", "--verified", "agy")
        text = self.cfg.read_text(encoding="utf-8")
        self.assertIn("# toolkit demo begin", text)
        self.cfg.write_text(text.replace("# toolkit demo begin" + chr(10), ""), encoding="utf-8")
        self.source.write_text("{}")
        self.invoke("--apply")
        text = self.cfg.read_text(encoding="utf-8")
        self.assertNotIn("demo", tomllib.loads(text).get("mcp_servers", {}))
        self.assertNotIn("# toolkit demo", text)
        self.assertIn("# keep", text)

    def test_conflicts(self):
        extra = self.home / ".local/share/orca/codex-accounts/demo/home"
        extra.mkdir(parents=True)
        (extra / ".orca-managed-home").touch()
        self.assertIn(extra, self.m.homes())
        # 古い Orca（311C4W991 の 2026-12-05 作成のホーム）は印の名前が違う
        linked = self.home / "orca/codex-accounts/old/home"
        linked.mkdir(parents=True)
        (linked / ".orca-managed-home-linked").write_text("old")
        self.assertIn(linked, self.m.homes())
        path = extra / "AGENTS.md"
        path.write_text("manual")
        sync = self.m.Sync(True)
        sync.instructions(extra, self.m.core())
        self.assertEqual(path.read_text(), "manual")
        self.cfg.write_text('[mcp_servers.demo]' + chr(10) + 'command = "manual"')
        self.m.sync_server(sync, self.cfg.parent, "codex", "demo", None)
        self.assertIn("manual", self.cfg.read_text())
        self.assertEqual(len(sync.issues), 2)

    def test_windows_paths(self):
        check = runpy.run_path(str(ROOT / "hooks/delete-guard.py"))["check"]
        root = ntpath.normpath("C:/Users/Test User/Projects")
        win = SimpleNamespace(name="nt", path=ntpath, sep=chr(92))
        with patch.dict(check.__globals__, os=win, ROOTS=[root]):
            target = ntpath.join(root.lower(), "sample.txt")
            self.assertTrue(check('Remove-Item -LiteralPath "' + target + '"', 'C:/temp'))
            self.assertTrue(check('rm "' + target + '"', 'C:/temp'))
            self.assertFalse(check('Remove-Item C:/temp/sample.txt', root))
        with patch.object(self.m, "WIN", True):
            self.assertTrue(self.m.codex_spec()["PreToolUse"][0]["hooks"][0]["command"].startswith("py -3"))


if __name__ == "__main__":
    unittest.main()
