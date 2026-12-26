"""Patchwork agent core.

Every watch job leaves a lesson on disk: which selector actually carried the
price on that site, how many steps it took, where steps were wasted, and what
the self-audit refused. The next watch on the same site starts from that
lesson and finishes in fewer steps.

No third-party imports: stdlib only, so the Sprite needs no pip install.
"""
from __future__ import annotations

import hashlib
import html as _html
import json
import os
import re
import shutil
import subprocess
import time
import urllib.error
import urllib.request
from urllib.parse import urlparse

HERE = os.path.dirname(os.path.abspath(__file__))

# Exploration order: the agent tries these in turn until one of them yields a
# price. A site whose price lives in the last one costs 5 steps on the first
# visit and 2 steps on every visit after that.
PRICE_SELECTORS = ["[data-price]", "#price", ".product-price", ".price-now"]

SOLD_TOKENS = ("sold out", "sold-out", "out of stock", "unavailable", "no longer available")

PRICE_RE = re.compile(r"(?:\$|USD\s?)\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)")

LESSONS = "lessons.jsonl"
RUNS = "runs.jsonl"
WATCHES = "watches.json"
SWEATER = "sweater.json"
SNAPSHOTS = "snapshots"


def data_dir() -> str:
    d = os.environ.get("PATCHWORK_DATA") or os.path.join(HERE, "data")
    os.makedirs(os.path.join(d, SNAPSHOTS), exist_ok=True)
    return d


def read_jsonl(path: str) -> list[dict]:
    if not os.path.exists(path):
        return []
    out = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return out


def append_jsonl(path: str, rec: dict) -> None:
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def load_watches() -> list[dict]:
    p = os.path.join(data_dir(), WATCHES)
    if not os.path.exists(p):
        return []
    with open(p, "r", encoding="utf-8") as f:
        return json.load(f)


# ---------------------------------------------------------------- fetching

LOCAL_HOSTS = ("127.0.0.1", "localhost", "::1", "0.0.0.0")

# Where the last fetch came from: "firecrawl" | "direct" | "loopback-fallback".
LAST_FETCH = {"via": "", "url": ""}


def _is_local(url: str) -> bool:
    return (urlparse(url).hostname or "") in LOCAL_HOSTS


def public_base() -> str:
    """Our own public URL (set at deploy time), so relative fixture pages can
    be scraped through the connector like any other site."""
    pb = os.environ.get("PATCHWORK_PUBLIC_BASE", "").strip()
    if not pb:
        p = os.path.join(data_dir(), "public_base.txt")
        if os.path.exists(p):
            with open(p, "r", encoding="utf-8") as f:
                pb = f.read().strip()
    return pb.rstrip("/")


# Hack-mas day-partner connectors (fly.io/hackmas, checked 12-26 04:3x):
# Box, Pinecone, WorkOS, Deepgram. Firecrawl (web fetch) and OpenRouter
# (model) are still in the Sprites catalog, so the same lookup serves them.
PARTNER_CONNECTORS = ("box", "pinecone", "deepgram", "workos")


def _gateway_env(name: str) -> str:
    key = re.sub(r"[^A-Za-z0-9]+", "_", name).upper()
    return os.environ.get("PATCHWORK_%s_GATEWAY" % key, "").strip().rstrip("/")


def _explain_gateway(text: str) -> tuple[str, str]:
    """Pull (gateway_base_url, match) out of `sprite-env connectors find` output."""
    t = text.strip()
    doc = None
    try:
        doc = json.loads(t)
    except ValueError:
        doc = None
    if doc is None:
        m = re.search(r'"?gateway_base_url"?\s*[:=]\s*"?([^"\s]+)"?', t)
        if m:
            return m.group(1).rstrip("/"), ""
        m = re.search(r'https?://[^\s"\']*?/gateway/[^\s"\']*', t)
        return (m.group(0).rstrip("/") if m else ""), ""

    def walk(x):
        if isinstance(x, dict):
            if x.get("gateway_base_url"):
                return x
            for v in x.values():
                r = walk(v)
                if r:
                    return r
        elif isinstance(x, list):
            for v in x:
                r = walk(v)
                if r:
                    return r
        return None

    node = walk(doc) or {}
    match = str(node.get("match") or (doc.get("match") if isinstance(doc, dict) else "") or "")
    return str(node.get("gateway_base_url") or "").rstrip("/"), match


