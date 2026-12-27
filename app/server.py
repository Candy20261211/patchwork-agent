#!/usr/bin/env python3
"""Patchwork HTTP server (stdlib only).

Pages
  /            the sweater wall (one patch per lesson, colored by site)
  /lessons     every lesson on disk, raw JSON line included
  /runs        the runs table — watch the step count drop
  /demo/*      fixture shop pages used by the demo watches
API
  GET  /api/state            counts + last runs + cached connectors
  GET  /api/connectors       live probe of the day-partner connectors
  POST /api/watch            {"id": "demo-a"} or {"url": "...", "condition": {...}}
  POST /api/lesson/delete    {"id": "<lesson id>"}  -> a patch drops off the sweater
  POST /api/reset            wipe lessons/runs/snapshots
"""
from __future__ import annotations

import hashlib
import html as _html
import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlparse

import agent
import partner_call
from knit import knit as K

HERE = os.path.dirname(os.path.abspath(__file__))
DEMO_DIR = os.path.join(HERE, "demo")

YARN = ["#ff2e63", "#08d9d6", "#ffde22", "#7cff4f", "#b967ff", "#ff7b00",
        "#00e5ff", "#ff00a8", "#c6ff00", "#00ff9d", "#ff3b3b", "#2b6cff"]

CSS = """
* { box-sizing: border-box; }
html { -webkit-text-size-adjust: 100%; }
body { margin: 0; font-family: ui-monospace, Menlo, Consolas, monospace;
       background-color: #10221a; color: #f4ecd8;
       background-image: repeating-linear-gradient(45deg, rgba(255,255,255,.035) 0 6px, transparent 6px 12px),
                         repeating-linear-gradient(-45deg, rgba(0,0,0,.14) 0 6px, transparent 6px 12px); }
nav { display: flex; flex-wrap: wrap; gap: 6px 20px; padding: 14px 22px; background: #7a1414;
      border-bottom: 6px double #f2c14e; align-items: baseline; box-shadow: 0 4px 0 #3d0a0a; }
nav a { color: #f4ecd8; text-decoration: none; padding: 2px 0; font-size: 14px;
        border-bottom: 2px dashed transparent; }
nav a:hover { border-bottom-color: #f2c14e; }
nav .brand { font-family: Georgia, 'Times New Roman', serif; font-weight: 900; font-size: 21px;
             letter-spacing: 3px; color: #f2c14e; text-shadow: 2px 2px 0 #3d0a0a; }
main { padding: 8px 22px 60px; max-width: 1000px; margin: 0 auto; }
h1 { font-family: Georgia, 'Times New Roman', serif; font-weight: 900; font-size: 32px;
     text-transform: uppercase; letter-spacing: 1px; color: #f2c14e;
     text-shadow: 3px 3px 0 #7a1414; margin: 22px 0 4px; }
h2 { font-family: Georgia, 'Times New Roman', serif; font-size: 16px; text-transform: uppercase;
     letter-spacing: 1px; color: #f2c14e; margin: 26px 0 8px; }
.sub { color: #d8cbaa; font-size: 14px; margin-bottom: 12px; line-height: 1.5; }
.sub .count { background: #f2c14e; color: #3d0a0a; padding: 1px 7px; border-radius: 2px;
              font-weight: bold; }
.meter { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; margin: 4px 0 16px;
         font-size: 12px; letter-spacing: 1px; text-transform: uppercase; color: #f2c14e; }
.meter .blocks { display: flex; gap: 3px; }
.u { width: 16px; height: 14px; background: #23382b; border: 2px solid #07120c; }
.u.on { background: #ff2e63; }
.u.on:nth-child(even) { background: #ffde22; }
.u.on:nth-child(3n) { background: #08d9d6; }
.how { display: flex; flex-wrap: wrap; gap: 12px; list-style: none; padding: 0; margin: 0 0 16px; }
.how li { flex: 1 1 200px; background: #16261d; border-left: 5px solid #ff2e63;
          padding: 8px 12px; font-size: 12.5px; color: #d8cbaa; line-height: 1.45; }
.how b { color: #f2c14e; text-transform: uppercase; letter-spacing: 1px; margin-right: 6px; }
.wall { background: #16261d; border: 6px double #f2c14e; border-radius: 4px; padding: 12px;
        box-shadow: inset 0 0 0 3px #7a1414; }
.wall svg { display: block; width: 100%; height: auto; max-width: 720px; margin: 0 auto; }
.scroll { overflow-x: auto; -webkit-overflow-scrolling: touch; border: 2px solid #2b4436;
          background: #12211a; }
table { border-collapse: collapse; width: 100%; min-width: 640px; font-size: 13px; }
th, td { text-align: left; padding: 7px 10px; border-bottom: 1px solid #2b4436;
         vertical-align: top; }
th { color: #f2c14e; font-weight: normal; text-transform: uppercase; letter-spacing: 1px;
     font-size: 11px; }
tr:last-child td { border-bottom: none; }
button { font-family: Georgia, 'Times New Roman', serif; font-weight: bold; font-size: 13px;
         text-transform: uppercase; letter-spacing: 1px; background: #1c4a2e; color: #f4ecd8;
         border: 3px solid #f2c14e; padding: 8px 14px; cursor: pointer;
         box-shadow: 4px 4px 0 #06100b; }
button:hover { transform: translate(-2px, -2px); box-shadow: 6px 6px 0 #06100b; }
button:active { transform: translate(2px, 2px); box-shadow: 1px 1px 0 #06100b; }
form button { background: #7a1414; border-color: #ffb3b3; font-size: 11px; padding: 5px 10px; }
.audit { color: #ff7b7b; }
.ok { color: #7cff4f; }
.muted { color: #a89c86; }
pre { white-space: pre-wrap; word-break: break-word; background: #0c1812;
      padding: 8px; border-left: 3px solid #7a1414; font-size: 12px; margin: 6px 0 0;
      max-width: 100%; overflow-x: auto; }
details { margin: 8px 0; background: #16261d; border: 2px solid #2b4436; padding: 8px 12px; }
summary { cursor: pointer; }
.row { display: flex; gap: 12px; flex-wrap: wrap; margin: 14px 0 18px; }
.foot { color: #a89c86; font-size: 12px; margin-top: 14px; }
@media (max-width: 600px) {
  main { padding: 4px 12px 40px; }
  h1 { font-size: 24px; }
  nav { padding: 12px 14px; }
  .wall { padding: 6px; border-width: 4px; }
}
"""

