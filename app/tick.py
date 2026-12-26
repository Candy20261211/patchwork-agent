#!/usr/bin/env python3
"""Automation entry point: run every watch in watches.json once, then exit.

Wired to a Sprite automation (cron). The machine wakes, does the job with what
it learned yesterday, writes the lesson to disk, goes back to sleep.
"""
from __future__ import annotations

import os
import sys

import agent


def main() -> int:
    base = os.environ.get("PATCHWORK_BASE", "http://127.0.0.1:8080")
    agent.seed_watches(agent.data_dir())
    jobs = agent.load_watches()
    if not jobs:
        print("no watches")
        return 0
    rc = 0
    for job in jobs:
        try:
            r = agent.run_watch(job, base=base)
            run = r["run"]
            print(f"{run['job']}: mode={run['mode']} steps={run['steps']} "
                  f"matched={run['matched']} reported={run['reported']}"
                  + (f" audit={run['audit']}" if run["audit"] else ""))
        except Exception as e:  # noqa: BLE001
            print(f"{job.get('id')}: FAIL {type(e).__name__}: {e}")
            rc = 1
    return rc


if __name__ == "__main__":
    sys.exit(main())