def _cached_connector(name: str) -> dict:
    cache = os.path.join(data_dir(), "connectors.json")
    if os.path.exists(cache):
        try:
            with open(cache, "r", encoding="utf-8") as f:
                doc = json.load(f) or {}
            if isinstance(doc, dict) and isinstance(doc.get(name), dict):
                return doc[name]
        except (ValueError, OSError):
            pass
    return {}


def _ask_sprite_env(name: str) -> str:
    exe = shutil.which("sprite-env")
    if not exe:
        return ""
    try:
        return subprocess.run([exe, "connectors", "find", name],
                              capture_output=True, text=True, timeout=20).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def connector_gateway(name: str) -> str:
    """Locate one connector gateway by name (any of PARTNER_CONNECTORS,
    firecrawl, openrouter, ...).

    Order: PATCHWORK_<NAME>_GATEWAY env → cached data/connectors.json →
    ask the Sprite itself (`sprite-env connectors find <name>`). Returns ""
    when the connector is not attached (or the policy still says no), so
    local runs stay plain-GET.
    """
    env = _gateway_env(name)
    if env:
        return env
    gw = str(_cached_connector(name).get("gateway_base_url") or "").rstrip("/")
    if gw:
        return gw
    raw = _ask_sprite_env(name)
    gw, match = _explain_gateway(raw)
    if not gw:
        return ""
    _cache_connector(name, gw, match)
    return gw


def connector_status(probe: bool = True) -> list[dict]:
    """State of every day-partner connector (no credentials, ever).

    match is whatever `sprite-env connectors find <name>` said: connected /
    restricted (admin must allow) / available (org has not set it up) /
    none. With probe=False only the cache in data/connectors.json is read,
    so pages stay fast. PATCHWORK_CONNECTORS=a,b overrides the name list.
    """
    names = [n.strip() for n in os.environ.get("PATCHWORK_CONNECTORS", "").split(",") if n.strip()]
    out = []
    for name in (names or list(PARTNER_CONNECTORS)):
        raw = _ask_sprite_env(name) if probe else ""
        if raw.strip():
            gw, match = _explain_gateway(raw)
            node = {"name": name, "match": match or "none", "gateway_base_url": gw}
            for key in ("manage_url", "setup_url"):
                m = re.search(r'"%s"\s*:\s*"([^"]+)"' % key, raw)
                if m:
                    node[key] = m.group(1)
            _cache_connector(name, gw, node["match"])
        else:
            node = dict(_cached_connector(name)) or {"match": "none", "gateway_base_url": ""}
            node["name"] = name
            node.setdefault("match", "none")
        out.append(node)
    return out


def firecrawl_gateway() -> str:
    """Firecrawl connector gateway (web fetch side)."""
    return connector_gateway("firecrawl")


