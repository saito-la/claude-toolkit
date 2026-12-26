"""orca-updater-guard.py の、部分取得の判定と退避の条件を、手元の HTTP サーバーと一時フォルダで検査する。"""
from http.server import BaseHTTPRequestHandler, HTTPServer
import importlib.util
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "tools/orca/orca-updater-guard.py"
spec = importlib.util.spec_from_file_location("orca_updater_guard", SCRIPT)
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)

BODY = bytes(5000)


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        first, last = map(int, self.headers["Range"].split("=")[1].split("-"))
        if self.path == "/redirect":
            self.send_response(302)
            self.send_header("Location", "/whole")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if self.path == "/missing":
            self.send_error(404)
            return
        part = BODY[first:last + 1] if self.path == "/partial" else BODY
        self.send_response(200 if self.path == "/whole" else 206)
        if self.path == "/partial":
            self.send_header("Content-Range", f"bytes {first}-{last}/{len(BODY)}")
        self.send_header("Content-Length", str(len(part)))
        self.end_headers()
        self.wfile.write(part)

    def log_message(self, *args):
        pass


class Probe(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), Handler)
        cls.base = f"http://127.0.0.1:{cls.server.server_port}"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def test_states(self):
        for path, want in (("/partial", "ok"), ("/whole", "broken"), ("/redirect", "broken"),
                           ("/no-content-range", "broken"), ("/missing", "unknown")):
            with self.subTest(path):
                self.assertEqual(guard.probe(self.base + path)[0], want)

    def test_unreachable(self):
        self.assertEqual(guard.probe("http://127.0.0.1:1/")[0], "unknown")


class Run(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cache = Path(tmp.name) / "orca-updater"
        (self.cache / "pending").mkdir(parents=True)
        self.src = self.cache / "installer.exe"
        self.bak = self.cache / "installer.exe.bak"
        self.later = time.time() + 3600
        p = patch.object(guard, "HOME", Path(tmp.name) / "guard")
        p.start()
        self.addCleanup(p.stop)

    def go(self, state="broken", dry=False, now=None):
        return guard.run(dry, self.cache, lambda: (state, "test"), now or self.later)

    def test_moves_and_keeps_one_generation(self):
        for body in (b"first", b"second"):
            self.src.write_bytes(body)
            self.assertEqual(self.go(), 0)
            self.assertFalse(self.src.exists())
            self.assertEqual(self.bak.read_bytes(), body)
        self.assertEqual(sorted(p.name for p in self.cache.iterdir()), ["installer.exe.bak", "pending"])

    def test_left_alone(self):
        self.src.write_bytes(b"x")
        cases = {"部分取得が効く": dict(state="ok"), "確かめられない": dict(state="unknown"),
                 "dry-run": dict(dry=True), "作られた直後": dict(now=time.time())}
        for name, kw in cases.items():
            with self.subTest(name):
                self.assertEqual(self.go(**kw), 0)
                self.assertTrue(self.src.exists())
                self.assertFalse(self.bak.exists())

    def test_waits_while_pending_is_moving(self):
        self.src.write_bytes(b"x")
        (self.cache / "pending" / "temp-orca-windows-setup.exe").write_bytes(b"y")
        real = Path.stat

        def stat(path, **kw):
            st = real(path, **kw)
            if path.name != "installer.exe":
                return st
            return type("Old", (), dict(st_mtime=0, st_ctime=0, st_mode=st.st_mode))()

        with patch.object(Path, "stat", stat):
            self.go(now=time.time())
        self.assertTrue(self.src.exists())

    def test_absent_does_not_probe(self):
        self.assertEqual(guard.run(False, self.cache, lambda: self.fail("確かめに行った"), self.later), 0)

    def test_locked_file_is_retried_later(self):
        self.src.write_bytes(b"x")
        with patch.object(guard.os, "replace", side_effect=PermissionError("使用中")):
            self.assertEqual(self.go(), 1)
        self.assertTrue(self.src.exists())


if __name__ == "__main__":
    unittest.main()