NAV = """<nav><span class="brand">PATCHWORK</span>
<a href="/sweater">sweater</a><a href="/lessons">lessons</a><a href="/runs">runs</a>
<a href="/demo/shop-a.html">demo shop</a></nav>"""

FAVICON = ("<link rel=\"icon\" type=\"image/svg+xml\" href=\"data:image/svg+xml,"
           "%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 16 16'%3E"
           "%3Crect width='16' height='16' rx='2' fill='%23ff2e63'/%3E"
           "%3Crect x='3' y='3' width='10' height='10' rx='1' fill='none' "
           "stroke='%2312100e' stroke-width='1.5' stroke-dasharray='2 2'/%3E"
           "%3C/svg%3E\">")


def _esc(s) -> str:
    return _html.escape(str(s), quote=True)


def _color(site: str, idx: int) -> str:
    h = int(hashlib.sha1(f"{site}:{idx}".encode()).hexdigest()[:8], 16)
    return YARN[h % len(YARN)]


def sweater_svg(items: list[dict]) -> str:
    """Sweater silhouette; patches derived 1:1 from lessons (no stored count)."""
    w, h = 640, 520
    body = ("M195 95 L95 165 L72 318 L132 340 L168 225 L168 470 L472 470 "
            "L472 225 L508 340 L568 318 L545 165 L445 95 L370 95 "
            "Q320 138 270 95 Z")
    out = [f'<svg viewBox="0 0 {w} {h}" width="100%" role="img" '
           'aria-label="a knitted holiday sweater, one patch per lesson">']
    flake = ('<g id="flake" stroke="#f4ecd8" stroke-width="2.5" stroke-linecap="round">'
             '<line x1="0" y1="-12" x2="0" y2="12"/>'
             '<line x1="-10.4" y1="-6" x2="10.4" y2="6"/>'
             '<line x1="-10.4" y1="6" x2="10.4" y2="-6"/>'
             '<circle r="2.6" fill="#f2c14e" stroke="none"/></g>')
    out.append(
        '<defs>'
        f'<clipPath id="bodyclip"><path d="{body}"/></clipPath>'
        '<pattern id="knit" width="16" height="12" patternUnits="userSpaceOnUse">'
        '<rect width="16" height="12" fill="#8f1d1d"/>'
        '<path d="M0 1 L8 9 L16 1" fill="none" stroke="#6e1212" stroke-width="2"/>'
        '<path d="M0 7 L8 15 L16 7" fill="none" stroke="#a82a2a" stroke-width="2"/>'
        '</pattern>'
        '<linearGradient id="shade" x1="0" y1="0" x2="0" y2="1">'
        '<stop offset="0" stop-color="#000" stop-opacity="0"/>'
        '<stop offset="1" stop-color="#000" stop-opacity=".3"/></linearGradient>'
        f'{flake}'
        '</defs>'
    )
    out.append(f'<path d="{body}" fill="url(#knit)" stroke="#f4ecd8" stroke-width="6" '
               'stroke-linejoin="round"/>')
    out.append('<g clip-path="url(#bodyclip)">')
    # cream yoke band with a green zigzag and red stitch dashes
    out.append('<rect x="150" y="122" width="340" height="48" fill="#f4ecd8"/>')
    zig = "M150 148 " + " ".join("l14 -16 l14 16" for _ in range(12))
    out.append(f'<path d="{zig}" fill="none" stroke="#1c4a2e" stroke-width="6" '
               'stroke-linejoin="round"/>')
    out.append('<path d="M150 160 H490" stroke="#8f1d1d" stroke-width="3" '
               'stroke-dasharray="5 5"/>')
    # cream hem with ribbing
    out.append('<rect x="150" y="440" width="340" height="34" fill="#f4ecd8"/>')
    out.append('<path d="M150 440 H490" stroke="#1c4a2e" stroke-width="5"/>')
    out.append("".join(
        f'<line x1="{x}" y1="443" x2="{x}" y2="472" stroke="#c9b992" stroke-width="3"/>'
        for x in range(170, 476, 10)))
    # soft shading at the bottom
    out.append('<rect x="0" y="350" width="640" height="174" fill="url(#shade)"/>')
    out.append('</g>')
    # cuffs
    out.append('<line x1="72" y1="318" x2="132" y2="340" stroke="#f4ecd8" '
               'stroke-width="12" stroke-linecap="round"/>')
    out.append('<line x1="568" y1="318" x2="508" y2="340" stroke="#f4ecd8" '
               'stroke-width="12" stroke-linecap="round"/>')
    # collar
    out.append('<path d="M270 95 Q320 138 370 95" fill="none" stroke="#f4ecd8" '
               'stroke-width="13" stroke-linecap="round"/>')
    out.append('<path d="M276 99 Q320 131 364 99" fill="none" stroke="#c9b992" '
               'stroke-width="3"/>')
    # snowflakes on sleeves
    out.append('<use href="#flake" transform="translate(116 232) scale(1.1)"/>')
    out.append('<use href="#flake" transform="translate(524 232) scale(1.1)"/>')

    cols, pw, ph, gx, gy = 4, 58, 32, 6, 6
    x0, y0 = 195, 196
    if not items:
        out.append('<text x="320" y="318" fill="#f4ecd8" font-size="16" '
                   'font-family="Georgia, serif" text-anchor="middle">'
                   'clean - no patches yet</text>')
    hidden = 0
    for i, les in enumerate(items):
        r, c = divmod(i, cols)
        x = x0 + c * (pw + gx)
        y = y0 + r * (ph + gy)
        if y + ph > 432:
            hidden = len(items) - i
            break
        site = les.get("site", "?")
        fill = _color(site, i)
        rot = (int(hashlib.sha1(les.get("id", str(i)).encode()).hexdigest(), 16) % 9) - 4
        raw = les.get("selector") or "note"
        label = raw if len(raw) <= 10 else raw[:9] + "\u2026"
        tl = min(pw - 10, round(5.13 * len(label), 1))
        out.append(
            f'<g class="patch" transform="rotate({rot} {x + pw / 2} {y + ph / 2})">'
            f'<title>{_esc(les.get("learned") or les.get("job") or "lesson")}</title>'
            f'<rect x="{x}" y="{y}" width="{pw}" height="{ph}" rx="3" fill="{fill}" '
            f'stroke="#12100e" stroke-width="2.5"/>'
            f'<rect x="{x + 3}" y="{y + 3}" width="{pw - 6}" height="{ph - 6}" rx="1" '
            f'fill="none" stroke="#12100e" stroke-width="1" stroke-dasharray="3 3" '
            f'opacity=".6"/>'
            f'<text x="{x + pw / 2}" y="{y + ph - 11}" font-size="8.5" font-weight="bold" '
            f'font-family="ui-monospace, Menlo, monospace" fill="#12100e" '
            f'text-anchor="middle" textLength="{tl}" lengthAdjust="spacingAndGlyphs">'
            f'{_esc(label)}</text>'
            f'</g>'
        )
    if hidden:
        out.append(f'<text x="320" y="420" fill="#f4ecd8" font-size="11" '
                   f'font-family="ui-monospace, monospace" text-anchor="middle">'
                   f'+{hidden} more on the lessons page</text>')
    out.append(f'<text x="320" y="502" fill="#f4ecd8" font-size="14" '
               'font-family="Georgia, serif" text-anchor="middle">'
               f'{len(items)} patches = {len(items)} lessons on disk</text>')
    out.append("</svg>")
    return "".join(out)


