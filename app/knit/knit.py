#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Ugly-sweater pattern generator, core module (stdlib only).

Contract (15a-knit):
  GET /knit?seed=<any string>&w=<8..48>&h=<8..48>  -> image/svg+xml
  GET /knit.png?seed=...&w=...&h=...               -> image/png 900x900
  GET /knit.json?seed=...&w=...&h=...              -> application/json
  GET /knit/list                                   -> pattern/palette id list

Stdlib only. Same seed + same w/h -> identical bytes (no timestamp, no RNG, no locale).
"""
import hashlib
import json
import sys
import zlib

PATTERNS = ["snowflake", "reindeer", "cat", "zigzag", "stripe"]

PALETTES = [
    {"id": "ugly_moss",   "main": "#C8102E", "accent": "#1E7A3C", "third": "#F2C230",
     "bg": "#F5EFE0", "edge": "#22301F"},
    {"id": "candy_blood", "main": "#E4002B", "accent": "#00A86B", "third": "#FFC72C",
     "bg": "#FFF7E6", "edge": "#3A0D14"},
    {"id": "neon_moss",   "main": "#FF1744", "accent": "#00E676", "third": "#FFD600",
     "bg": "#FFFFFF", "edge": "#1B1B1B"},
    {"id": "retro_rust",  "main": "#B5121B", "accent": "#2E7D32", "third": "#E0A100",
     "bg": "#EFE6D3", "edge": "#231F20"},
]

REINDEER = [
    "....#......#....",
    "...###....###...",
    "...###....###...",
    "....##....##....",
    ".....##..##.....",
    "....########....",
    "...##########...",
    "...###.##.###...",
    "...##########...",
    "....###..###....",
    ".....######.....",
    "......####......",
    "......####......",
    ".....######.....",
    "....########....",
    ".....######.....",
]

CAT = [
    ".##..........##.",
    ".##..........##.",
    ".###........###.",
    ".#.##......##.#.",
    ".#..########..#.",
    ".##..######..##.",
    ".##############.",
    ".##.##....##.##.",
    ".##.##....##.##.",
    ".##############.",
    ".##.###..###.##.",
    ".##..######..##.",
    "..#...####...#..",
    "..##..#..#..##..",
    "...##########...",
    "....########....",
]

# color slots: 0=main 1=accent 2=third 3=bg 4=edge
S_MAIN, S_ACCENT, S_THIRD, S_BG, S_EDGE = 0, 1, 2, 3, 4


def _stream(seed, tag, n):
    """Counter-mode SHA-256; reproducible across languages."""
    out = b""
    i = 0
    while len(out) < n:
        out += hashlib.sha256(seed.encode("utf-8") + b"|" + tag + b"|" + str(i).encode("ascii")).digest()
        i += 1
    return out[:n]


def _bits(seed, tag, n):
    return list(bytearray(_stream(seed, tag, n)))


def plan(seed, w, h):
    """seed+w+h -> deterministic (pattern, palette, params)."""
    b = _bits(seed, b"knit", 16)
    pat = PATTERNS[b[0] % len(PATTERNS)]
    pal = PALETTES[b[1] % len(PALETTES)]
    params = {
        "phase": b[2] % 6,
        "period": 3 + (b[3] % 4),        # 3..6
        "band": 1 + (b[4] % 3),          # 1..3
        "tile_mirror": bool(b[5] & 1),
        "split": 0 if w < 16 else (w // 2 + (b[6] % 3) - 1),
        "axis": b[7] & 1,                # 0=horizontal stripes 1=vertical stripes
        "knob": 1 + (b[8] % 2),          # snowflake arm thickness
    }
    return pat, pal, params


def _bitmap_cell(bm, gx, gy, w, h, params):
    """Place a 16x16 bitmap in integer blocks, centered in the (w,h) inner box.
    Returns a color slot, or None = transparent.

    Inner side >= 16: tile fits 1:1 and repeats to fill extra space (mirrored
    every other block, jacquard feel); smaller: nearest-neighbor downscale so
    the motif stays recognizable.
    """
    n = len(bm)
    iw, ih = w, h
    if iw <= 0 or ih <= 0:
        return None
    side = min(iw, ih)
    if side >= n:
        reps = max(1, side // n)   # 1:1 fit; repeat block to fill extra space
        tile = n
    else:
        reps = 1
        tile = side              # small box: nearest-neighbor shrink, motif stays readable
    blk_w = tile * reps
    blk_h = tile * reps
    ox = (iw - blk_w) // 2
    oy = (ih - blk_h) // 2
    if gx < ox or gy < oy or gx >= ox + blk_w or gy >= oy + blk_h:
        return None
    lx = gx - ox
    ly = gy - oy
    tx = lx // tile
    ty = ly // tile
    fx = (lx % tile) * n // tile
    fy = (ly % tile) * n // tile
    if params["tile_mirror"]:
        if tx % 2:
            fx = n - 1 - fx
        if ty % 2:
            fy = n - 1 - fy
    ch = bm[fy][fx]
    if ch == "#":
        return S_MAIN
    if ch == "o":
        return S_THIRD
    return None


def cell(pat, pal, params, gx, gy, w, h):
    """Grid coordinate -> color slot. Pure function."""
    if pat == "snowflake":
        cx2 = w - 1
        cy2 = h - 1
        ax = abs(2 * gx - cx2)
        ay = abs(2 * gy - cy2)
        r = max(ax, ay)
        d = min(ax, ay, abs(ax - ay))
        k = params["knob"]
        if r <= 1:
            return S_THIRD
        if (r // 2) % params["period"] == 0 and d <= k:
            return S_MAIN
        if (r // 2) % params["period"] == 1 and d <= 1 + k:
            return S_ACCENT
        if r % 4 == 2 and d <= 1:
            return S_THIRD
        return S_BG
    if pat in ("reindeer", "cat"):
        bm = REINDEER if pat == "reindeer" else CAT
        s = _bitmap_cell(bm, gx, gy, w, h, params)
        # empty cells keep a fine background weave, no big blank areas
        if s is None:
            return S_BG if (gy // max(1, params["band"])) % 2 == 0 else S_BG
        return s
    if pat == "zigzag":
        p = params["period"]
        band = ((gy + (gx + params["phase"]) % p) // params["band"]) % 3
        return [S_MAIN, S_ACCENT, S_THIRD][band]
    if pat == "stripe":
        if params["axis"] == 0:
            t = gy
            cut = h
        else:
            t = gx
            cut = w
        seg = 0
        pos = 0
        band = params["band"]
        # width sequence cycles 1,2,3 (stepped by band)
        while pos <= t and pos < cut:
            seg += 1
            pos += band + (seg % 3)
        idx = seg % 3
        edge = params["split"]
        if edge and params["axis"] == 0 and gx == edge:
            return S_THIRD
        if edge and params["axis"] == 1 and gy == edge:
            return S_THIRD
        return [S_MAIN, S_ACCENT, S_THIRD][idx]
    return S_BG


def grid(seed, w, h):
    pat, pal, params = plan(seed, w, h)
    border = 1 if (w >= 10 and h >= 10) else 0
    rows = []
    for gy in range(h):
        row = []
        for gx in range(w):
            if border and (gx == 0 or gy == 0 or gx == w - 1 or gy == h - 1):
                s = S_EDGE
            else:
                s = cell(pat, pal, params, gx - border, gy - border, w - 2 * border, h - 2 * border)
                if s is None:
                    s = S_BG
            row.append(s)
        rows.append(row)
    return pat, pal, params, rows


SLOT_KEY = {S_MAIN: "main", S_ACCENT: "accent", S_THIRD: "third", S_BG: "bg", S_EDGE: "edge"}


def to_svg(seed, w, h):
    pat, pal, params, rows = grid(seed, w, h)
    # merge per color to cut node count; fixed order (slots 0..4, row-major)
    parts = []
    for gy in range(h):
        for gx in range(w):
            s = rows[gy][gx]
            parts.append((s, gx, gy))
    out = ['<svg xmlns="http://www.w3.org/2000/svg" width="900" height="900" '
           'viewBox="0 0 %d %d" shape-rendering="crispEdges" data-seed="%s" data-pattern="%s" '
           'data-palette="%s">' % (w, h, _xml_attr(seed), pat, pal["id"])]
    for slot in (S_BG, S_MAIN, S_ACCENT, S_THIRD, S_EDGE):
        color = pal[SLOT_KEY[slot]]
        rs = [(gx, gy) for (s, gx, gy) in parts if s == slot]
        if not rs:
            continue
        d = "".join("M%d %dh1v1h-1z" % (gx, gy) for gx, gy in rs)
        out.append('<path fill="%s" d="%s"/>' % (color, d))
    out.append("</svg>")
    return "".join(out)


def _xml_attr(s):
    return (s.replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;").replace(">", "&gt;"))


def to_json(seed, w, h):
    pat, pal, params, rows = grid(seed, w, h)
    return json.dumps({
        "seed": seed, "w": w, "h": h, "pattern": pat, "palette": pal["id"],
        "colors": [pal["main"], pal["accent"], pal["third"], pal["bg"], pal["edge"]],
        "rows": ["".join("%X" % (rows[gy][gx] + 1) for gx in range(w)) for gy in range(h)],
    }, ensure_ascii=False, sort_keys=True)


def to_png(seed, w, h, size=900):
    """Stdlib-only PNG writer; nearest-neighbor upscale, always size x size."""
    pat, pal, params, rows = grid(seed, w, h)
    hexes = [pal["main"], pal["accent"], pal["third"], pal["bg"], pal["edge"]]
    rgb = []
    for hx in hexes:
        rgb.append((int(hx[1:3], 16), int(hx[3:5], 16), int(hx[5:7], 16)))
    raw = bytearray()
    for py in range(size):
        raw.append(0)  # filter type 0
        gy = py * h // size
        line = rows[gy]
        for px in range(size):
            r, g, b = rgb[line[px * w // size]]
            raw.append(r)
            raw.append(g)
            raw.append(b)

    def chunk(tag, data):
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return (len(data)).to_bytes(4, "big") + tag + data + crc.to_bytes(4, "big")

    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct_pack(size, size))
    png += chunk(b"IDAT", zlib.compress(bytes(raw), 9))
    png += chunk(b"IEND", b"")
    return png


def struct_pack(w, h):
    return w.to_bytes(4, "big") + h.to_bytes(4, "big") + bytes([8, 2, 0, 0, 0])


def main(argv):
    if len(argv) < 2:
        print("usage: knit.py svg|png|json|plan <seed> [w] [h]")
        return 2
    op = argv[1]
    if op == "list":
        print(json.dumps({"patterns": PATTERNS, "palettes": [p["id"] for p in PALETTES]}, ensure_ascii=False))
        return 0
    seed = argv[2] if len(argv) > 2 else "ellis"
    w = int(argv[3]) if len(argv) > 3 else 24
    h = int(argv[4]) if len(argv) > 4 else 24
    if op == "svg":
        sys.stdout.write(to_svg(seed, w, h))
    elif op == "json":
        sys.stdout.write(to_json(seed, w, h))
    elif op == "plan":
        pat, pal, params = plan(seed, w, h)
        print(json.dumps({"pattern": pat, "palette": pal["id"], "params": params}, ensure_ascii=False, sort_keys=True))
    elif op == "png":
        sys.stdout.buffer.write(to_png(seed, w, h))
    else:
        print("unknown op %s" % op)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
