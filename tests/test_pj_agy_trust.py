"""pj-agy-trust.py の範囲と、settings.json の書き足しの検証。"""
import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("agy_trust", ROOT / "skills/pj/scripts/pj-agy-trust.py")
MOD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MOD)


class AgyTrustTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(os.path.realpath(tmp.name))
        self.project = self.home / "Projects/owner/app"
        self.work = self.home / "orca/workspaces/app/app-1"
        self.outside = self.home / "Downloads/x/y"
        for d in (self.project / "sub", self.work, self.outside):
            d.mkdir(parents=True)
        self.path = self.home / ".gemini/antigravity-cli/settings.json"

    def write(self, text):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(text, encoding="utf-8")

    def test_only_inside_scope(self):
        add = MOD.add([self.work, self.project / "sub", self.outside, self.home, self.home / "Projects",
                       self.home / "orca/workspaces", self.home / "Projects/../Downloads/x",
                       self.home / "Projects/none"], self.home)
        self.assertEqual(add, [str(self.work), str(self.project / "sub")])

    @unittest.skipIf(os.name == "nt", "symlink に権限が要る")
    def test_link_to_outside_is_not_trusted(self):
        link = self.home / "Projects/owner/link"
        link.symlink_to(self.outside)
        self.assertEqual(MOD.add([link], self.home), [])
        self.assertNotIn(link, MOD.existing(self.home))

    def test_keeps_other_settings_and_is_idempotent(self):
        self.write(json.dumps({"statusLine": {"command": "a & b"}, "trustedWorkspaces": ["/old", str(self.work)]}))
        self.assertEqual(MOD.add(MOD.existing(self.home), self.home), [str(self.project)])
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8")), {
            "statusLine": {"command": "a & b"}, "trustedWorkspaces": ["/old", str(self.work), str(self.project)]})
        before = self.path.read_bytes()
        self.assertEqual(MOD.add(MOD.existing(self.home), self.home), [])
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual([p.name for p in self.path.parent.iterdir()], ["settings.json"])

    def test_broken_settings_are_left_alone(self):
        for text in ("{broken", "[]", '{"trustedWorkspaces": "x"}'):
            self.write(text)
            with self.assertRaises(ValueError):
                MOD.add([self.work], self.home)
            self.assertEqual(self.path.read_text(encoding="utf-8"), text)

    def test_concurrent_write_is_not_lost(self):
        self.write("{}")
        real, calls = MOD.shutil.copymode, []

        def other_writer(src, dst):
            real(src, dst)
            if not calls:
                calls.append(1)
                self.write('{"trustedWorkspaces": ["/other"], "title": 1}')
        MOD.shutil.copymode = other_writer
        self.addCleanup(setattr, MOD.shutil, "copymode", real)
        MOD.add([self.work], self.home)
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8")),
                         {"trustedWorkspaces": ["/other", str(self.work)], "title": 1})


if __name__ == "__main__":
    unittest.main()
