"""install.py の statusLine 設定と秘書の bot の配置の検証。"""
import importlib.util
import json
import os
import re
import tempfile
import unittest
from pathlib import Path, PurePosixPath
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("toolkit_install", ROOT / "install.py")
MOD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MOD)


class ShellTests(unittest.TestCase):
    def test_no_wide_char_right_after_variable(self):
        """macOSのbash 3.2は、$nameの直後の全角文字を変数名の続きと読む（guides/SHELL.md 1章）"""
        bad = [f"{p.relative_to(ROOT)}:{n}" for p in ROOT.rglob("*.sh")
               for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1)
               if not line.lstrip().startswith("#") and re.search(r"\$[A-Za-z_][A-Za-z0-9_]*[^\x00-\x7f]", line)]
        self.assertEqual(bad, [])


class AgyStatuslineTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        claude = self.home / ".claude"
        claude.mkdir()
        (claude / "agy_statusline.py").write_text("# stub\n", encoding="utf-8")
        self.settings_path = self.home / ".gemini" / "antigravity-cli" / "settings.json"
        self.settings_path.parent.mkdir(parents=True)

    def test_windows_command_has_no_quotes_when_no_spaces(self):
        script = self.home / ".claude" / "agy_statusline.py"
        with (
            patch.object(MOD.platform, "system", return_value="Windows"),
            patch.object(MOD, "_windows_short_path", side_effect=lambda p: p.replace(" ", "~")),
            patch.object(MOD.sys, "executable", r"C:\Python312\python.exe"),
        ):
            cmd = MOD._agy_statusline_command(script)
        self.assertNotIn('"', cmd)
        self.assertTrue(cmd.startswith("C:/Python312/python.exe "))
        self.assertTrue(cmd.endswith("/.claude/agy_statusline.py"))

    def test_posix_command_quotes_script_path(self):
        script = PurePosixPath("/Users/Test User/.claude/agy_statusline.py")
        with patch.object(MOD.platform, "system", return_value="Darwin"):
            cmd = MOD._agy_statusline_command(script)
        self.assertEqual(cmd, 'python3 "/Users/Test User/.claude/agy_statusline.py"')

    def test_ensure_agy_statusline_updates_quoted_command_and_preserves_custom(self):
        script = self.home / ".claude" / "agy_statusline.py"
        quoted = f'C:/Python312/python.exe "{str(script).replace(os.sep, "/")}"'
        self.settings_path.write_text(
            json.dumps({"trustedFolders": ["C:/work"], "statusLine": {"type": "command", "command": quoted}}),
            encoding="utf-8",
        )
        with (
            patch.object(MOD, "CLAUDE", self.home / ".claude"),
            patch.object(MOD.Path, "home", return_value=self.home),
            patch.object(MOD.shutil, "which", return_value="agy"),
            patch.object(MOD.platform, "system", return_value="Windows"),
            patch.object(MOD, "_windows_short_path", side_effect=lambda p: p.replace(" ", "~")),
            patch.object(MOD.sys, "executable", r"C:\Python312\python.exe"),
        ):
            MOD.ensure_agy_statusline(dry=False, quiet=True)
            updated = json.loads(self.settings_path.read_text(encoding="utf-8"))
            self.assertNotIn('"', updated["statusLine"]["command"])
            self.assertEqual(updated["trustedFolders"], ["C:/work"])

            # 別の仕組みの statusLine は上書きしない
            self.settings_path.write_text(
                json.dumps({"statusLine": {"type": "command", "command": "custom-bar"}}),
                encoding="utf-8",
            )
            MOD.ensure_agy_statusline(dry=False, quiet=True)
            preserved = json.loads(self.settings_path.read_text(encoding="utf-8"))
            self.assertEqual(preserved["statusLine"]["command"], "custom-bar")


class OrcaBotsTests(unittest.TestCase):
    """秘書の bot の SOUL.md・settings.json を、写しだけ正本に合わせる（place_orca_bots）。"""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.home = base / "home"
        self.root = base / "toolkit"
        orca = self.root / "tools" / "orca"
        orca.mkdir(parents=True)
        self.soul = f"# 秘書の bot\n\nこのファイルは {MOD.BOT_SOUL_SIGN} への symlink。\n\n- 新しい規則\n"
        (orca / "bot-SOUL.md").write_text(self.soul, encoding="utf-8")
        (orca / "bot-settings.json").write_text('{"permissions": {"deny": ["Agent"]}}\n', encoding="utf-8")
        self.bots = self.home / ".orca" / "bots"

    def bot(self, name, soul):
        d = self.bots / name
        d.mkdir(parents=True)
        (d / "SOUL.md").write_text(soul, encoding="utf-8")
        return d

    def run_place(self, mode="copy", dry=False):
        with patch.object(MOD.Path, "home", return_value=self.home):
            MOD.place_orca_bots(self.root, mode, dry=dry, quiet=True)

    def test_copy_is_refreshed_and_settings_placed(self):
        rio = self.bot("rio", f"# 秘書の bot\r\n\r\nこのファイルは {MOD.BOT_SOUL_SIGN} への symlink。\r\n\r\n- 古い規則\r\n")
        own = self.bot("own", "# 自分で書いた bot\n")
        self.run_place()
        self.assertEqual((rio / "SOUL.md").read_text(encoding="utf-8"), self.soul)
        self.assertIn("Agent", (rio / ".claude" / "settings.json").read_text(encoding="utf-8"))
        self.assertTrue((rio / ".claude" / MOD.BOT_SETTINGS_STAMP).is_file())
        self.assertEqual((own / "SOUL.md").read_text(encoding="utf-8"), "# 自分で書いた bot\n")
        self.assertFalse((own / ".claude").exists())

    def test_dry_run_changes_nothing(self):
        rio = self.bot("rio", f"{MOD.BOT_SOUL_SIGN}\n- 古い規則\n")
        self.run_place(dry=True)
        self.assertIn("古い規則", (rio / "SOUL.md").read_text(encoding="utf-8"))
        self.assertFalse((rio / ".claude").exists())

    def test_settings_follow_upstream_unless_owner_edited(self):
        rio = self.bot("rio", self.soul)
        self.run_place()
        dest = rio / ".claude" / "settings.json"
        # 正本が変わり、置いたままなら置き直す
        (self.root / "tools" / "orca" / "bot-settings.json").write_text(
            '{"permissions": {"deny": ["Agent", "Workflow"]}}\n', encoding="utf-8")
        self.run_place()
        self.assertIn("Workflow", dest.read_text(encoding="utf-8"))
        # 持ち主が直したものは触らない
        dest.write_text('{"model": "sonnet"}\n', encoding="utf-8")
        (self.root / "tools" / "orca" / "bot-settings.json").write_text('{"permissions": {}}\n', encoding="utf-8")
        self.run_place()
        self.assertEqual(dest.read_text(encoding="utf-8"), '{"model": "sonnet"}\n')

    def test_symlink_mode_replaces_copy_with_link(self):
        rio = self.bot("rio", f"{MOD.BOT_SOUL_SIGN}\n- 古い規則\n")
        try:
            (self.home / "probe").symlink_to(self.root)
        except OSError:
            self.skipTest("この端末では symlink を作れない")
        self.run_place(mode="symlink")
        self.assertTrue((rio / "SOUL.md").is_symlink())
        self.assertEqual((rio / "SOUL.md").read_text(encoding="utf-8"), self.soul)
        self.assertTrue((rio / ".claude" / "settings.json").is_symlink())
        self.assertFalse((rio / ".claude" / MOD.BOT_SETTINGS_STAMP).exists())


if __name__ == "__main__":
    unittest.main()
