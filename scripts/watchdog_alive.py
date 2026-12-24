"""Start the Watchdog if it has died (second review F17, Dec 23, 2026).

    python scripts/watchdog_alive.py

Each Watchdog run starts the next one, so when one dies (a lost GitHub runner on Dec 12 and 23, a refused
request on Dec 20 and 23, 2026) nothing starts the next, and its backup cron fires hours late: 13.8, 1.3 and
4.1 hours down. The workflows that run anyway call this at the end: a healthy chain always has one run queued
or running, so no such run means it is dead. It never fails the workflow that calls it. The same file in
rhyman7/fb-value-board and rhyman7/bb-value-board, so change both together.

Needs GH_TOKEN (actions: write) and GITHUB_REPOSITORY. CHAIN is the repository variable WATCHDOG_CHAIN: "off"
leaves it stopped. Out of season (SEASON, the months in watchdog.yml's own cron) it does nothing.
"""
from __future__ import annotations

import json
import os
import time
import urllib.request
from datetime import datetime, timezone

ACTIVE = ("queued", "in_progress", "waiting", "pending", "requested")
SEASON = {"fb-value-board": {8, 9, 10, 11, 12, 1, 2}, "bb-value-board": {10, 11, 12, 1, 2, 3, 4, 5, 6}}


def _api(path: str, method: str = "GET", body: dict | None = None):
    req = urllib.request.Request(
        f"https://api.github.com/repos/{os.environ['GITHUB_REPOSITORY']}/actions/workflows/watchdog.yml/{path}", method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Authorization": f"Bearer {os.environ['GH_TOKEN']}", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        raw = r.read()
    return json.loads(raw) if raw else None


def needed(runs: list[dict], month: int, repo: str, chain: str = "") -> tuple[bool, str]:
    if chain == "off":
        return False, "WATCHDOG_CHAIN is off"
    if month not in SEASON.get(repo.split("/")[-1], range(1, 13)):
        return False, "out of season"
    live = [r for r in runs if r.get("status") in ACTIVE]
    if live:
        return False, f"run {live[0]['id']} is {live[0]['status']}"
    return True, "no Watchdog run is queued or running"


def main(tries: int = 4, wait: int = 20) -> int:
    for i in range(1, tries + 1):                 # each try looks again, so a request that worked despite an error isn't sent twice
        try:
            runs = _api("runs?per_page=20")["workflow_runs"]
            start, why = needed(runs, datetime.now(timezone.utc).month, os.environ["GITHUB_REPOSITORY"], os.environ.get("CHAIN", ""))
            if not start:
                print(f"Watchdog: fine ({why}).")
                return 0
            _api("dispatches", "POST", {"ref": "main"})
            print(f"Watchdog: started again ({why}).")
            return 0
        except Exception as e:  # noqa: BLE001
            print(f"Watchdog: try {i} of {tries} failed ({type(e).__name__}: {str(e)[:120]}).")
            if i < tries:
                time.sleep(wait * i)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