def page_sweater() -> str:
    d = agent.data_dir()
    items = agent.lessons(d)
    rs = agent.runs(d)[-6:]
    n = len(items)
    filled = min(10, n)
    blocks = "".join(f'<span class="u{" on" if i < filled else ""}"></span>'
                     for i in range(10))
    labels = [(9, "a masterpiece of poor taste"), (7, "a conversation ender"),
              (5, "a hazard"), (3, "hard to look at"), (1, "a little loud"),
              (0, "still presentable")]
    lab = next(t for k, t in labels if n >= k)
    rows = ""
    for r in rs:
        mark = '<b class="ok">' if r.get("reported") else ""
        rows += (
            f"<tr><td>{_esc(r.get('job'))}</td><td>{_esc(r.get('mode'))}</td>"
            f"<td>{mark}{_esc(r.get('steps'))}</td>"
            f"<td>{mark}{_esc(r.get('reported'))}</td>"
            f"<td class='audit'>{_esc(r.get('audit') or '')}</td></tr>"
        )
    return f"""<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Patchwork - sweater</title>{FAVICON}<style>{CSS}</style></head><body>{NAV}
<main><h1>The sweater</h1>
<div class="sub">Every lesson is sewn on as one patch. The longer it works for you, the uglier it gets.
<span class="count">{n} lessons</span> on disk.</div>
<div class="meter"><span>Ugliness</span><span class="blocks">{blocks}</span>
<span>{n}/10 &mdash; {lab}</span></div>
<ol class="how">
<li><b>watch</b>a shop page</li>
<li><b>explore</b>it blind &mdash; 5 steps, one lesson to disk</li>
<li><b>again</b>2 steps &mdash; and one patch is sewn on</li>
</ol>
<div class="row">
<button onclick="run('demo-a')">run watch demo-a</button>
<button onclick="run('demo-b')">run watch demo-b</button>
<button onclick="reset()">reset</button>
</div>
<div class="wall">{sweater_svg(items)}</div>
<h2>last runs</h2>
<div class="scroll"><table><tr><th>job</th><th>mode</th><th>steps</th><th>reported</th><th>audit</th></tr>{rows}</table></div>
<p class="foot">Patches are derived from lessons.jsonl at request time. No count is stored:
delete a lesson and a patch drops off.</p>
</main><script>
async function run(id){{const r=await fetch('/api/watch',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify({{id}})}});console.log(await r.json());location.reload();}}
async function reset(){{await fetch('/api/reset',{{method:'POST'}});location.reload();}}
</script></body></html>"""


