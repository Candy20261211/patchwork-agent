#!/usr/bin/env python3
"""English narration for the Patchwork demo video.

Two steps, both offline except the TTS call:

  python3 tests/voiceover.py plan --out DIR
      Synthesizes one mp3 per caption line (edge-tts, cached in DIR/vo/) and
      writes DIR/vo_holds.json = per-caption hold in ms (speech + pad).

  BASE=http://127.0.0.1:8080 OUT=DIR VO=DIR/vo_holds.json node tests/record_demo.mjs
      Records the video; captions are held for exactly the narration length and
      DIR/captions_times.json gets every caption's real start time.

  python3 tests/voiceover.py mux --out DIR
      Lays the mp3s at their caption start times onto DIR/patchwork-demo.mp4
      -> DIR/patchwork-demo-voiced.mp4, then checks the result.

No third-party python packages. ffmpeg + edge-tts on PATH.
"""
import argparse
import json
import os
import re
import subprocess
import sys

# Must match the await say(...) calls in tests/record_demo.mjs, in order.
# What is spoken is the caption text itself, cleaned up for speech.
NARRATION = [
    "Patchwork. A web agent that remembers every lesson, and knits them into a sweater.",
    "Nothing learned yet. Empty sweater. Zero lessons on disk.",
    "Shop A, first visit. It explores. Five steps to find the price. Twenty nine dollars, under forty. It tells you.",
    "One lesson written to disk equals one patch sewn onto the sweater.",
    "Shop B. Recall, in two steps. Thirty eight dollars is under forty, but it sits in a sold out block. Refused.",
    "Two lessons, two patches. The sweater gets uglier the longer it works.",
    "This page is lessons dot json l, the file on the agent's own disk.",
    "Shop B's lesson. The audit note, and why the thirty eight dollars was refused.",
    "Same shop twice. Five steps on the first visit, two once it remembers. The refusal is in the audit column.",
    "Delete a lesson, and its patch unknits. The sweater is the memory.",
    "One patch left.",
    "On a Fly dot io Sprite. Woken by automation, the web via Firecrawl, the model via OpenRouter.",
]

VOICE_DEFAULT = "en-US-AndrewNeural"
RATE_DEFAULT = "+8%"
PAD_MS_DEFAULT = 450


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


def ff_duration(path):
    """Duration in seconds from `ffmpeg -i` stderr (ffprobe is not guaranteed)."""
    r = run(["ffmpeg", "-hide_banner", "-i", path])
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+\.\d+)", r.stderr or "")
    if not m:
        raise SystemExit(f"cannot read duration of {path}: {(r.stderr or '')[-300:]}")
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))


def norm(s):
    s = s.lower()
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return " ".join(s.split())


def cmd_plan(args):
    out = os.path.abspath(args.out)
    vo_dir = os.path.join(out, "vo")
    os.makedirs(vo_dir, exist_ok=True)
    holds = []
    for i, text in enumerate(NARRATION):
        mp3 = os.path.join(vo_dir, f"line_{i:02d}.mp3")
        if args.force or not (os.path.exists(mp3) and os.path.getsize(mp3) > 1000):
            r = run(["edge-tts", "--voice", args.voice, f"--rate={args.rate}",
                     "--text", text, "--write-media", mp3])
            if r.returncode != 0 or not os.path.exists(mp3) or os.path.getsize(mp3) < 1000:
                print(f"FAIL tts line {i}: {r.stderr.strip()[:200]}", file=sys.stderr)
                return 2
        dur = ff_duration(mp3)
        hold_ms = int(round(dur * 1000)) + args.pad
        holds.append(hold_ms)
        print(f"line {i:02d}  {dur:5.2f}s  hold {hold_ms}ms  {text[:60]}")
    path = os.path.join(out, "vo_holds.json")
    with open(path, "w") as f:
        json.dump(holds, f)
    print(f"wrote {path}: {len(holds)} holds, total {sum(holds)/1000:.1f}s (plus non-caption pauses)")
    return 0


def cmd_mux(args):
    out = os.path.abspath(args.out)
    video = args.video or os.path.join(out, "patchwork-demo.mp4")
    voiced = args.voiced or os.path.join(out, "patchwork-demo-voiced.mp4")
    vo_dir = args.vo or os.path.join(out, "vo")
    times_path = args.times or os.path.join(out, "captions_times.json")
    with open(times_path) as f:
        said = json.load(f)
    if len(said) != len(NARRATION):
        print(f"FAIL captions {len(said)} != narration {len(NARRATION)}", file=sys.stderr)
        return 2
    for i, (s, n) in enumerate(zip(said, NARRATION)):
        if len(norm(s.get("text", ""))) < 8:
            print(f"FAIL caption {i} text empty in timeline", file=sys.stderr)
            return 2
    vdur = ff_duration(video)
    inputs = ["-i", video]
    fparts = []
    for i, s in enumerate(said):
        mp3 = os.path.join(vo_dir, f"line_{i:02d}.mp3")
        if not os.path.exists(mp3):
            print(f"FAIL missing {mp3}", file=sys.stderr)
            return 2
        inputs += ["-i", mp3]
        start = int(s["startMs"])
        fparts.append(f"[{i+1}:a]aresample=44100,adelay={start}:all=1[a{i}]")
    mix_in = "".join(f"[a{i}]" for i in range(len(said)))
    fc = ";".join(fparts) + f";{mix_in}amix=inputs={len(said)}:duration=longest:normalize=0[aout]"
    cmd = (["ffmpeg", "-y", "-loglevel", "error"] + inputs +
           ["-filter_complex", fc, "-map", "0:v", "-map", "[aout]",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "128k",
            "-t", f"{vdur:.2f}", "-movflags", "+faststart", voiced])
    r = run(cmd)
    if r.returncode != 0 or not os.path.exists(voiced):
        print("FAIL ffmpeg mux:", (r.stderr or "")[-600:], file=sys.stderr)
        return 2
    # ---- verify ----------------------------------------------------------
    rdur = ff_duration(voiced)
    probe = run(["ffmpeg", "-hide_banner", "-i", voiced]).stderr or ""
    has_audio = "Audio: aac" in probe
    size_mb = os.path.getsize(voiced) / 1048576
    last_end_ms = max(s["startMs"] + s["holdMs"] for s in said)
    checks = [
        ("audio track present (aac)", has_audio),
        ("duration within 1.5s of silent cut", abs(rdur - vdur) <= 1.5),
        ("narration ends inside the video", last_end_ms / 1000 <= vdur + 0.05),
        ("size > 1MB", size_mb > 1.0),
    ]
    ok = True
    for name, cond in checks:
        print(("PASS " if cond else "FAIL ") + name)
        ok = ok and cond
    print(f"voiced: {voiced}  {size_mb:.2f} MB  duration {vdur:.2f}s -> {rdur:.2f}s")
    return 0 if ok else 1


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan")
    p.add_argument("--out", required=True)
    p.add_argument("--voice", default=VOICE_DEFAULT)
    p.add_argument("--rate", default=RATE_DEFAULT)
    p.add_argument("--pad", type=int, default=PAD_MS_DEFAULT)
    p.add_argument("--force", action="store_true")
    p.set_defaults(fn=cmd_plan)
    m = sub.add_parser("mux")
    m.add_argument("--out", required=True)
    m.add_argument("--video")
    m.add_argument("--voiced")
    m.add_argument("--vo")
    m.add_argument("--times")
    m.set_defaults(fn=cmd_mux)
    a = ap.parse_args()
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
