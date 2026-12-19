"""The Odds API (the-odds-api.com), v4. The key is the ODDS_API_KEY repository secret, so this only
runs from GitHub Actions. Every call prints the credits it used and how many remain.

Costs (from the-odds-api.com/historical-odds-data):
  /sports                         free
  live odds                       markets x regions per call
  live event odds (props)         markets x regions per event
  historical odds (featured)      10 x markets x regions per snapshot
  historical event odds (props)   10 x markets x regions per event
  historical events               1 per call
"""
from __future__ import annotations

import json
import os
import urllib.parse
import urllib.request

BASE = "https://api.the-odds-api.com/v4"
SPORTS = {"nba": "basketball_nba", "cbb": "basketball_ncaab"}
used_total = 0
calls_total = 0
last_remaining = None

# Review item B7 (Dec 18, 2026): one row per script run that called the Odds API, so the account's
# credits can be split by source (fb-value-board's scripts/credit_use.py has the account total).
# Each workflow writes its own monthly file under docs/lines/api_usage/, so two workflows never edit
# the same file (the build commits docs/, the pre-tip loop lists the folder in FILES). Only in GitHub
# Actions: local runs have no key and nothing commits them.
USAGE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs", "lines", "api_usage")


def _log_run():
    if not calls_total or not os.environ.get("GITHUB_ACTIONS"):
        return
    try:
        import datetime as dt
        import re
        import sys
        now = dt.datetime.now(dt.timezone.utc)
        wf = re.sub(r"[^a-z0-9]+", "-", os.environ.get("GITHUB_WORKFLOW", "local").lower()).strip("-") or "local"
        os.makedirs(USAGE_DIR, exist_ok=True)
        path = os.path.join(USAGE_DIR, f"{wf}_{now:%Y-%m}.csv")
        new = not os.path.exists(path)
        script = sys.argv[0] if sys.argv and sys.argv[0] else "python"
        with open(path, "a", newline="") as f:
            if new:
                f.write("time,workflow,run_id,script,calls,credits,remaining\n")
            f.write(",".join(str(x) for x in (
                now.strftime("%Y-%m-%d %H:%M:%S"), wf, os.environ.get("GITHUB_RUN_ID", ""),
                os.path.basename(script).replace(",", " ") or "python", calls_total, used_total,
                "" if last_remaining is None else last_remaining)) + "\n")
    except Exception as e:          # a log must never break a build
        print("credit log not written:", type(e).__name__)


import atexit  # noqa: E402
atexit.register(_log_run)


def get(path, **params):
    """GET with the key; returns (json, headers). Never prints the key."""
    global used_total, calls_total, last_remaining
    key = os.environ.get("ODDS_API_KEY")
    if not key:
        raise RuntimeError("ODDS_API_KEY is not set")
    q = urllib.parse.urlencode({**params, "apiKey": key})
    req = urllib.request.Request(f"{BASE}{path}?{q}", headers={"User-Agent": "bb-value-board"})
    with urllib.request.urlopen(req, timeout=30) as r:
        h = {k.lower(): v for k, v in r.headers.items()}
        body = json.load(r)
    last = int(h.get("x-requests-last", 0) or 0)
    used_total += last
    calls_total += 1
    if h.get("x-requests-remaining") is not None:
        last_remaining = int(float(h["x-requests-remaining"]))
    print(f"  {path} cost {last}, used {h.get('x-requests-used')}, remaining {h.get('x-requests-remaining')}")
    return body, h


def remaining():
    _, h = get("/sports")
    return int(h.get("x-requests-remaining", 0)), int(h.get("x-requests-used", 0))
