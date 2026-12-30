# Patchwork

A personal web agent that lives on a Sprite, watches pages for you, and knits
every lesson it learns into a sweater. The longer it works for you, the uglier
the sweater gets.

Hack-mas 2026 submission (Ugliest Sweater track). Team: Lynx Team.

## What it is

Patchwork is not a chat bot and not a cron shim around an LLM prompt. It is a
small always-on agent whose whole memory is a file on disk:

    data/lessons.jsonl   one line per watch run - the experience file
    data/runs.jsonl      the runs table (steps, matched, reported, audit, via)
    data/snapshots/      the page as it was when the lesson was written
    data/sweater.json    yarn state; patches are derived from lessons.jsonl

You give it a watch: a URL, a condition ("under $40"), and what to tell you.
On the first visit to an unknown site the agent has to explore - it tries its
selectors one by one and pays for every wrong guess (5 steps). It writes the
winner down as a lesson. On the next run it reads the lesson and goes straight
there (2 steps).

The sweater is the memory made visible: every lesson line is one knitted
patch. Delete a lesson on `/lessons` and a patch drops off the sweater - the
patches are counted from the experience file, not stored anywhere separate.

## A self-audit that says no

Experience is not the same as trust. In the demo watch the page says $38 and
the condition is "under $40" - but the same snapshot shows the price sitting
inside a "Sold out" banner. Patchwork refuses to report it, logs the refusal
in the audit column, and takes that lesson too. An agent that only reports
good news is a liar; one that records its own "don't do that again" is a
colleague.

## Why this has to be a Sprite

- It runs without anyone watching. A `tick` automation wakes the Sprite, runs
  every watch once, and lets it sleep again. No laptop open, no supervisor.
- Its memory is a real file on the Sprite's disk. The sweater survives sleep,
  restart and redeploy of the server process, because nothing is kept in RAM.
- Connectors are called through Fly's gateway: the provider credential lives
  with the platform, never inside the Sprite or this repo. The watch loop can
  fetch pages through a Firecrawl connector when one is attached
  (`POST {gateway}/v2/scrape`), and the Pinecone connector is called through
  the same gateway — a read-only index listing is the first call, and its
  exact HTTP status and reply (200 or 401, recorded as-is) are in
  `evidence/03`; every call is recorded (`via` field in
  `runs.jsonl`, the connector name on `/runs` and `/api/connectors`). With no
  connector attached, fetching falls back to a direct GET and that is recorded
  too.

## Repo layout

    app/            the agent - pure Python stdlib, no dependencies
      agent.py      the watch loop: fetch, recall, audit, write lesson
      server.py     HTTP: /  /lessons  /runs  /demo/*  /knit  /knit.png  /knit.json
                    /knit/list  /patchwork-src.zip
      tick.py       automation entry point: run every watch once
      knit/         deterministic pattern generator (15a contract, SHA-256 only)
      setup.sh      makes .venv and seeds the demo watches
      tests/        smoke, knit, connector, openrouter, partners, browser UI,
                    demo recording, submission stills
      demo/         self-built fixture shop pages used by the demo watches
    evidence/       run records: connector call, first commit, git log, rules
                    and rule checks

## Run it

Needs Python 3.8 or newer, stdlib only. (`python3` 3.6 fails on
`from __future__ import annotations`.) If your default `python3` is older,
make the venv with a newer interpreter first and setup.sh reuses it:

    python3.11 -m venv app/.venv

    cd app
    sh setup.sh                        # .venv (stdlib only) + seeds data/watches.json
    PORT=8080 ./.venv/bin/python server.py
    ./.venv/bin/python tick.py         # run every watch once (what the automation calls)

Tests (as run on the submission tree, Python 3.11 and 3.14):

    python3 tests/test_smoke.py        # 7 checks: 5 steps -> 2 steps, audit, patches == lessons
    python3 tests/test_knit.py         # 9 checks: /knit determinism, ETag/304, 400s, HEAD, PNG
    python3 tests/test_connector.py    # 6 checks: gateway discovery, public-URL routing, fallback
    python3 tests/test_openrouter.py   # 9 checks: model-written lesson line, selector pick, fallback
    python3 tests/test_partners.py     # 7 checks: partner connector paths
    node tests/test_ui_browser.mjs     # browser UI pass (needs a running server)

Local run instructions, the watch algorithm and the knit pattern contract are
in `app/README.md`.

## Evidence

    evidence/04a-first-commit.txt      the first commit of this repo, date and hash
    evidence/04b-git-log.txt           full commit history at submission time
    evidence/03/03-connector-call-20261227.log   connector call record (from the live run:
                                       name, gateway path, HTTP status, reply)
    evidence/08-deadlines.md           deadline conversion
    evidence/10-tos-check.md           terms check
    evidence/11-region-check.md        region check
    evidence/12-award-notice.md        prize timeline

Every commit in this repo was made after 12/26 16:00 Beijing (00:00 PST, the
Hack-mas start); the first commit above is the proof.

## Model layer

The agent needs no model to work: selector choice, audit and lesson writing all
have built-in heuristics. When a model endpoint is reachable through the
Sprite's gateway the agent asks it to pick the selector and phrase the lesson
sentence; if the call fails it falls back to the heuristics and records that.
The same code path is tested against a local shim and against the live
endpoint (`tests/test_openrouter.py`, `tests/test_live_openrouter.py`).
