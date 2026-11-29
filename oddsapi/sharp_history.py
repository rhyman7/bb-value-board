"""Pinnacle's past lines (spreads, totals and moneylines), for the sharp-price tests: is a US book's
line worth betting when it is off Pinnacle's no-vig price? Same 16:00 UTC (11 AM ET) snapshot days as
the US-book pulls in data/odds/plan.json (keys without _n), so the two match game by game.

Cost: 10 credits per market a day, so 30 with all three markets (one bookmaker). Days go in a fixed
random order so a pull cut short by MAX_CREDITS still covers every season. Resumable.

The first pull (Nov 23, 2026, spreads only, NBA 2024-25 and 2025-26, capped at 3,000) is kept as
data/odds/nba_pinnacle.csv.gz. From Nov 29, 2026 (5M plan; Ryan set a 2.5M cap for that month's
backfills) every season in plan.json, both leagues, all three markets, goes to
data/odds/<league>_pinnacle_all.csv.gz.

    LEAGUES=nba,cbb MARKETS=spreads,totals,h2h MAX_CREDITS=70000 python -m oddsapi.sharp_history
"""
from __future__ import annotations

import csv
import gzip
import json
import os
import random

from . import client
from .history import COLS_ML, DIR, rows_from


def days(league):
    plan = json.loads((DIR / "plan.json").read_text())
    out = sorted({d for k, v in plan.items() if k.startswith(league + "_") and not k.endswith("_n") for d in v})
    random.Random(11).shuffle(out)
    return out


def run():
    cap = int(os.environ["MAX_CREDITS"])
    markets = os.environ.get("MARKETS", "spreads,totals,h2h")
    per = 10 * len(markets.split(","))
    for league in os.environ.get("LEAGUES", "nba").split(","):
        path = DIR / f"{league}_pinnacle_all.csv.gz"
        done = set()
        if path.exists():
            with gzip.open(path, "rt", newline="") as f:
                done = {r["snapshot_day"] for r in csv.DictReader(f)}
        new = not path.exists()
        tried = found = 0
        with gzip.open(path, "at", newline="") as f:
            w = csv.DictWriter(f, fieldnames=["snapshot_day"] + COLS_ML)
            if new:
                w.writeheader()
            for d in days(league):
                if d in done:
                    continue
                if client.used_total + per > cap:
                    print(f"stopping: {client.used_total} credits used, cap {cap}")
                    return
                try:
                    snap, _ = client.get(f"/historical/sports/{client.SPORTS[league]}/odds", bookmakers="pinnacle",
                                         markets=markets, oddsFormat="american", date=f"{d}T16:00:00Z")
                except Exception as ex:
                    print("  failed", league, d, repr(ex))
                    continue
                rows = rows_from(snap)
                tried += 1
                found += bool(rows)
                for r in rows or [{}]:
                    w.writerow({"snapshot_day": d, **r})
                f.flush()
                if tried == 5 and not found:
                    print(f"no Pinnacle {league} lines in the first 5 days; skipping {league}")
                    break
        print(f"{league}: days with Pinnacle lines {found} of {tried}; credits used so far {client.used_total}")


if __name__ == "__main__":
    run()
    print("total credits used:", client.used_total, "remaining:", client.remaining()[0])