def _cache_connector(name: str, gw: str, match: str = "") -> None:
    """Remember one connector's gateway in data/connectors.json without
    clobbering the other one."""
    cache = os.path.join(data_dir(), "connectors.json")
    doc: dict = {}
    if os.path.exists(cache):
        try:
            with open(cache, "r", encoding="utf-8") as f:
                doc = json.load(f) or {}
            if not isinstance(doc, dict):
                doc = {}
        except (ValueError, OSError):
            doc = {}
    doc[name] = {"gateway_base_url": gw, "match": match,
                 "found": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
    try:
        with open(cache, "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False)
    except OSError:
        pass


def openrouter_gateway() -> str:
    """OpenRouter connector gateway (the model side)."""
    return connector_gateway("openrouter")


DEFAULT_MODEL = "deepseek/deepseek-chat"
FALLBACK_MODEL = "mistralai/mistral-small-3.2-24b-instruct"


def model_name() -> str:
    return (os.environ.get("PATCHWORK_MODEL") or DEFAULT_MODEL).strip()


def _ask_one(gw: str, model: str, messages: list[dict], max_tokens: int,
             timeout: int) -> str:
    body = json.dumps({"model": model, "messages": messages,
                       "max_tokens": max_tokens, "temperature": 0}).encode()
    for path in ("/chat/completions", "/v1/chat/completions"):
        try:
            req = urllib.request.Request(gw + path, data=body, method="POST",
                                         headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                payload = json.loads(r.read().decode("utf-8", "replace"))
        except urllib.error.HTTPError as e:
            if e.code == 404:
                continue
            return ""
        except Exception:  # noqa: BLE001
            return ""
        ch = (payload.get("choices") or [{}])[0]
        return str((ch.get("message") or {}).get("content") or "").strip()
    return ""


def _ask_model(messages: list[dict], max_tokens: int = 80, timeout: int = 40) -> str:
    """One chat completion through the OpenRouter connector gateway.

    No API key in the Sprite: the gateway attaches the credential. Returns ""
    when no connector is attached or the call fails, so every caller keeps a
    deterministic fallback.

    Router models can burn the whole token budget on reasoning and come back
    with empty content, so the default is a plain chat model and one fallback
    model is tried before giving up.
    """
    gw = openrouter_gateway()
    if not gw:
        return ""
    chain = [model_name()]
    if FALLBACK_MODEL not in chain:
        chain.append(FALLBACK_MODEL)
    for model in chain:
        txt = _ask_one(gw, model, messages, max_tokens, timeout)
        if txt:
            return txt
    return ""


def _plain_get(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "patchwork/1.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", "replace")


def _firecrawl_scrape(gw: str, url: str) -> str:
    body = json.dumps({"url": url, "formats": ["html"]}).encode()
    req = urllib.request.Request(gw + "/v2/scrape", data=body, method="POST",
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=90) as r:
        payload = json.loads(r.read().decode("utf-8", "replace"))
    data = payload.get("data", payload)
    html = data.get("html") or data.get("markdown") or ""
    if not html:
        raise RuntimeError("firecrawl returned no html")
    return html


def fetch(url: str) -> str:
    """Fetch a page as raw HTML.

    External pages go through the Firecrawl connector when one is attached.
    Our own fixture pages (/demo/*) go out via our public URL so they are
    scraped by the connector too, with a loopback fallback if the scrape
    fails. Local-only runs (no connector) are plain GET.
    """
    pb = public_base()
    if pb and url.startswith(pb):
        gw = firecrawl_gateway()
        if gw:
            try:
                html = _firecrawl_scrape(gw, url)
                LAST_FETCH.update(via="firecrawl", url=url)
                return html
            except Exception:  # noqa: BLE001
                pass
        port = os.environ.get("PORT", "8080")
        html = _plain_get(f"http://127.0.0.1:{port}" + url[len(pb):])
        LAST_FETCH.update(via="loopback-fallback" if gw else "direct", url=url)
        return html
    if not _is_local(url):
        gw = firecrawl_gateway()
        if gw:
            html = _firecrawl_scrape(gw, url)
            LAST_FETCH.update(via="firecrawl", url=url)
            return html
    html = _plain_get(url)
    LAST_FETCH.update(via="direct", url=url)
    return html


# ---------------------------------------------------------------- parsing

def _elements(html: str, selector: str) -> list[tuple[int, int, str]]:
    """Tiny selector matcher: [attr], #id, .class. Returns (start, end, inner)."""
    sel = selector.strip()
    if sel.startswith("[") and sel.endswith("]"):
        attr = re.escape(sel[1:-1])
        pat = r"<(\w+)[^>]*\b" + attr + r"\b[^>]*>(.*?)</\1>"
    elif sel.startswith("#"):
        name = re.escape(sel[1:])
        pat = r"<(\w+)[^>]*\bid\s*=\s*[\"']" + name + r"[\"'][^>]*>(.*?)</\1>"
    elif sel.startswith("."):
        name = re.escape(sel[1:])
        pat = r"<(\w+)[^>]*\bclass\s*=\s*[\"'][^\"']*\b" + name + r"\b[^\"']*[\"'][^>]*>(.*?)</\1>"
    else:
        name = re.escape(sel)
        pat = r"<" + name + r"[^>]*>(.*?)</" + name + ">"
    out = []
    for m in re.finditer(pat, html, re.IGNORECASE | re.DOTALL):
        out.append((m.start(), m.end(), m.group(m.lastindex)))
    return out


def _text(inner: str) -> str:
    return _html.unescape(re.sub(r"<[^>]+>", " ", inner)).strip()


def find_price(html: str, selector: str) -> tuple[float | None, str, int]:
    """Return (price, raw text, match start) for the first element under selector."""
    for start, _end, inner in _elements(html, selector):
        txt = _text(inner)
        m = PRICE_RE.search(txt)
        if m:
            try:
                return float(m.group(1).replace(",", "")), m.group(0).strip(), start
            except ValueError:
                continue
    return None, "", -1


def audit(html: str, start: int, price_text: str) -> str:
    """Self-audit against the same snapshot.

    A price that looks like a match can still sit inside a banner saying the
    item is gone. Look at the snapshot around the element and refuse.
    """
    if start < 0:
        return ""
    lo = max(0, start - 900)
    hi = min(len(html), start + 600)
    window = html[lo:hi].lower()
    for tok in SOLD_TOKENS:
        if tok in window:
            return f"refused: {price_text} sits inside a '{tok}' block in the same snapshot"
    return ""


# ---------------------------------------------------------------- the watch

def _cond_ok(cond: dict, price: float | None, text: str) -> bool:
    ctype = (cond or {}).get("type", "price_below")
    if ctype == "price_below":
        return price is not None and price < float(cond.get("value", 0))
    if ctype == "contains":
        return str(cond.get("text", "")).lower() in text.lower()
    return False


def _known_selector(site: str, lessons: list[dict]) -> tuple[str | None, int | None]:
    for les in reversed(lessons):
        if les.get("site") == site and les.get("selector"):
            return les["selector"], les.get("steps")
    return None, None


SEL_RE = re.compile(r"\[[a-zA-Z][\w-]*\]|#[\w-]+|\.[\w-]+")


def _think_selector(html: str, site: str) -> tuple[str, str]:
    """The fixed list missed on this page. Ask the model (through the
    OpenRouter connector) which selector looks like the price.

    Returns (selector, via); ("", "") when no model is attached or the answer
    is unusable, so the run finishes the same way it would without a model.
    """
    excerpt = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", html, flags=re.I | re.S)
    excerpt = re.sub(r"\s+", " ", excerpt).strip()[:1800]
    prompt = ("A tiny selector engine on " + site + " understands only [attr], #id and .class "
              "selectors. Which selector would carry the product price in this HTML? "
              "Answer with exactly one selector and nothing else, or the word none.\n\n" + excerpt)
    out = _ask_model([{"role": "user", "content": prompt}], max_tokens=150)
    if not out:
        return "", ""
    if out.strip().lower().strip(".") == "none":
        return "", ""
    m = SEL_RE.search(out)
    if not m:
        return "", ""
    sel = m.group(0)
    if not _elements(html, sel):
        return "", ""
    return sel, "openrouter:" + model_name()


def _phrase_lesson(facts: str, fallback: str) -> tuple[str, str]:
    """Let the model write the one lesson line for this run from the facts.
    Falls back to the heuristic sentence when no model is attached."""
    prompt = ("You are Patchwork, a small web-watching agent. From the facts of one run, "
              "write ONE lesson for your future self: imperative, at most 30 words, plain ASCII. "
              "If an audit refused the price, the lesson must say what was refused.\n\n" + facts)
    out = _ask_model([{"role": "user", "content": prompt}], max_tokens=320)
    line = " ".join((out or "").split()).strip().strip('"').strip()
    if not line or len(line) > 240:
        return fallback, ""
    return line, "openrouter:" + model_name()


def run_watch(job: dict, base: str = "http://127.0.0.1:8080") -> dict:
    d = data_dir()
    ts = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    raw_url = job["url"]
    if raw_url.startswith("http"):
        url = raw_url
    else:
        b = base.rstrip("/")
        pb = public_base()
        if pb and _is_local(b) and firecrawl_gateway():
            base = pb  # go out through the connector instead of loopback
            b = pb
        url = b + raw_url
    site = urlparse(url).netloc or "local"
    condition = job.get("condition") or {}

    lessons = read_jsonl(os.path.join(d, LESSONS))
    known, prev_steps = _known_selector(site, lessons)

    html = fetch(url)
    via = LAST_FETCH["via"]
    snap_id = hashlib.sha1((url + ts).encode()).hexdigest()[:10]
    with open(os.path.join(d, SNAPSHOTS, snap_id + ".html"), "w", encoding="utf-8") as f:
        f.write(html)

    wasted: list[str] = []
    price: float | None = None
    price_text = ""
    start = -1
    selector = ""
    mode = "explore"
    steps = 0

    if known:
        price, price_text, start = find_price(html, known)
        if price is not None:
            mode = "recall"
            selector = known
            steps = 2  # one fetch + one read with the remembered selector

    think_via = ""
    if price is None:
        mode = "explore"
        selector = ""
        attempts = 0
        for sel in PRICE_SELECTORS:
            attempts += 1
            price, price_text, start = find_price(html, sel)
            if price is not None:
                selector = sel
                break
            wasted.append(sel)
        steps = 1 + attempts  # one fetch + one step per selector tried
        if price is None:
            # the fixed list missed: ask the model once for a selector
            think_sel, think_via = _think_selector(html, site)
            if think_sel:
                attempts += 1
                price, price_text, start = find_price(html, think_sel)
                if price is not None:
                    selector = think_sel
                else:
                    wasted.append(think_sel)
                steps = 1 + attempts

    all_text = _text(html)
    matched = _cond_ok(condition, price, all_text)
    audit_msg = audit(html, start, price_text) if price is not None else ""
    reported = bool(matched and not audit_msg)

    # -- what was learned this run
    bits = []
    if mode == "explore" and selector:
        bits.append(f"selector {selector} carries the price on {site}")
        if wasted:
            bits.append("skip " + " ".join(wasted))
    elif mode == "explore" and not selector:
        bits.append(f"no selector in the list found a price on {site}")
    if mode == "recall":
        bits.append(f"reused {selector} on {site}: {steps} steps"
                    + (f" vs {prev_steps} before" if prev_steps else ""))
    if audit_msg:
        bits.append(audit_msg)
    if not matched and not audit_msg:
        bits.append("condition not met")
    heuristic = "; ".join(bits) or "nothing new"
    facts = ("site: " + site + "\nurl: " + url + "\nmode: " + mode
             + "\nselector: " + (selector or "none") + "\nsteps: " + str(steps)
             + "\nwasted tries: " + (" ".join(wasted) or "none")
             + "\nprice seen: " + (price_text or "none")
             + "\nmatched condition: " + str(matched)
             + "\naudit refused: " + (audit_msg or "no")
             + "\nheuristic note: " + heuristic)
    learned, think_via2 = _phrase_lesson(facts, heuristic)
    think_via = think_via or think_via2

    lid = hashlib.sha1((url + ts + learned).encode()).hexdigest()[:8]
    lesson = {
        "id": lid, "ts": ts, "job": job.get("id", ""), "site": site, "url": url,
        "via": via, "think": think_via,
        "mode": mode, "selector": selector, "steps": steps, "wasted": wasted,
        "price": price, "price_text": price_text, "matched": matched,
        "reported": reported, "audit": audit_msg, "learned": learned,
        "snapshot": f"{SNAPSHOTS}/{snap_id}.html",
    }
    append_jsonl(os.path.join(d, LESSONS), lesson)

    run = {
        "ts": ts, "job": job.get("id", ""), "url": url, "site": site,
        "via": via, "think": think_via,
        "mode": mode, "steps": steps, "price": price, "matched": matched,
        "reported": reported, "audit": audit_msg, "lesson_id": lid,
        "notify": job.get("notify", ""),
    }
    append_jsonl(os.path.join(d, RUNS), run)
    _touch_sweater(d, ts)

    return {"run": run, "lesson": lesson, "snapshot": snap_id}


def _touch_sweater(d: str, ts: str) -> None:
    p = os.path.join(d, SWEATER)
    state = {"updated": ts, "yarn": "clash-12", "derived_from": LESSONS}
    with open(p, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False)


def lessons(d: str | None = None) -> list[dict]:
    d = d or data_dir()
    return read_jsonl(os.path.join(d, LESSONS))


def runs(d: str | None = None) -> list[dict]:
    d = d or data_dir()
    return read_jsonl(os.path.join(d, RUNS))


def delete_lesson(lid: str) -> bool:
    d = data_dir()
    p = os.path.join(d, LESSONS)
    items = read_jsonl(p)
    kept = [x for x in items if x.get("id") != lid]
    if len(kept) == len(items):
        return False
    with open(p, "w", encoding="utf-8") as f:
        for x in kept:
            f.write(json.dumps(x, ensure_ascii=False) + "\n")
    _touch_sweater(d, time.strftime("%Y-%m-%dT%H:%M:%S%z"))
    return True


def seed_watches(d: str) -> None:
    p = os.path.join(d, WATCHES)
    if os.path.exists(p):
        return
    demo = [
        {"id": "demo-a", "url": "/demo/shop-a.html",
         "condition": {"type": "price_below", "value": 40},
         "notify": "Tell me when the enamel mug drops under $40"},
        {"id": "demo-b", "url": "/demo/shop-b.html",
         "condition": {"type": "price_below", "value": 40},
         "notify": "Tell me when the camp kettle drops under $40"},
    ]
    with open(p, "w", encoding="utf-8") as f:
        json.dump(demo, f, indent=2)
