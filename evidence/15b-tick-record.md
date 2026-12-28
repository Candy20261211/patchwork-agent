# 15b tick-demo record - page demo recorded after the 01:00 CST automation tick (Ellis)

recorded_at_cst : 2026-12-29 01:15:43 - 01:16:27 CST
recorded_at_utc : 2026-12-28 17:15:43 - 17:16:27 UTC
base_url        : https://lynx-patchwork-caka5.sprites.app
file            : evidence/15b-tick-demo.mp4
size_bytes      : 2384432
sha256          : 0ef517b96664c95f8467c6f9dbd92869bd031f2f35898c1fa7665259c481daee
video           : h264 / yuv420p / 1280x720 / 25 fps / 43.92 s / no audio track, English captions burned in
driver          : record_demo_tick.mjs (Playwright Chromium, 1280x720, recordVideo)
command         : PLAYWRIGHT_BROWSERS_PATH=/root/.hermes/home/.cache/ms-playwright \
                  PW_PATH=/tmp/pw_rec/node_modules/playwright-core \
                  BASE=https://lynx-patchwork-caka5.sprites.app \
                  OUT=/mnt/mushroom_kingdom/参赛/knit/真域名重录_0115 \
                  node record_demo_tick.mjs
checks          : 5 passed, 0 failed (pre-flight state non-empty, post-flight state unchanged,
                  zero page errors, mp4 >= 1 MB, resolution 1280x720)

## why another pass

This pass is recorded AFTER the 01:00 CST automation tick (2026-12-28T17:00:00Z), with no
/api/reset and no run-watch click, so every number on screen is what that cron tick left
behind: 14 lessons / 14 patches / 14 runs (baseline before this tick was 12/12/12).

## tick raw (Sprites API GET /sprites/lynx-patchwork/automations/tick)

last_triggered_at = 2026-12-28T17:00:00Z
last_finished_at  = 2026-12-28T17:00:03Z
last_exit_code    = 0
last_error        = None
enabled           = True
next_run_at       = 2026-12-28T23:00:00Z
previous tick was = 2026-12-28T11:00:00Z / 2026-12-28T11:00:02Z

## live state after the tick (GET /api/state, HTTP 200)

lessons=14 patches=14 runs=14  (12/12/12 before this tick, +2/+2/+2)
last_runs = 5 rows; newest two ts = 2026-12-28T17:00:02+0000 / 17:00:03+0000

Recording made no state change: state_before.json == state_after.json counts.

## four X-Knit-* headers (same moment, live domain)

x-knit-pattern:    cat
x-knit-palette:    retro_rust
x-knit-wh:         24x24
x-knit-seed-ascii: ugly-cat
count = 4/4 on all four paths:
  GET  /knit?seed=ugly-cat&w=24&h=24      -> 200  7851 B  etag "knit-1f2b117297ad5b0a"
  GET  /knit.png?seed=ugly-cat&w=24&h=24  -> 200  8543 B  etag "knit-1f2b117297ad5b0a"
  HEAD /knit?seed=ugly-cat&w=24&h=24      -> 200
  GET  /knit?seed=ugly-cat&w=24&h=24  If-None-Match: "knit-1f2b117297ad5b0a" -> 304, body 0 B
variants: seed=hello%20world -> x-knit-seed-ascii: hello%20world (etag knit-306665b7e33fd4f8)
          seed=%E4%B8%AD%E6%96%87%20ok -> x-knit-seed-ascii: %E4%B8%AD%E6%96%87%20ok (etag knit-230b8ed0074afb57)

## no state was touched

No /api/reset, no run-watch click: runs/lessons/patches stayed 14/14/14 before and after.
