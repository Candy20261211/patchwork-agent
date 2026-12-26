#!/usr/bin/env python3
"""OpenRouter connector test for Patchwork (the thinking side).

Proves the model is really reached through the Sprites connector gateway
(no API key in the Sprite) and that every model call has a deterministic
fallback when the connector is missing or down:

  - gateway discovery from env / cache / sprite-env (name-aware stub)
  - connectors.json keeps both firecrawl and openrouter entries
  - _phrase_lesson: model writes the lesson line; junk -> heuristic
  - _think_selector: fixed list misses -> model names a selector, run finds the price
  - no connector -> exactly the old 5-step heuristic, no network
  - gateway 500 -> heuristic fallback, run still completes

Run:  python3 tests/test_openrouter.py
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

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)
sys.path.insert(0, APP)

import agent  # noqa: E402

SHOP_C = """<!doctype html><html><head><meta charset="utf-8"><title>Shop C - Lantern</title>
<style>.price-tag{font-size:28px;font-weight:bold}</style></head><body>
<div class="product"><h1>Camp Lantern</h1><p class="stock">In stock</p>
<div class="price-tag">$19.50</div></div></body></html>"""


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def make_model_gateway(port: int, calls: list, reply=None, status: int = 200):
    """Fake OpenRouter connector gateway: POST /chat/completions -> choices."""
    class H(http.server.BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n).decode() or "{}")
            calls.append({"path": self.path, "auth": self.headers.get("Authorization"),
                          "model": body.get("model"),
                          "prompt": (body.get("messages") or [{}])[0].get("content", "")})
            if status != 200:
                self.send_response(status)
                self.end_headers()
                return
            txt = reply(body) if callable(reply) else (reply or "ok")
            out = json.dumps({"choices": [{"message": {"role": "assistant", "content": txt}}]}).encode()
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


def make_shop(port: int):
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            body = SHOP_C.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def fake_sprite_env(dirpath: str, or_gw: str) -> None:
    """Stub sprite-env: firecrawl absent, openrouter connected at or_gw."""
    p = os.path.join(dirpath, "sprite-env")
    doc = json.dumps({"match": "connected", "connector": {"gateway_base_url": or_gw}})
    with open(p, "w", encoding="utf-8") as f:
        f.write("#!/bin/sh\n")
        f.write('if [ "$3" = "openrouter" ]; then\n')
        f.write("  printf '%s' '" + doc.replace("'", "'\"'\"'") + "'\n")
        f.write("else\n")
        f.write('  printf \'%s\\n\' \'{"match":"none"}\'\n')
        f.write("fi\n")
    os.chmod(p, os.stat(p).st_mode | stat.S_IXUSR)


class OpenRouterTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.shop_port = free_port()
        cls.shop = make_shop(cls.shop_port)
        cls.model_port = free_port()
        cls.calls: list = []
        cls.model = make_model_gateway(cls.model_port, cls.calls)
        cls.gw = f"http://127.0.0.1:{cls.model_port}"

    @classmethod
    def tearDownClass(cls):
        for s in (cls.shop, cls.model):
            s.shutdown()

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="patchwork_or_")
        self.bindir = tempfile.mkdtemp(prefix="patchwork_or_bin_")
        self.old_env = dict(os.environ)
        self.old_path = os.environ.get("PATH", "")
        os.environ["PATCHWORK_DATA"] = self.tmp
        for k in ("PATCHWORK_OPENROUTER_GATEWAY", "PATCHWORK_FIRECRAWL_GATEWAY",
                  "PATCHWORK_PUBLIC_BASE", "PATCHWORK_MODEL"):
            os.environ.pop(k, None)
        os.environ["PATH"] = self.old_path
        self.calls.clear()

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.old_env)
        os.environ["PATH"] = self.old_path
        shutil.rmtree(self.tmp, ignore_errors=True)
        shutil.rmtree(self.bindir, ignore_errors=True)

    # ---------------------------------------------------------------- gateway

    def test_gateway_from_env_and_model_name(self):
        os.environ["PATCHWORK_OPENROUTER_GATEWAY"] = self.gw + "/"
        self.assertEqual(agent.openrouter_gateway(), self.gw)
        self.assertEqual(agent.model_name(), "deepseek/deepseek-chat")
        os.environ["PATCHWORK_MODEL"] = "deepseek/deepseek-v4-flash"
        self.assertEqual(agent.model_name(), "deepseek/deepseek-v4-flash")

    def test_gateway_from_sprite_env_and_cached(self):
        fake_sprite_env(self.bindir, self.gw)
        os.environ["PATH"] = self.bindir + ":" + self.old_path
        self.assertEqual(agent.openrouter_gateway(), self.gw)
        cache = os.path.join(self.tmp, "connectors.json")
        with open(cache) as f:
            doc = json.load(f)
        self.assertEqual(doc["openrouter"]["gateway_base_url"], self.gw)
        # firecrawl was not there; discovery now answers none
        self.assertEqual(agent.firecrawl_gateway(), "")

    def test_connector_cache_keeps_both(self):
        agent._cache_connector("firecrawl", "http://gw/f", "connected")
        agent._cache_connector("openrouter", "http://gw/o", "connected")
        with open(os.path.join(self.tmp, "connectors.json")) as f:
            doc = json.load(f)
        self.assertEqual(doc["firecrawl"]["gateway_base_url"], "http://gw/f")
        self.assertEqual(doc["openrouter"]["gateway_base_url"], "http://gw/o")

    # ---------------------------------------------------------------- lesson line

    def test_phrase_lesson_uses_model_and_sends_no_auth(self):
        os.environ["PATCHWORK_OPENROUTER_GATEWAY"] = self.gw
        os.environ["PATCHWORK_MODEL"] = "test/model-1"
        line, via = agent._phrase_lesson("facts here", "heuristic line")
        self.assertEqual(line, "ok")
        self.assertEqual(via, "openrouter:test/model-1")
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.calls[0]["path"], "/chat/completions")
        self.assertIsNone(self.calls[0]["auth"])  # gateway attaches the key
        self.assertEqual(self.calls[0]["model"], "test/model-1")

    def test_phrase_lesson_junk_or_down_falls_back(self):
        os.environ["PATCHWORK_OPENROUTER_GATEWAY"] = self.gw
        line, via = agent._phrase_lesson("facts", "heuristic line")
        self.assertEqual(line, "ok")
        # 500 -> heuristic
        bad_port = free_port()
        bad = make_model_gateway(bad_port, self.calls, status=500)
        try:
            os.environ["PATCHWORK_OPENROUTER_GATEWAY"] = f"http://127.0.0.1:{bad_port}"
            line, via = agent._phrase_lesson("facts", "heuristic line")
            self.assertEqual((line, via), ("heuristic line", ""))
        finally:
            bad.shutdown()

    # ---------------------------------------------------------------- selector

    def test_think_selector_none_or_missing_falls_back(self):
        # no connector at all
        self.assertEqual(agent._think_selector(SHOP_C, "shop.c"), ("", ""))
        # reply "none"
        port = free_port()
        srv = make_model_gateway(port, self.calls, reply="none")
        try:
            os.environ["PATCHWORK_OPENROUTER_GATEWAY"] = f"http://127.0.0.1:{port}"
            self.assertEqual(agent._think_selector(SHOP_C, "shop.c"), ("", ""))
        finally:
            srv.shutdown()
        # reply names a selector that is not in the page
        port2 = free_port()
        srv2 = make_model_gateway(port2, self.calls, reply=".nope-missing")
        try:
            os.environ["PATCHWORK_OPENROUTER_GATEWAY"] = f"http://127.0.0.1:{port2}"
            self.assertEqual(agent._think_selector(SHOP_C, "shop.c"), ("", ""))
        finally:
            srv2.shutdown()

    def test_think_selector_parses_chatty_reply(self):
        port = free_port()
        srv = make_model_gateway(port, self.calls, reply="The price lives in `.price-tag`, use that.")
        try:
            os.environ["PATCHWORK_OPENROUTER_GATEWAY"] = f"http://127.0.0.1:{port}"
            sel, via = agent._think_selector(SHOP_C, "shop.c")
            self.assertEqual(sel, ".price-tag")
            self.assertEqual(via, "openrouter:deepseek/deepseek-chat")
        finally:
            srv.shutdown()

    # ---------------------------------------------------------------- end to end

    def _job(self):
        return {"id": "shop-c", "url": f"http://127.0.0.1:{self.shop_port}/shop.html",
                "condition": {"type": "price_below", "value": 25}}

    def test_without_connector_old_five_steps_no_network(self):
        out = agent.run_watch(self._job(), base=f"http://127.0.0.1:{self.shop_port}")
        run, lesson = out["run"], out["lesson"]
        self.assertEqual((run["mode"], run["steps"], lesson["selector"]), ("explore", 5, ""))
        self.assertFalse(run["reported"])
        self.assertEqual(run["think"], "")
        self.assertEqual(lesson["think"], "")
        self.assertEqual(len(self.calls), 0)

    def test_with_model_selector_found_in_six_and_lesson_phrased(self):
        def reply(body):
            prompt = body["messages"][0]["content"]
            if "Which selector" in prompt:
                return ".price-tag"
            return "Prices on shop.c hide in .price-tag; read it first next time."

        port = free_port()
        srv = make_model_gateway(port, self.calls, reply=reply)
        try:
            os.environ["PATCHWORK_OPENROUTER_GATEWAY"] = f"http://127.0.0.1:{port}"
            out = agent.run_watch(self._job(), base=f"http://127.0.0.1:{self.shop_port}")
            run, lesson = out["run"], out["lesson"]
            self.assertEqual(run["mode"], "explore")
            self.assertEqual(lesson["selector"], ".price-tag")
            self.assertEqual(run["steps"], 6)  # fetch + 4 list tries + 1 model pick
            self.assertAlmostEqual(run["price"], 19.5)
            self.assertTrue(run["reported"])
            self.assertEqual(run["think"], "openrouter:deepseek/deepseek-chat")
            self.assertEqual(lesson["learned"],
                             "Prices on shop.c hide in .price-tag; read it first next time.")
            # second watch on the same site: recall in 2 steps, no selector guessing
            out2 = agent.run_watch(self._job(), base=f"http://127.0.0.1:{self.shop_port}")
            self.assertEqual((out2["run"]["mode"], out2["run"]["steps"]), ("recall", 2))
            self.assertEqual(out2["lesson"]["selector"], ".price-tag")
        finally:
            srv.shutdown()


if __name__ == "__main__":
    unittest.main(verbosity=2)
