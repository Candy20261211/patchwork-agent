# Patchwork

A personal web agent that keeps its own experience on disk and knits every
lesson it learns into a sweater. The longer it works for you, the uglier it
gets. Pure Python stdlib — no dependencies, no API key inside the machine.
Requires Python 3.8 or newer.

## Files on disk

    data/watches.json     what to watch: url, condition, what to tell you
    data/lessons.jsonl    one line per watch run — the experience file
    data/runs.jsonl       the runs table (mode, steps, matched, reported, audit)
    data/snapshots/*.html the page as it was when the lesson was written
    data/sweater.json     yarn state (patches are derived from lessons.jsonl)

## Pages

    /            the sweater wall + last runs + buttons to run the demo watches
    /lessons     lessons.jsonl rendered; each entry shows the raw JSON line
    /runs        the runs table: 5 steps on the first visit, 2 after
    /demo/*      self-built fixture shop pages used by the demo watches
    /knit        deterministic sweater-pattern SVG  ?seed=<any>&w=8..48&h=8..48 (default 24x24)
    /knit.png    900x900 PNG of the same pattern; /knit.json is the grid for the agent
    /knit/list   the 5 pattern ids and 4 palette ids
    /patchwork-src.zip  the app source as a zip (no data/, no caches) — a code link
                         that works without any git host

## Run

    sh setup.sh                      # makes .venv (stdlib only) and seeds watches
    ./.venv/bin/python server.py     # PORT (default 8080), PATCHWORK_DATA (default ./data)
    ./.venv/bin/python tick.py       # automation entry point: run every watch once

    python3 tests/test_smoke.py      # 7 tests: 5 steps -> 2 steps, audit, patches == lessons, source zip
    python3 tests/test_connector.py  # 6 tests: gateway discovery, public-URL routing, fallback
    python3 tests/test_openrouter.py # 9 tests: model-written lesson line, selector pick, fallbacks
    python3 tests/test_knit.py       # 9 tests: /knit determinism, ETag/304, 400s, HEAD, PNG 900x900
    python3 tests/test_partners.py   # 7 tests: day-partner connector states (box/pinecone/workos/deepgram)
    python3 tests/test_partner_call.py # 6 tests: real connector call, no auth header, 401 reported

## Connector call (real request from inside the Sprite)

The gateway identifies the Sprite, so no Authorization header is sent. Two
routes on the running app make one real connector call and keep it as evidence:

    GET /api/connector-find?name=box   -> match, masked gateway_base_url, usage_snippet
    GET /api/connector-call?name=box   -> one real GET (path taken from usage_snippet
                                          first, else a read-only provider default);
                                          returns status, ok, bytes, head

    curl -s https://<sprite>.sprites.app/api/connector-find?name=box
    curl -s https://<sprite>.sprites.app/api/connector-call?name=box

Inside the Sprite the same call is `python3 partner_call.py box` (or
`--find-all`). A 401 or an unattached connector reports `ok:false` — it never
rounds up to success.

    BASE=http://127.0.0.1:8080 OUT=/abs/out node tests/record_demo.mjs
                                     # drives Chromium through the 60s story -> 1280x720 mp4

    BASE=https://your-sprite.sprites.app OUT=/abs/dir node tests/shoot_shots.mjs
                                     # submission stills of the current state (read-only)
                                     # add DEMO=1 to reset + run both watches first (wipes lessons)

## How a watch works

1. Fetch the page. External pages go through the Firecrawl connector
   (`POST {gateway}/v2/scrape`); our own `/demo/*` fixtures are resolved to the
   Sprite's public URL first so they are scraped by the connector too (with a
   loopback fallback if the scrape fails). With no connector attached, plain
   HTTP. Each run records how it was fetched (`via`: firecrawl / direct /
   loopback-fallback) in `runs.jsonl` and on /runs.
2. Look up `lessons.jsonl` by site. A known selector -> read it: 2 steps.
   Unknown site -> try `PRICE_SELECTORS` in order: 1 fetch + one step per try.
3. Check the condition against the extracted price.
4. Audit the price against the same snapshot. In the demo the price is $38 and
   the condition is "under $40" — but the snapshot shows the price sits inside
   a "Sold out" banner. The agent refuses to report it and writes that down.
5. Append one lesson line, one run line, one snapshot. The sweater gains one
   patch because patches are counted from `lessons.jsonl`, not stored anywhere:
   delete a lesson on /lessons and a patch drops off the sweater.

## Knit patterns (15a contract)

`/knit?seed=...` returns an SVG whose pattern and palette are derived from
`SHA-256(seed)` alone — same seed and same w/h give byte-identical output (no
clock, no RNG, no locale). Five patterns (snowflake, reindeer, cat, zigzag,
stripe), four red/green/gold palettes. `w`/`h` (8..48, default 24x24) only change
the grid density, never the pattern or palette. Responses carry `ETag`
(`"knit-<sha256(seed|w|h)[:16]>"`), `X-Knit-Pattern`, `X-Knit-Palette`,
`X-Knit-Wh` and a hit `If-None-Match` gets 304. Missing seed or out-of-range
w/h is a 400 JSON error. Core is `knit/knit.py`, stdlib only.

## Connectors

- Firecrawl: the gateway is found at run time — `PATCHWORK_FIRECRAWL_GATEWAY`
  if set, else `data/connectors.json`, else the app asks the Sprite itself
  (`sprite-env connectors find firecrawl`) and caches the `gateway_base_url`
  in `data/connectors.json`. No credentials are sent by the app; the gateway
  attaches them.
- Deploy writes the Sprite's public URL to `data/public_base.txt`, so the demo
  watches go out through the connector instead of localhost.
- OpenRouter (managed connector): the model line is a dependency, not the
  memory — swap the model, restart, and the lessons are still on disk.
- Default model is `deepseek/deepseek-chat` (override with `PATCHWORK_MODEL`),
  with `mistralai/mistral-small-3.2-24b-instruct` as a one-shot fallback:
  router models like `openrouter/auto` can spend the whole token budget on
  reasoning and return an empty message, which would silently skip the
  model-written lesson.
