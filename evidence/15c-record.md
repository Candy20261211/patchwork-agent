# 15c record - /knit contract recording on the live Sprite (Ellis)

recorded_at_cst : 2026-12-27 09:28:23 - 09:29:43 CST
recorded_at_utc : 2026-12-27 01:28:23 - 01:29:43 UTC
base_url        : https://lynx-patchwork-caka5.sprites.app
sprite          : lynx-patchwork (app root /home/sprite/patchwork, http on :8080)
file            : evidence/15c-knit-api-demo.mp4
size_bytes      : 1639037
sha256          : 069d16d7d41ba4fd4072abd3e8dc2a70e5fe08282f93b8e2a6cb8d2e01777a5e
video           : h264 / yuv420p / 1600x900 / 25 fps / 84.32 s / no audio track
driver          : ellis_home/knit/rec driver script (Xvfb 1600x900 + xterm + ffmpeg x11grab)
script          : ellis_home/knit/rec demo.sh (9 beats, real Sprite domain as BASE)
beat_1_drop     : sprite exec of the drop script against /home/sprite/patchwork and /home/sprite/evidence
drop_log        : /home/sprite/knit_drop/ (drop_20261227_012826.log inside the Sprite)
self_check      : PASS 11 / FAIL 0 (knit contract self-check script against the live domain)

## beat offsets (from timeline_live.tsv, beat 1 = 01:28:23 UTC)

| beat | offset | content |
|---|---|---|
| 1 | +00s | drop.sh on Sprite: sync + route + serve + 11 self-checks + evidence |
| 2 | +09s | /knit?seed=ugly-cat twice, sha256 both = 06c69d1116ee6a65c0d25c6378c77ecea1efda27a196f6b60e68ac7a4fe58399 |
| 3 | +16s | ascii_twin.py ugly-cat, rows=24 DIFF=0 |
| 4 | +21s | /knit.png headers + IHDR (900, 900), 8543 B, ETag "knit-1f2b117297ad5b0a" |
| 5 | +29s | If-None-Match -> 304 body=0; other seed with same ETag -> 200 |
| 6 | +35s | bad params: seed=&w=24 / w=99 / w=abc -> 400 x3 |
| 7 | +44s | /knit/list: 5 patterns, 4 palettes, w_range [8, 48] |
| 8 | +48s | knit self-check script against the live domain: PASS 11 / FAIL 0 |
| 9 | +65s | 100 seeds walk: patterns/palettes all present, errors: none |

## four X-Knit-* headers on the live domain

curl -s -D- -o /dev/null "https://lynx-patchwork-caka5.sprites.app/knit?seed=ugly-cat&w=24&h=24"

```
HTTP/1.1 200 OK
cache-control: public, max-age=31536000, immutable
etag: "knit-1f2b117297ad5b0a"
x-knit-pattern: cat
x-knit-palette: retro_rust
x-knit-wh: 24x24
x-knit-seed-ascii: ugly-cat
```

re-checked anonymously at 2026-12-27 09:37 CST / 01:37 UTC: 4/4 headers,
/knit?seed=ugly-cat -> 200 7851 B sha256 06c69d1116ee6a65c0d25c6378c77ecea1efda27a196f6b60e68ac7a4fe58399,
If-None-Match -> 304 body=0 B.

## files pulled back from the Sprite (same recording run)

sprite:/home/sprite/evidence/15a-knit-same-seed.png
  sha256 9ef8ee89f9b58c1698b9cc2343be4b01da8580bce97b774fe2562d25fe9a106c, 8543 B, 900x900 PNG
sprite:/home/sprite/evidence/15a-sha.txt -> evidence/15a-sha.txt (English header, numeric lines byte-identical)
sprite:/home/sprite/evidence/15-demo.md -> evidence/15-demo.md (English header)
