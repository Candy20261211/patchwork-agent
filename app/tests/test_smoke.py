#!/usr/bin/env python3
"""Smoke test for Patchwork: starts the server on a free port, drives the demo
watches over HTTP, and checks the promises the page makes.

Run:  python3 tests/test_smoke.py
"""
from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def post(url: str, payload: dict) -> dict:
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), method="POST",
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode())


def get(url: str) -> str:
    with urllib.request.urlopen(url, timeout=30) as r:
        return r.read().decode()


class PatchworkTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="patchwork_test_")
        cls.port = free_port()
        cls.base = f"http://127.0.0.1:{cls.port}"
        env = dict(os.environ, PORT=str(cls.port), PATCHWORK_DATA=cls.tmp,
                   PATCHWORK_BASE=cls.base)
        cls.env = env
        cls.proc = subprocess.Popen([sys.executable, "server.py"], cwd=APP, env=env,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        for _ in range(60):
            try:
                get(cls.base + "/api/state")
                break
            except Exception:  # noqa: BLE001
                time.sleep(0.2)
        else:
            raise RuntimeError("server did not come up")

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        try:
            cls.proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            cls.proc.kill()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_1_clean_sweater(self):
        html = get(self.base + "/sweater")
        self.assertIn("clean - no patches yet", html)
        self.assertEqual(html.count('class="patch"'), 0)

    def test_2_first_watch_explores_five_steps(self):
        r = post(self.base + "/api/watch", {"id": "demo-a"})["run"]
        self.assertEqual(r["mode"], "explore")
        self.assertEqual(r["steps"], 5)
        self.assertTrue(r["matched"])
        self.assertTrue(r["reported"])
        self.assertEqual(r["audit"], "")
        self.assertAlmostEqual(r["price"], 29.0)

    def test_3_second_watch_recalls_two_steps_and_refuses(self):
        r = post(self.base + "/api/watch", {"id": "demo-b"})["run"]
        self.assertEqual(r["mode"], "recall")
        self.assertEqual(r["steps"], 2)
        self.assertTrue(r["matched"])          # $38 < 40, looks like a match
        self.assertFalse(r["reported"])        # but the audit refuses it
        self.assertIn("sold out", r["audit"])
        self.assertAlmostEqual(r["price"], 38.0)

    def test_4_patches_equal_lessons_and_delete_drops_one(self):
        state = json.loads(get(self.base + "/api/state"))
        self.assertEqual(state["lessons"], 2)
        self.assertEqual(state["patches"], 2)
        html = get(self.base + "/sweater")
        self.assertEqual(html.count('class="patch"'), 2)
        self.assertIn("2 patches = 2 lessons on disk", html)
        lessons = get(self.base + "/lessons")
        self.assertIn("demo-a", lessons)
        self.assertIn("demo-b", lessons)
        runs = get(self.base + "/runs")
        self.assertIn("<b>5</b>", runs)
        self.assertIn("<b>2</b>", runs)
        lid = state["last_runs"][-1]["lesson_id"]
        post(self.base + "/api/lesson/delete", {"id": lid})
        self.assertEqual(json.loads(get(self.base + "/api/state"))["lessons"], 1)
        self.assertEqual(get(self.base + "/sweater").count('class="patch"'), 1)

    def test_5_reset_and_tick(self):
        post(self.base + "/api/reset", {})
        self.assertEqual(json.loads(get(self.base + "/api/state"))["lessons"], 0)
        out = subprocess.run([sys.executable, "tick.py"], cwd=APP, env=self.env,
                             capture_output=True, text=True, timeout=60)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertIn("demo-a: mode=explore steps=5", out.stdout)
        self.assertIn("demo-b: mode=recall steps=2", out.stdout)
        self.assertIn("reported=False audit=refused", out.stdout)
        self.assertEqual(json.loads(get(self.base + "/api/state"))["lessons"], 2)

    def test_6_patch_label_never_spills_out_of_its_patch(self):
        sys.path.insert(0, APP)
        import importlib
        server = importlib.import_module("server")
        items = [{"id": "a", "site": "x", "selector": ".price-now", "learned": "short"},
                 {"id": "b", "site": "y", "selector": "#product-price-main-inside", "learned": "long"}]
        svg = server.sweater_svg(items)
        self.assertIn("#product-\u2026", svg)          # truncated, not sliced mid-glyph
        lens = [float(x) for x in __import__("re").findall(r'textLength="([0-9.]+)"', svg)]
        self.assertEqual(len(lens), 2)
        self.assertTrue(all(v <= 48 for v in lens), lens)   # pw 58 minus 5px padding each side

    def test_7_source_zip_is_downloadable_and_has_no_data(self):
        import io
        import zipfile
        with urllib.request.urlopen(self.base + "/patchwork-src.zip", timeout=30) as r:
            self.assertEqual(r.headers.get("Content-Type"), "application/zip")
            raw = r.read()
        self.assertTrue(raw.startswith(b"PK"))
        names = zipfile.ZipFile(io.BytesIO(raw)).namelist()
        for want in ("agent.py", "server.py", "tick.py", "setup.sh", "README.md",
                     "tests/test_smoke.py", "demo/shop-a.html"):
            self.assertIn(want, names)
        self.assertFalse([n for n in names if n.startswith("data/") or "__pycache__" in n], names)


if __name__ == "__main__":
    unittest.main(verbosity=2)
