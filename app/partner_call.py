#!/usr/bin/env python3
"""Real call into one Sprites connector gateway (stdlib only).

Hack-mas requires the project to use at least one connector. The gateway
identifies the Sprite, so requests go out with **no Authorization header**.
Everything here runs inside the Sprite; `/api/connector-find` and
`/api/connector-call` on the app server expose it for evidence capture.

Paths are taken from `connector.usage_snippet` (what `sprite-env connectors
find <name>` returns) first; a per-provider read-only default is only a
fallback when the snippet carries no usable path.
"""
import json
import os
import re
import urllib.error
import urllib.request

import agent

DEFAULT_PATHS = {
    "box": "/2.0/folders/0/items",
    "pinecone": "/indexes",
    "deepgram": "/v1/projects",
    "workos": "/organizations",
}

_PATH_RE = re.compile(r"(?:(https?://[^\s\"'`]+)|(/[A-Za-z0-9_.~\-]+(?:/[A-Za-z0-9_.~\-]+)*))")


def _mask(url: str) -> str:
    """Hide the connection id in a gateway URL (evidence stays shareable)."""
    return re.sub(r"(/gateway/[^/]+/)[^/?#]+", r"\1<id>", url)


def _snippet_from_text(raw: str) -> str:
    t = (raw or "").strip()
    try:
        doc = json.loads(t)
    except ValueError:
        return ""
    found = []

    def walk(x):
        if isinstance(x, dict):
            for k, v in x.items():
                if k == "usage_snippet" and isinstance(v, str) and v.strip():
                    found.append(v.strip())
                else:
                    walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)

    walk(doc)
    return found[0] if found else ""


def find(name: str) -> dict:
    """Resolve one connector: gateway base URL, match state, usage snippet."""
    gw = agent._gateway_env(name) or str(
        (agent._cached_connector(name) or {}).get("gateway_base_url") or "").rstrip("/")
    raw = agent._ask_sprite_env(name)
    if raw.strip():
        if not gw:
            gw, _ = agent._explain_gateway(raw)
        if gw:
            _, match = agent._explain_gateway(raw)
            agent._cache_connector(name, gw, match)
    match = str((agent._cached_connector(name) or {}).get("match") or "")
    return {
        "name": name,
        "match": match or "none",
        "gateway_base_url": _mask(gw) if gw else "",
        "usage_snippet": _snippet_from_text(raw),
    }


def paths_from_snippet(snippet: str) -> list:
    """Pull request paths out of a usage snippet (curl examples etc.)."""
    out = []
    for line in (snippet or "").splitlines():
        for full, rel in _PATH_RE.findall(line):
            cand = full or rel
            if "/gateway/" in cand or cand in ("/", "//"):
                continue
            if not cand.startswith("/") and "://" in cand:
                cand = "/" + cand.split("://", 1)[1].split("/", 1)[-1] if "/" in cand.split("://", 1)[1] else ""
            if not cand or cand in out:
                continue
            if re.search(r"[A-Za-z0-9]", cand):
                out.append(cand)
    return out


def call(name: str, path: str = "", method: str = "GET", body: str = "",
         timeout: int = 45) -> dict:
    """One real request through the connector gateway, from inside the Sprite."""
    info = find(name)
    gw = agent._gateway_env(name) or ""
    if not gw:
        raw_gw = str((agent._cached_connector(name) or {}).get("gateway_base_url") or "")
        gw = raw_gw.rstrip("/")
    if not gw:
        return {"connector": name, "ok": False, "status": 0, "path": path,
                "error": "connector not attached (no gateway_base_url)"}
    if not path:
        froms = paths_from_snippet(info.get("usage_snippet", ""))
        froms = [p for p in froms if p.lower() not in ("/v1/gateway", "/api")]
        path = froms[0] if froms else DEFAULT_PATHS.get(name.lower(), "/")
    if not path.startswith("/"):
        path = "/" + path
    url = gw + path
    data = body.encode("utf-8") if body else None
    req = urllib.request.Request(url, data=data, method=method.upper())
    if data is not None:
        req.add_header("Content-Type", "application/json")
    status, raw_body, err = 0, "", ""
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            status = r.status
            raw_body = r.read(20000).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        status = e.code
        try:
            raw_body = e.read(4000).decode("utf-8", "replace")
        except Exception:
            raw_body = ""
    except Exception as e:  # URLError, timeout, DNS: report, never raise
        err = "%s: %s" % (type(e).__name__, e)
    ok = 200 <= status < 300
    out = {
        "connector": name,
        "method": method.upper(),
        "path": path,
        "url": _mask(url),
        "status": status,
        "ok": ok,
        "bytes": len(raw_body),
        "head": raw_body[:600],
    }
    if err:
        out["error"] = err
    return out


if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print("usage: partner_call.py <connector> [path]")
        raise SystemExit(2)
    if sys.argv[1] == "--find-all":
        print(json.dumps([find(n) for n in agent.PARTNER_CONNECTORS], indent=2))
    else:
        p = sys.argv[2] if len(sys.argv) > 2 else ""
        print(json.dumps(call(sys.argv[1], p), indent=2))
