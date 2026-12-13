"""install.py の statusLine 設定の検証。"""
import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path, PurePosixPath
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("toolkit_install", ROOT / "install.py")
MOD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MOD)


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


if __name__ == "__main__":
    unittest.main()