def page_lessons() -> str:
    d = agent.data_dir()
    items = agent.lessons(d)
    blocks = []
    for les in reversed(items):
        audit_cls = "audit" if les.get("audit") else ""
        blocks.append(
            f"<details><summary><b>{_esc(les.get('job'))}</b> &middot; {_esc(les.get('mode'))} &middot; "
            f"{_esc(les.get('steps'))} steps &middot; reported={_esc(les.get('reported'))} "
            f"<span class='{audit_cls}'>{_esc(les.get('audit') or '')}</span></summary>"
            f"<div class='muted'>{_esc(les.get('learned'))}</div>"
            f"<pre>{_esc(json.dumps(les, ensure_ascii=False, indent=1))}</pre>"
            f"<form method='post' action='/api/lesson/delete'>"
            f"<input type='hidden' name='id' value='{_esc(les.get('id'))}'>"
            f"<button type='submit'>delete this lesson (a patch drops off the sweater)</button></form>"
            f"</details>")
    body = "".join(blocks) or "<p class='muted'>lessons.jsonl is empty.</p>"
    return f"""<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Patchwork - lessons</title>{FAVICON}
<style>{CSS}</style></head><body>{NAV}<main><h1>lessons.jsonl</h1>
<div class="sub">One line per watch run, on the agent's own disk. This page is the file, rendered.</div>
{body}</main></body></html>"""


