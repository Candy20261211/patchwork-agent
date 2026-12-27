# 15b record - page demo recording on the live Sprite (Ellis)

recorded_at_cst : 2026-12-27 09:58:15 - 09:59:44 CST
recorded_at_utc : 2026-12-27 01:58:15 - 01:59:44 UTC
base_url        : https://lynx-patchwork-caka5.sprites.app
sprite          : lynx-patchwork (app root /home/sprite/patchwork, http on :8080)
owner           : Ellis (sole owner of the 15b recording; main-AI holds the evidence/15 slot in the repo)
file            : evidence/15b-demo.mp4
size_bytes      : 3548287
sha256          : 1e64d9f3a1addb322e9f08b088b3165e513ba023e8ebc69ef66a2c9cf75001c3
video           : h264 / yuv420p / 1280x720 / 25 fps / 61.84 s / no audio track, English captions burned in
driver          : app/tests/record_demo.mjs (Playwright Chromium 159.0.8154.6, playwright-core 1.66.1, viewport 1280x720, recordVideo)
command         : PLAYWRIGHT_BROWSERS_PATH=/root/.hermes/home/.cache/ms-playwright \
                  PW_PATH=/tmp/pw_rec/node_modules/playwright-core \
                  BASE=https://lynx-patchwork-caka5.sprites.app OUT=/tmp/rec15b \
                  node tests/record_demo.mjs
captions        : 12 captions, timeline in /tmp/rec15b/captions_times.json (burned into the video)

## pre-flight on the live state (why /api/reset was safe to call)

```
$ curl -s https://lynx-patchwork-caka5.sprites.app/api/state
{"lessons": 0, "patches": 0, "runs": 0, "last_runs": [], "watches": [demo-a, demo-b], ...}
```

The sprite was already at 0/0/0 (Lynx D6 reset), so the POST /api/reset that the
recorder issues at t=0 wiped nothing. Watches (demo-a, demo-b) are untouched by reset.

## story beats and the checks the recorder made on the live run

```
PASS reset ok
PASS demo-a: explore 5 steps, reported, 1 lesson = 1 patch
PASS demo-b: recall 2 steps, reported=false, audit says sold out
PASS delete dropped one lesson and one patch
PASS zero page errors
PASS mp4 exists and is at least 1 MB
PASS resolution is 1280x720

7 passed, 0 failed
```

| caption idx | start ms | hold ms | beat |
|---|---|---|---|
| 0 | 2034 | 3200 | title card (Patchwork) |
| 1 | 5307 | 2600 | empty sweater, 0 lessons |
| 2 | 9617 | 4400 | shop A: explore 5 steps, $29 under $40, reported |
| 3 | 16584 | 2800 | 1 lesson = 1 patch |
| 4 | 22678 | 5600 | shop B: recall 2 steps, $38 in SOLD OUT block, refused |
| 5 | 30676 | 3000 | 2 lessons, 2 patches |
| 6 | 34036 | 2200 | /lessons page = lessons.jsonl on disk |
| 7 | 36455 | 4600 | demo-b lesson detail: audit note, refusal reason |
| 8 | 41391 | 5400 | /runs page: 5 steps -> 2 steps, refusal in audit column |
| 9 | 47390 | 2400 | delete a lesson, its patch unknits |
| 10 | 51488 | 2200 | one patch left |
| 11 | 55678 | 4600 | on a Fly.io Sprite: woken by automation, web via Firecrawl, model via OpenRouter |

## post-recording state and cleanup

```
$ curl /api/state   (right after recording)
{'lessons': 1, 'patches': 1, 'runs': 2}

$ curl -X POST /api/reset  -> 200
$ curl /api/state   (after reset)
{'lessons': 0, 'patches': 0, 'runs': 0}  watches=2
```

The sprite is left clean at 0/0/0 with both watches intact, so the 13:00 CST
automation tick and the 13 sleep_test see a clean baseline.
