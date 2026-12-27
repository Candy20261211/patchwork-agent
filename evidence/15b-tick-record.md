# 15b tick-demo record - page demo recorded after the 13:00 CST automation tick (Ellis)

recorded_at_cst : 2026-12-27 13:01:36 CST
base_url        : https://lynx-patchwork-caka5.sprites.app
file            : evidence/15b-tick-demo.mp4
size_bytes      : 2348832
sha256          : f6a0da50344f02e4424166597e0a489330328cd5fb6639a1753103c5e31a497a
driver          : 参赛/knit/守候/record_demo_tick.mjs (Playwright Chromium, 1280x720, recordVideo)
command         : BASE=https://lynx-patchwork-caka5.sprites.app OUT=/mnt/mushroom_kingdom/参赛/knit/真域名重录_1300 PW_PATH=/tmp/pw_rec/node_modules/playwright-core node record_demo_tick.mjs

## why a second pass

The earlier 15b-demo.mp4 was recorded at 09:58 CST from a reset state (0/0/0).
This pass is recorded AFTER the automation tick, with no /api/reset and no
run-watch click, so every number on screen is what the cron tick left behind.

## tick raw (Sprites API GET /sprites/lynx-patchwork/automations/tick)

last_triggered_at = 2026-12-27T05:00:00Z
last_finished_at  = 2026-12-27T05:00:02Z
last_exit_code    = 0
last_error        = None
next_run_at       = 2026-12-27T11:00:00Z
baseline was      = 2026-12-27T00:40:27Z / 2026-12-27T00:40:28Z

## live state after the tick (GET /api/state)

runs=2 lessons=2 patches=2

Recording made no state change: state_before.json == state_after.json counts.

## four X-Knit-* headers (same moment, live domain)

x-knit-pattern:    cat
x-knit-palette:    retro_rust
x-knit-wh:         24x24
x-knit-seed-ascii: ugly-cat
count = 4/4  (GET /knit, GET /knit.png, HEAD, If-None-Match -> 304)