def page_runs() -> str:
    d = agent.data_dir()
    rs = list(enumerate(agent.runs(d), 1))
    rows = "".join(
        f"<tr><td>{i}</td><td>{_esc(r.get('ts'))}</td><td>{_esc(r.get('job'))}</td>"
        f"<td>{_esc(r.get('via') or '')}</td>"
        f"<td>{_esc(r.get('mode'))}</td><td><b>{_esc(r.get('steps'))}</b></td>"
        f"<td>{_esc(r.get('price'))}</td><td>{_esc(r.get('matched'))}</td>"
        f"<td>{_esc(r.get('reported'))}</td><td class='audit'>{_esc(r.get('audit') or '')}</td></tr>"
        for i, r in rs)
    return f"""<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Patchwork - runs</title>{FAVICON}
<style>{CSS}</style></head><body>{NAV}<main><h1>runs</h1>
<div class="sub">Same site, second watch: the step count drops. Offline numbers are from a Local test run, 2026-12-24, 127.0.0.1: 5 steps first visit, 2 steps second watch.</div>
<div class="scroll"><table><tr><th>#</th><th>when</th><th>job</th><th>fetched</th><th>mode</th><th>steps</th><th>price</th>
<th>matched</th><th>reported</th><th>audit</th></tr>{rows}</table></div></main></body></html>"""


def public_connectors(rows) -> list[dict]:
    """Public view of connector state: name + match only.

    The gateway URL embeds the connection id, so it stays inside the process.
    /api/connector-call still works: it resolves the real URL server-side.
    """
    return [{"name": str(r.get("name") or ""), "match": str(r.get("match") or "none")}
            for r in (rows or [])]


def public_connector_find(info: dict) -> dict:
    """Mask the connection id inside the usage snippet too: the snippet is
    copied verbatim from `sprite-env connectors find` and carries the raw
    gateway URL."""
    out = dict(info or {})
    if out.get("usage_snippet"):
        out["usage_snippet"] = partner_call._mask(out["usage_snippet"])
    return out


def state() -> dict:
    d = agent.data_dir()
    items = agent.lessons(d)
    rs = agent.runs(d)
    return {"lessons": len(items), "patches": len(items), "runs": len(rs),
            "last_runs": rs[-5:], "watches": agent.load_watches(),
            "connectors": public_connectors(agent.connector_status(probe=False))}


