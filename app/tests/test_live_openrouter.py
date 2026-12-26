#!/usr/bin/env python3
"""Optional live check against the real OpenRouter API.

Skipped unless OPENROUTER_API_KEY is set. Runs the app's own model path
(_think_selector, _phrase_lesson) through a local gateway shim that adds
the Authorization header, the way the Sprite connector gateway does in
production. Guards against a model that burns max_tokens on reasoning and
returns empty content (which would silently fall back to the heuristics).
"""
import http.server
import os
import sys
import threading
import unittest
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import agent  # noqa: E402

KEY = os.environ.get("OPENROUTER_API_KEY", "").strip()
PAGE = """<html><body>
<h1>Xenon Desk Lamp</h1>
<div class="pricebox"><span class="amount-now">$42.00</span></div>
<button>Add to cart</button>
</body></html>"""


@unittest.skipUnless(KEY, "OPENROUTER_API_KEY not set")
class LiveOpenRouter(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        class Shim(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                n = int(self.headers.get("Content-Length", 0))
                req = urllib.request.Request(
                    "https://openrouter.ai/api/v1" + self.path.replace("/v1", ""),
                    data=self.rfile.read(n), method="POST",
                    headers={"Content-Type": "application/json",
                             "Authorization": "Bearer " + KEY})
                try:
                    with urllib.request.urlopen(req, timeout=120) as r:
                        out = r.read()
                    self.send_response(200)
                except Exception as e:  # noqa: BLE001
                    out = ('{"error": "%s"}' % str(e).replace('"', "'")).encode()
                    self.send_response(500)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)

            def log_message(self, *a):
                pass

        cls.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Shim)
        cls.old = os.environ.get("PATCHWORK_OPENROUTER_GATEWAY")
        os.environ["PATCHWORK_OPENROUTER_GATEWAY"] = (
            "http://127.0.0.1:%d" % cls.srv.server_address[1])
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        if cls.old is None:
            os.environ.pop("PATCHWORK_OPENROUTER_GATEWAY", None)
        else:
            os.environ["PATCHWORK_OPENROUTER_GATEWAY"] = cls.old

    def test_selector_reply_is_usable(self):
        sel, via = agent._think_selector(PAGE, "lamp.example")
        self.assertEqual(sel, ".amount-now")
        self.assertEqual(via, "openrouter:" + agent.model_name())
        self.assertEqual(len(agent._elements(PAGE, sel)), 1)

    def test_lesson_reply_is_model_written(self):
        facts = ("site=lamp.example selector=.price-now steps=5 price=$42.00 "
                 "condition=price_below 60 matched=true audit=none")
        line, via = agent._phrase_lesson(facts, "fallback line")
        self.assertEqual(via, "openrouter:" + agent.model_name())
        self.assertTrue(line and line != "fallback line")
        self.assertTrue(line.isascii())


if __name__ == "__main__":
    unittest.main()
