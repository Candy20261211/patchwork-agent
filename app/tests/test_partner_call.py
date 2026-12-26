#!/usr/bin/env python3
"""Real connector call (partner_call.py + /api/connector-find|call routes).

Pins the 16:05 step: the gateway URL comes from `sprite-env connectors find`,
the request path comes from `usage_snippet` first, the call goes out with no
Authorization header, and one real 200 lands as evidence — while a 401 or an
unattached connector reports ok=False instead of pretending success.
"""
import json
import os
import shutil
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)
sys.path.insert(0, APP)

import agent  # noqa: E402
import partner_call  # noqa: E402

SNIPPET = ("# Box\n"
           "curl \"$GATEWAY/2.0/folders/0/items\" \\\n"
           "  -H 'Content-Type: application/json'\n")


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def fake_sprite_env(dirpath: str) -> None:
    doc = {"match": "connected", "connector": {
        "gateway_base_url": "http://sprite.internal/v1/gateway/box/conn-1",
        "usage_snippet": SNIPPET}}
    body = json.dumps(doc).replace("'", "'\"'\"'")
    p = os.path.join(dirpath, "sprite-env")
    with open(p, "w", encoding="utf-8") as f:
        f.write("#!/bin/sh\n")
        f.write("printf '%s\\n' '" + body + "'\n")
    os.chmod(p, os.stat(p).st_mode | stat.S_IXUSR)


class MockGateway(BaseHTTPRequestHandler):
    seen_auth = []
    seen_paths = []

    def log_message(self, *a):  # stay quiet
        pass

    def do_GET(self):  # noqa: N802
        MockGateway.seen_auth.append(self.headers.get("Authorization"))
        MockGateway.seen_paths.append(self.path)
        if self.path == "/2.0/folders/0/items":
            body = json.dumps({"total_count": 1, "entries": [
                {"type": "folder", "name": "Patchwork Sweater Archive"}]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/indexes":
            body = json.dumps({"indexes": []}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            body = json.dumps({"error": "unauthorized"}).encode()
            self.send_response(401)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)


class PartnerCallTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="patchwork_pcall_")
        self.bindir = tempfile.mkdtemp(prefix="patchwork_pcbin_")
        self.old_env = dict(os.environ)
        os.environ["PATCHWORK_DATA"] = self.tmp
        for k in list(os.environ):
            if k.startswith("PATCHWORK_") and k.endswith("_GATEWAY"):
                os.environ.pop(k, None)
        os.environ["PATH"] = self.bindir + ":" + os.environ.get("PATH", "")
        fake_sprite_env(self.bindir)
        MockGateway.seen_auth = []
        MockGateway.seen_paths = []
        self.mock = ThreadingHTTPServer(("127.0.0.1", 0), MockGateway)
        self.mock_port = self.mock.server_address[1]
        self.t = threading.Thread(target=self.mock.serve_forever, daemon=True)
        self.t.start()

    def tearDown(self):
        self.mock.shutdown()
        self.mock.server_close()
        os.environ.clear()
        os.environ.update(self.old_env)
        shutil.rmtree(self.tmp, ignore_errors=True)
        shutil.rmtree(self.bindir, ignore_errors=True)

    def test_snippet_paths_parsed(self):
        paths = partner_call.paths_from_snippet(SNIPPET)
        self.assertIn("/2.0/folders/0/items", paths)
        self.assertFalse(any("/gateway/" in p for p in paths))

    def test_find_reads_snippet_and_masks_id(self):
        info = partner_call.find("box")
        self.assertEqual(info["match"], "connected")
        self.assertIn("/gateway/box/<id>", info["gateway_base_url"])
        self.assertNotIn("conn-1", info["gateway_base_url"])
        self.assertIn("/2.0/folders/0/items", info["usage_snippet"])

    def test_real_call_uses_snippet_path_and_no_auth(self):
        os.environ["PATCHWORK_BOX_GATEWAY"] = f"http://127.0.0.1:{self.mock_port}"
        res = partner_call.call("box")
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["status"], 200)
        self.assertEqual(MockGateway.seen_paths[-1], "/2.0/folders/0/items")
        self.assertEqual(MockGateway.seen_auth[-1], None, "no Authorization header allowed")
        self.assertIn("Patchwork Sweater Archive", res["head"])
        self.assertEqual(res["bytes"], len(json.dumps({"total_count": 1, "entries": [
            {"type": "folder", "name": "Patchwork Sweater Archive"}]}).encode()))

    def test_pinecone_default_path_is_indexes(self):
        empty_bin = tempfile.mkdtemp(prefix="patchwork_pcempty_")
        try:
            os.environ["PATH"] = empty_bin + ":" + self.old_env.get("PATH", "")
            os.environ["PATCHWORK_PINECONE_GATEWAY"] = f"http://127.0.0.1:{self.mock_port}"
            res = partner_call.call("pinecone")
            self.assertTrue(res["ok"], res)
            self.assertEqual(res["status"], 200)
            self.assertEqual(MockGateway.seen_paths[-1], "/indexes")
            self.assertEqual(MockGateway.seen_auth[-1], None, "no Authorization header allowed")
            self.assertIn('"indexes"', res["head"])
        finally:
            shutil.rmtree(empty_bin, ignore_errors=True)

    def test_401_is_reported_not_hidden(self):
        os.environ["PATCHWORK_BOX_GATEWAY"] = f"http://127.0.0.1:{self.mock_port}"
        res = partner_call.call("box", "/nope")
        self.assertFalse(res["ok"])
        self.assertEqual(res["status"], 401)
        self.assertIn("unauthorized", res["head"])

    def test_unattached_connector(self):
        os.environ["PATH"] = self.old_env.get("PATH", "")
        res = partner_call.call("deepgram")
        self.assertFalse(res["ok"])
        self.assertIn("not attached", res["error"])

    def test_server_routes(self):
        port = free_port()
        env = dict(os.environ)
        env["PORT"] = str(port)
        env["PATCHWORK_BOX_GATEWAY"] = f"http://127.0.0.1:{self.mock_port}"
        env["PYTHONPATH"] = APP + os.pathsep + env.get("PYTHONPATH", "")
        proc = subprocess.Popen([sys.executable, os.path.join(APP, "server.py")],
                                env=env, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL)
        try:
            base = f"http://127.0.0.1:{port}"
            body = None
            for _ in range(60):
                try:
                    with urllib.request.urlopen(base + "/api/connector-call?name=box",
                                                timeout=10) as r:
                        body = json.loads(r.read().decode())
                    break
                except Exception:  # noqa: BLE001
                    time.sleep(0.2)
            self.assertIsNotNone(body, "server did not answer /api/connector-call")
            self.assertTrue(body["ok"], body)
            self.assertEqual(body["status"], 200)
            with urllib.request.urlopen(base + "/api/connector-find?name=box", timeout=10) as r:
                info = json.loads(r.read().decode())
            self.assertEqual(info["name"], "box")
            self.assertIn("usage_snippet", info)
        finally:
            proc.terminate()


if __name__ == "__main__":
    unittest.main()
