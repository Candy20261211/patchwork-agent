#!/usr/bin/env python3
"""/knit contract test (15a-knit): starts the server on a free port and checks
determinism, headers, ETag/304, 400s, HEAD, PNG 900x900, coverage.

Run:  python3 tests/test_knit.py
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)

PATTERNS = {"snowflake", "reindeer", "cat", "zigzag", "stripe"}
PALETTES = {"ugly_moss", "candy_blood", "neon_moss", "retro_rust"}


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def raw(url: str, headers: dict | None = None, method: str | None = None):
    """Return (status, headers, body_bytes); non-2xx comes back as HTTPError."""
    req = urllib.request.Request(url, headers=headers or {}, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()


class KnitTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="patchwork_knit_")
        cls.port = free_port()
        cls.base = f"http://127.0.0.1:{cls.port}"
        env = dict(os.environ, PORT=str(cls.port), PATCHWORK_DATA=cls.tmp,
                   PATCHWORK_BASE=cls.base)
        cls.proc = subprocess.Popen([sys.executable, "server.py"], cwd=APP, env=env,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        for _ in range(60):
            try:
                raw(cls.base + "/api/state")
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

    def test_1_same_seed_same_svg_bytes(self):
        s1, h1, b1 = raw(self.base + "/knit?seed=ugly-cat")
        s2, h2, b2 = raw(self.base + "/knit?seed=ugly-cat")
        self.assertEqual((s1, s2), (200, 200))
        self.assertEqual(h1["Content-Type"], "image/svg+xml; charset=utf-8")
        self.assertEqual(hashlib.sha256(b1).hexdigest(), hashlib.sha256(b2).hexdigest())
        self.assertTrue(b1.startswith(b"<svg "))
        self.assertIn(b'data-seed="ugly-cat"', b1)

    def test_2_different_seed_different_svg(self):
        _, _, a = raw(self.base + "/knit?seed=ugly-cat")
        _, _, b = raw(self.base + "/knit?seed=other")
        self.assertNotEqual(hashlib.sha256(a).hexdigest(), hashlib.sha256(b).hexdigest())

    def test_3_png_is_900x900(self):
        st, h, b = raw(self.base + "/knit.png?seed=ugly-cat")
        self.assertEqual(st, 200)
        self.assertEqual(h["Content-Type"], "image/png")
        self.assertTrue(b.startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertEqual(b[12:16], b"IHDR")
        w, hh = struct.unpack(">II", b[16:24])
        self.assertEqual((w, hh), (900, 900))

    def test_4_headers_and_etag_format(self):
        st, h, _ = raw(self.base + "/knit?seed=ugly-cat")
        self.assertEqual(st, 200)
        self.assertIn(h["ETag"], ['"knit-%s"' % hashlib.sha256(b"ugly-cat|24|24").hexdigest()[:16]])
        self.assertIn(h["X-Knit-Pattern"], PATTERNS)
        self.assertIn(h["X-Knit-Palette"], PALETTES)
        self.assertEqual(h["X-Knit-Wh"], "24x24")
        self.assertIn("max-age=31536000", h["Cache-Control"])
        # custom w/h show up in X-Knit-Wh, pattern/palette stay put
        _, h2, _ = raw(self.base + "/knit?seed=ugly-cat&w=16&h=40")
        self.assertEqual(h2["X-Knit-Wh"], "16x40")
        self.assertEqual((h2["X-Knit-Pattern"], h2["X-Knit-Palette"]),
                         (h["X-Knit-Pattern"], h["X-Knit-Palette"]))

    def test_5_bad_params_400(self):
        st, _, b = raw(self.base + "/knit?seed=")
        self.assertEqual(st, 400)
        self.assertEqual(json.loads(b)["error"], "seed is required (any non-empty string)")
        st, _, b = raw(self.base + "/knit?seed=a&w=99")
        self.assertEqual(st, 400)
        self.assertEqual(json.loads(b)["error"], "w out of range 8..48")
        st, _, b = raw(self.base + "/knit?seed=a&h=7")
        self.assertEqual(st, 400)
        self.assertEqual(json.loads(b)["error"], "h out of range 8..48")
        st, _, b = raw(self.base + "/knit?seed=a&w=abc")
        self.assertEqual(st, 400)
        self.assertIn("integer", json.loads(b)["error"])

    def test_6_if_none_match_304(self):
        _, h, _ = raw(self.base + "/knit?seed=ugly-cat")
        etag = h["ETag"]
        st, _, b = raw(self.base + "/knit?seed=ugly-cat", headers={"If-None-Match": etag})
        self.assertEqual(st, 304)
        self.assertEqual(b, b"")
        st, _, _ = raw(self.base + "/knit?seed=ugly-cat", headers={"If-None-Match": '"knit-nope"'})
        self.assertEqual(st, 200)

    def test_7_coverage_all_patterns_and_palettes(self):
        seen_p, seen_pal = set(), set()
        for i in range(100):
            st, h, _ = raw(self.base + "/knit.json?seed=s%d" % i)
            self.assertEqual(st, 200)
            seen_p.add(h["X-Knit-Pattern"])
            seen_pal.add(h["X-Knit-Palette"])
        self.assertEqual(seen_p, PATTERNS)
        self.assertEqual(seen_pal, PALETTES)

    def test_8_json_grid_shape(self):
        st, h, b = raw(self.base + "/knit.json?seed=ugly-cat&w=12&h=9")
        self.assertEqual(st, 200)
        self.assertEqual(h["Content-Type"], "application/json; charset=utf-8")
        d = json.loads(b)
        self.assertEqual((d["seed"], d["w"], d["h"]), ("ugly-cat", 12, 9))
        self.assertEqual(len(d["rows"]), 9)
        self.assertTrue(all(len(r) == 12 for r in d["rows"]))
        self.assertTrue(set("".join(d["rows"])) <= set("12345"))
        self.assertEqual(len(d["colors"]), 5)

    def test_9_head_and_list(self):
        st, h, b = raw(self.base + "/knit?seed=ugly-cat&w=24&h=24", method="HEAD")
        self.assertEqual(st, 200)
        self.assertEqual(b, b"")
        self.assertIn(h["X-Knit-Pattern"], PATTERNS)
        self.assertTrue(h["ETag"].startswith('"knit-'))
        st, h, b = raw(self.base + "/knit/list")
        self.assertEqual(st, 200)
        d = json.loads(b)
        self.assertEqual(set(d["patterns"]), PATTERNS)
        self.assertEqual(set(d["palettes"]), PALETTES)
        self.assertEqual(d["w_range"], [8, 48])


if __name__ == "__main__":
    unittest.main(verbosity=2)
