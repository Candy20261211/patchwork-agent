#!/usr/bin/env python3
"""Connector wiring test for Patchwork.

Proves the Firecrawl connector is really used at run time:
  - sprite-env connectors find firecrawl -> gateway URL parsed and cached
  - own /demo/* pages resolve to the public URL and go through the gateway
  - gateway down -> loopback fallback (page still works)
  - external URLs go through the gateway
  - no connector -> plain GET (local runs unchanged)

Run:  python3 tests/test_connector.py
"""
from __future__ import annotations

import http.server
import json
import os
import shutil
import socket
import stat
import sys
import tempfile
import threading
import unittest
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)
sys.path.insert(0, APP)

import agent  # noqa: E402

SHOP_A = open(os.path.join(APP, "demo", "shop-a.html"), encoding="utf-8").read()
PUBLIC_BASE = "https://patchwork-test.sprites.app"


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def make_site(port: int):
    """Tiny static server pretending to be our own public site."""

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            if self.path.startswith("/demo/shop-a.html"):
                body = SHOP_A.encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                self.send_response(404)
                self.end_headers()

        def log_message(self, *a):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def make_gateway(port: int, calls: list, fail: bool = False):
    """Fake Firecrawl connector gateway: POST /v2/scrape {url} -> {data: {html}}."""
    local = f"http://127.0.0.1:{os.environ.get('_TEST_SITE_PORT', '')}"

    class H(http.server.BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n).decode() or "{}")
            calls.append({"path": self.path, "url": body.get("url"),
                          "auth": self.headers.get("Authorization")})
            if fail:
                self.send_response(502)
                self.end_headers()
                return
            path = "/demo/shop-a.html"
            with urllib.request.urlopen(local + path, timeout=10) as r:
                html = r.read().decode()
            out = json.dumps({"success": True, "data": {"html": html}}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

        def log_message(self, *a):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def fake_sprite_env(dirpath: str, out_text: str, counter: str) -> None:
    """Stub `sprite-env`: answer `connectors find firecrawl` with out_text,
    every other connector with match=none (like a Sprite that only has one)."""
    p = os.path.join(dirpath, "sprite-env")
    with open(p, "w", encoding="utf-8") as f:
        f.write("#!/bin/sh\n")
        f.write(f'echo x >> "{counter}"\n')
        f.write('if [ "$3" = "firecrawl" ]; then\n')
        f.write("  printf '%s' '" + out_text.replace("'", "'\"'\"'") + "'\n")
        f.write("else\n")
        f.write('  printf \'%s\\n\' \'{"match":"none"}\'\n')
        f.write("fi\n")
    os.chmod(p, os.stat(p).st_mode | stat.S_IXUSR)


class ConnectorTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.site_port = free_port()
        os.environ["_TEST_SITE_PORT"] = str(cls.site_port)
        cls.site = make_site(cls.site_port)
        cls.gw_port = free_port()
        cls.calls: list = []
        cls.gw = make_gateway(cls.gw_port, cls.calls)
        cls.gw_down_port = free_port()
        cls.bad_calls: list = []
        cls.bad_gw = make_gateway(cls.gw_down_port, cls.bad_calls, fail=True)

    @classmethod
    def tearDownClass(cls):
        for s in (cls.site, cls.gw, cls.bad_gw):
            s.shutdown()

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="patchwork_conn_")
        self.bindir = tempfile.mkdtemp(prefix="patchwork_bin_")
        self.counter = os.path.join(self.tmp, "sprite-env.calls")
        self.old_env = dict(os.environ)
        self.old_path = os.environ.get("PATH", "")
        os.environ["PATCHWORK_DATA"] = self.tmp
        os.environ["PORT"] = str(self.site_port)
        os.environ.pop("PATCHWORK_FIRECRAWL_GATEWAY", None)
        os.environ.pop("PATCHWORK_PUBLIC_BASE", None)

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.old_env)
        os.environ["PATH"] = self.old_path
        shutil.rmtree(self.tmp, ignore_errors=True)
        shutil.rmtree(self.bindir, ignore_errors=True)

    # ---------------------------------------------------------------- parsing

    def test_explain_gateway_shapes(self):
        nested = json.dumps({"match": "connected",
                             "connector": {"gateway_base_url": "http://gw/x", "match": "connected"}})
        self.assertEqual(agent._explain_gateway(nested), ("http://gw/x", "connected"))
        flat = json.dumps({"firecrawl": {"gateway_base_url": "http://gw/f/"}})
        self.assertEqual(agent._explain_gateway(flat), ("http://gw/f", ""))
        text = 'match: connected\ngateway_base_url: "http://gw/t/"\n'
        self.assertEqual(agent._explain_gateway(text), ("http://gw/t", ""))
        self.assertEqual(agent._explain_gateway('{"match": "restricted"}'), ("", "restricted"))
        self.assertEqual(agent._explain_gateway("nothing here"), ("", ""))

    def test_discovery_runs_once_and_caches(self):
        monkey = json.dumps({"match": "connected",
                             "connector": {"gateway_base_url": f"http://127.0.0.1:{self.gw_port}"}})
        fake_sprite_env(self.bindir, monkey + "\n", self.counter)
        os.environ["PATH"] = self.bindir + ":" + self.old_path
        gw = agent.firecrawl_gateway()
        self.assertEqual(gw, f"http://127.0.0.1:{self.gw_port}")
        with open(os.path.join(self.tmp, "connectors.json")) as f:
            cache = json.load(f)
        self.assertEqual(cache["firecrawl"]["gateway_base_url"], gw)
        # second call must come from the cache, not another sprite-env spawn
        with open(self.counter) as f:
            before = len(f.read().splitlines())
        self.assertEqual(agent.firecrawl_gateway(), gw)
        with open(self.counter) as f:
            after = len(f.read().splitlines())
        self.assertEqual(after, before)

    # ---------------------------------------------------------------- routing

    def _setup_connector(self):
        monkey = json.dumps({"match": "connected",
                             "connector": {"gateway_base_url": f"http://127.0.0.1:{self.gw_port}"}})
        fake_sprite_env(self.bindir, monkey + "\n", self.counter)
        os.environ["PATH"] = self.bindir + ":" + self.old_path
        with open(os.path.join(self.tmp, "public_base.txt"), "w") as f:
            f.write(PUBLIC_BASE + "\n")

    def test_own_page_goes_through_connector_via_public_url(self):
        self._setup_connector()
        self.calls.clear()
        job = {"id": "demo-a", "url": "/demo/shop-a.html",
               "condition": {"type": "price_below", "value": 40}}
        out = agent.run_watch(job, base=f"http://127.0.0.1:{self.site_port}")
        run, lesson = out["run"], out["lesson"]
        self.assertEqual(run["via"], "firecrawl")
        self.assertEqual(lesson["via"], "firecrawl")
        self.assertEqual(run["url"], PUBLIC_BASE + "/demo/shop-a.html")
        self.assertEqual(run["steps"], 5)
        self.assertTrue(run["reported"])
        self.assertAlmostEqual(run["price"], 29.0)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.calls[0]["path"], "/v2/scrape")
        self.assertEqual(self.calls[0]["url"], PUBLIC_BASE + "/demo/shop-a.html")
        self.assertIsNone(self.calls[0]["auth"])  # gateway attaches creds itself

    def test_gateway_failure_falls_back_to_loopback(self):
        monkey = json.dumps({"match": "connected",
                             "connector": {"gateway_base_url": f"http://127.0.0.1:{self.gw_down_port}"}})
        fake_sprite_env(self.bindir, monkey + "\n", self.counter)
        os.environ["PATH"] = self.bindir + ":" + self.old_path
        with open(os.path.join(self.tmp, "public_base.txt"), "w") as f:
            f.write(PUBLIC_BASE + "\n")
        job = {"id": "demo-a", "url": "/demo/shop-a.html",
               "condition": {"type": "price_below", "value": 40}}
        out = agent.run_watch(job, base=f"http://127.0.0.1:{self.site_port}")
        self.assertEqual(out["run"]["via"], "loopback-fallback")
        self.assertTrue(out["run"]["reported"])
        self.assertAlmostEqual(out["run"]["price"], 29.0)
        self.assertEqual(len(self.bad_calls), 1)

    def test_external_url_uses_connector(self):
        self._setup_connector()
        self.calls.clear()
        html = agent.fetch("https://shop.example.com/item/1")
        self.assertEqual(agent.LAST_FETCH["via"], "firecrawl")
        self.assertIn("$29.00", html)
        self.assertEqual(self.calls[0]["url"], "https://shop.example.com/item/1")

    def test_no_connector_is_plain_direct(self):
        os.environ["PATH"] = self.old_path
        job = {"id": "demo-a", "url": "/demo/shop-a.html",
               "condition": {"type": "price_below", "value": 40}}
        out = agent.run_watch(job, base=f"http://127.0.0.1:{self.site_port}")
        self.assertEqual(out["run"]["via"], "direct")
        self.assertEqual(out["run"]["url"], f"http://127.0.0.1:{self.site_port}/demo/shop-a.html")
        self.assertTrue(out["run"]["reported"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
