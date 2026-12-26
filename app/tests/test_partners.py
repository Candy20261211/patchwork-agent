#!/usr/bin/env python3
"""Day-partner connectors (Box, Pinecone, WorkOS, Deepgram) discovery.

The 12-26 Hack-mas page lists those four partners; `sprite-env connectors
find <name>` tells us which one is actually usable. These tests pin the
shapes: connected (gateway), restricted (manage_url), available (setup_url),
none — and make sure no credential ever ends up in the JSON.
"""
import json
import os
import shutil
import socket
import stat
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)
sys.path.insert(0, APP)

import agent  # noqa: E402


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


ANSWERS = {
    "box": {"match": "connected", "connector": {
        "gateway_base_url": "http://sprite.internal/v1/gateway/box/conn-1"}},
    "pinecone": {"match": "restricted",
                 "manage_url": "https://sprites.dev/org/connectors/pc?manage=1"},
    "workos": {"match": "available",
               "setup_url": "https://sprites.dev/org/connectors/workos/setup"},
    "deepgram": {"match": "none"},
}


def fake_sprite_env(dirpath: str, answers: dict) -> None:
    p = os.path.join(dirpath, "sprite-env")
    with open(p, "w", encoding="utf-8") as f:
        f.write("#!/bin/sh\n")
        f.write('case "$3" in\n')
        for name, doc in answers.items():
            body = json.dumps(doc).replace("'", "'\"'\"'")
            f.write(f"  {name}) printf '%s\\n' '{body}' ;;\n")
        f.write("  *) printf '%s\\n' '{\"match\":\"none\"}' ;;\n")
        f.write("esac\n")
    os.chmod(p, os.stat(p).st_mode | stat.S_IXUSR)


class PartnerConnectorTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="patchwork_partners_")
        self.bindir = tempfile.mkdtemp(prefix="patchwork_pbin_")
        self.old_env = dict(os.environ)
        self.old_path = os.environ.get("PATH", "")
        os.environ["PATCHWORK_DATA"] = self.tmp
        for k in list(os.environ):
            if k.startswith("PATCHWORK_") and k.endswith("_GATEWAY"):
                os.environ.pop(k, None)
        os.environ.pop("PATCHWORK_CONNECTORS", None)
        fake_sprite_env(self.bindir, ANSWERS)
        os.environ["PATH"] = self.bindir + ":" + self.old_path

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.old_env)
        os.environ["PATH"] = self.old_path
        shutil.rmtree(self.tmp, ignore_errors=True)
        shutil.rmtree(self.bindir, ignore_errors=True)

    def test_gateway_env_override(self):
        os.environ["PATCHWORK_BOX_GATEWAY"] = "http://env/gw/"
        self.assertEqual(agent.connector_gateway("box"), "http://env/gw")

    def test_connected_is_cached(self):
        gw = agent.connector_gateway("box")
        self.assertEqual(gw, "http://sprite.internal/v1/gateway/box/conn-1")
        with open(os.path.join(self.tmp, "connectors.json"), encoding="utf-8") as f:
            cache = json.load(f)
        self.assertEqual(cache["box"]["gateway_base_url"], gw)
        self.assertEqual(cache["box"]["match"], "connected")

    def test_restricted_has_no_gateway(self):
        self.assertEqual(agent.connector_gateway("pinecone"), "")

    def test_status_all_four_shapes(self):
        rows = agent.connector_status()
        self.assertEqual([r["name"] for r in rows], list(agent.PARTNER_CONNECTORS))
        by = {r["name"]: r for r in rows}
        self.assertEqual(by["box"]["match"], "connected")
        self.assertTrue(by["box"]["gateway_base_url"].endswith("/box/conn-1"))
        self.assertEqual(by["pinecone"]["match"], "restricted")
        self.assertEqual(by["pinecone"]["gateway_base_url"], "")
        self.assertIn("manage", by["pinecone"]["manage_url"])
        self.assertEqual(by["workos"]["match"], "available")
        self.assertIn("setup", by["workos"]["setup_url"])
        self.assertEqual(by["deepgram"]["match"], "none")
        blob = json.dumps(rows).lower()
        for bad in ("api_key", "apikey", "token", "secret", "password"):
            self.assertNotIn(bad, blob)

    def test_status_probe_false_reads_cache(self):
        agent.connector_status()  # fills cache
        os.environ["PATH"] = self.old_path  # sprite-env gone → cache only
        rows = agent.connector_status(probe=False)
        by = {r["name"]: r for r in rows}
        self.assertEqual(by["box"]["match"], "connected")
        self.assertEqual(agent.connector_status(probe=False)[0]["name"], "box")

    def test_connector_list_override(self):
        os.environ["PATCHWORK_CONNECTORS"] = "box, deepgram"
        rows = agent.connector_status()
        self.assertEqual([r["name"] for r in rows], ["box", "deepgram"])

    def test_api_connectors_route(self):
        port = free_port()
        os.environ["PORT"] = str(port)
        env = dict(os.environ)
        env["PYTHONPATH"] = APP + os.pathsep + env.get("PYTHONPATH", "")
        proc = subprocess.Popen([sys.executable, os.path.join(APP, "server.py")],
                                env=env, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL)
        try:
            base = f"http://127.0.0.1:{port}"
            body = None
            for _ in range(50):
                try:
                    with urllib.request.urlopen(base + "/api/connectors", timeout=5) as r:
                        body = json.loads(r.read().decode())
                    break
                except Exception:  # noqa: BLE001
                    time.sleep(0.1)
            self.assertIsNotNone(body, "server did not answer /api/connectors")
            self.assertEqual(len(body["connectors"]), 4)
            with urllib.request.urlopen(base + "/api/state", timeout=10) as r:
                st = json.loads(r.read().decode())
            self.assertEqual(len(st["connectors"]), 4)
            self.assertEqual(st["connectors"][0]["name"], "box")
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()


if __name__ == "__main__":
    unittest.main(verbosity=2)