SRC_SKIP_DIRS = {"data", "__pycache__", ".venv", ".git", "node_modules"}

KNIT_W_MIN, KNIT_W_MAX = 8, 48


def _knit_int(qs, key, default):
    raw = qs.get(key, [None])[0]
    if raw is None or raw == "":
        return default, None
    try:
        v = int(raw)
    except ValueError:
        return None, "%s must be an integer" % key
    if v < KNIT_W_MIN or v > KNIT_W_MAX:
        return None, "%s out of range %d..%d" % (key, KNIT_W_MIN, KNIT_W_MAX)
    return v, None


def build_src_zip() -> bytes:
    """Zip the app source (this dir) in memory — no data/, no caches."""
    import io
    import zipfile
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for root, dirs, files in os.walk(HERE):
            dirs[:] = sorted(d for d in dirs if d not in SRC_SKIP_DIRS)
            for fn in sorted(files):
                if fn.endswith(".pyc"):
                    continue
                fp = os.path.join(root, fn)
                z.write(fp, os.path.relpath(fp, HERE))
    return buf.getvalue()


class Handler(BaseHTTPRequestHandler):
    server_version = "patchwork/1.0"

    def log_message(self, fmt, *args):  # quieter logs
        sys.stderr.write("%s %s\n" % (self.address_string(), fmt % args))

    def _send(self, code: int, body: str, ctype: str = "text/html; charset=utf-8") -> None:
        self._send_bytes(code, body.encode("utf-8"), ctype)

    def _send_bytes(self, code: int, raw: bytes, ctype: str, extra=None) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(raw)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if getattr(self, "_head_only", False):
            return
        self.wfile.write(raw)

    def do_HEAD(self):  # noqa: N802
        self._head_only = True
        try:
            self.do_GET()
        finally:
            self._head_only = False

    def _json(self, code: int, obj) -> None:
        self._send(code, json.dumps(obj, ensure_ascii=False), "application/json; charset=utf-8")

    def _body(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n).decode("utf-8", "replace") if n else ""
        if raw.startswith("{"):
            try:
                return json.loads(raw)
            except json.JSONDecodeError:
                return {}
        from urllib.parse import parse_qs
        return {k: v[0] for k, v in parse_qs(raw).items()}

    def do_GET(self):  # noqa: N802
        u = urlparse(self.path)
        p = u.path.rstrip("/") or "/"
        if p in ("/knit", "/knit.svg", "/knit.png", "/knit.json", "/knit/list"):
            return self._knit(u)
        if p in ("/", "/sweater"):
            return self._send(200, page_sweater())
        if p == "/lessons":
            return self._send(200, page_lessons())
        if p == "/runs":
            return self._send(200, page_runs())
        if p == "/api/state":
            return self._json(200, state())
        if p == "/api/connectors":
            return self._json(200, {"connectors": public_connectors(agent.connector_status())})
        if p == "/api/connector-find":
            qs = parse_qs(u.query)
            name = (qs.get("name") or ["pinecone"])[0]
            return self._json(200, public_connector_find(partner_call.find(name)))
        if p == "/api/connector-call":
            qs = parse_qs(u.query)
            name = (qs.get("name") or ["pinecone"])[0]
            path = (qs.get("path") or [""])[0]
            return self._json(200, partner_call.call(name, path))
        if p in ("/patchwork-src.zip", "/patchwork-src"):
            raw = build_src_zip()
            return self._send_bytes(200, raw, "application/zip",
                                    {"Content-Disposition": 'attachment; filename="patchwork-src.zip"'})
        if p == "/favicon.ico":
            self.send_response(204)
            self.end_headers()
            return
        if p.startswith("/demo/"):
            name = os.path.basename(p)
            fp = os.path.join(DEMO_DIR, name)
            if os.path.isfile(fp) and name.endswith(".html"):
                with open(fp, "r", encoding="utf-8") as f:
                    return self._send(200, f.read())
            return self._send(404, "not found")
        return self._send(404, "not found")

    def _knit(self, u):
        """Deterministic /knit* routes (contract: 15a-knit, Ellis)."""
        path = u.path.rstrip("/") or "/"
        qs = parse_qs(u.query, keep_blank_values=True)
        if path == "/knit/list":
            body = json.dumps({"patterns": K.PATTERNS,
                               "palettes": [x["id"] for x in K.PALETTES],
                               "w_range": [KNIT_W_MIN, KNIT_W_MAX]}, ensure_ascii=False)
            return self._send_bytes(200, body.encode("utf-8"),
                                    "application/json; charset=utf-8")
        seed = qs.get("seed", [""])[0]
        if seed == "":
            return self._json(400, {"error": "seed is required (any non-empty string)"})
        w, err_w = _knit_int(qs, "w", 24)
        h, err_h = _knit_int(qs, "h", 24)
        if err_w or err_h:
            return self._json(400, {"error": err_w or err_h})
        pat, pal, _params = K.plan(seed, w, h)
        etag = '"knit-%s"' % hashlib.sha256(("%s|%d|%d" % (seed, w, h)).encode("utf-8")).hexdigest()[:16]
        extra = {
            "Cache-Control": "public, max-age=31536000, immutable",
            "ETag": etag,
            "X-Knit-Pattern": pat,
            "X-Knit-Palette": pal["id"],
            "X-Knit-Wh": "%dx%d" % (w, h),
            "X-Knit-Seed-Ascii": quote(seed, safe=""),
        }
        inm = self.headers.get("If-None-Match")
        if inm and inm.strip() == etag:
            self.send_response(304)
            for k, v in extra.items():
                self.send_header(k, v)
            self.end_headers()
            return
        if path == "/knit.png":
            return self._send_bytes(200, K.to_png(seed, w, h), "image/png", extra)
        if path == "/knit.json":
            return self._send_bytes(200, K.to_json(seed, w, h).encode("utf-8"),
                                    "application/json; charset=utf-8", extra)
        return self._send_bytes(200, K.to_svg(seed, w, h).encode("utf-8"),
                                "image/svg+xml; charset=utf-8", extra)

    def do_POST(self):  # noqa: N802
        p = urlparse(self.path).path
        body = self._body()
        if p == "/api/watch":
            jobs = agent.load_watches()
            if body.get("id"):
                job = next((j for j in jobs if j.get("id") == body["id"]), None)
                if not job:
                    return self._json(404, {"error": "no such watch"})
            elif body.get("url"):
                job = {"id": body.get("id", "adhoc"), "url": body["url"],
                       "condition": body.get("condition") or {}, "notify": ""}
            else:
                return self._json(400, {"error": "give id or url"})
            try:
                base = os.environ.get("PATCHWORK_BASE", f"http://127.0.0.1:{PORT}")
                return self._json(200, agent.run_watch(job, base=base))
            except Exception as e:  # noqa: BLE001
                return self._json(500, {"error": f"{type(e).__name__}: {e}"})
        if p == "/api/lesson/delete":
            lid = body.get("id", "")
            ok = agent.delete_lesson(lid)
            if self.headers.get("Accept", "").startswith("text/html"):
                self.send_response(303)
                self.send_header("Location", "/lessons")
                self.end_headers()
                return
            return self._json(200 if ok else 404, {"deleted": ok, "id": lid})
        if p == "/api/reset":
            d = agent.data_dir()
            for fn in (agent.LESSONS, agent.RUNS):
                fp = os.path.join(d, fn)
                if os.path.exists(fp):
                    os.remove(fp)
            snap = os.path.join(d, agent.SNAPSHOTS)
            if os.path.isdir(snap):
                for fn in os.listdir(snap):
                    os.remove(os.path.join(snap, fn))
            agent.seed_watches(d)
            return self._json(200, {"reset": True})
        return self._json(404, {"error": "not found"})


PORT = int(os.environ.get("PORT", "8080"))


def main() -> int:
    agent.seed_watches(agent.data_dir())
    srv = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    print(f"patchwork on :{PORT}  data={agent.data_dir()}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
