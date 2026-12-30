"""Past spreads and totals from the Odds API, one snapshot per game day at 16:00 UTC (11 AM ET in
winter), for the seasons in data/odds/plan.json. Keys ending in _n are a second, night-before snapshot (02:00 UTC). A snapshot holds every upcoming game with each US
book's line at that moment, so a game's earliest snapshot is our stand-in for its opener (at most a
day before tip). Cost: 10 credits per market per snapshot, so 20 a day for spreads and totals.

Resumable: days already in the CSV are skipped. Stops before MAX_CREDITS (env, default 13000).

    python -m oddsapi.history                 # writes data/odds/<league>_<season>.csv.gz
    KEYS=nba_2027 python -m oddsapi.history   # only that season (F32, Dec 30, 2026: every calendar day
                                              # of the 2026-27 regular season, about 3,500 credits)

A day whose snapshot time is still to come is skipped, so a run before the season ends never saves a
wrong day; a later run carries on.
"""
from __future__ import annotations

import csv
import gzip
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import client

DIR = Path(__file__).resolve().parent.parent / "data" / "odds"
COLS = ["snapshot", "event_id", "commence_time", "home_team", "away_team", "book", "last_update",
        "home_spread", "home_spread_price", "away_spread_price", "total", "over_price", "under_price"]
COLS_ML = COLS + ["home_ml", "away_ml"]     # files that also ask for h2h (oddsapi/sharp_history.py)


def snap_time(key):
    """Plan keys ending in _n are the night-before snapshot: 02:00 UTC on the game day (9 PM ET the
    evening before in winter), the nearest stand-in for the opener. Others are 16:00 UTC (11 AM ET)."""
    return "02:00:00Z" if key.endswith("_n") else "16:00:00Z"


def due(day, key, now=None):
    """Whether the day's snapshot time has passed. Asked early, the API answers with the latest prices."""
    return datetime.fromisoformat(f"{day}T{snap_time(key)}".replace("Z", "+00:00")) <= (now or datetime.now(timezone.utc))


def chosen(plan, asked):
    """The plan's seasons named in KEYS (comma separated), or all of them when it is blank."""
    want = [k.strip() for k in (asked or "").split(",") if k.strip()]
    bad = [k for k in want if k not in plan]
    if bad:
        raise SystemExit(f"not in data/odds/plan.json: {', '.join(bad)}")
    return {k: v for k, v in plan.items() if not want or k in want}


def rows_from(snap, hours=40):
    """One row per game and book; only games tipping within `hours` of the snapshot (later games show
    up again in the next days' snapshots, and this keeps the files small)."""
    out = []
    ts = snap.get("timestamp")
    t0 = datetime.fromisoformat(ts.replace("Z", "+00:00")) if ts and ts != "t" else None
    for e in snap.get("data", []):
        if t0 is not None:
            tip = datetime.fromisoformat(e["commence_time"].replace("Z", "+00:00"))
            if tip < t0 or tip > t0 + timedelta(hours=hours):
                continue
        for b in e.get("bookmakers", []):
            r = {"snapshot": ts, "event_id": e["id"], "commence_time": e["commence_time"], "home_team": e["home_team"],
                 "away_team": e["away_team"], "book": b["key"], "last_update": b.get("last_update")}
            for m in b.get("markets", []):
                if m["key"] == "spreads":
                    for o in m["outcomes"]:
                        if o["name"] == e["home_team"]:
                            r["home_spread"], r["home_spread_price"] = o.get("point"), o.get("price")
                        elif o["name"] == e["away_team"]:
                            r["away_spread_price"] = o.get("price")
                elif m["key"] == "h2h":
                    for o in m["outcomes"]:
                        if o["name"] == e["home_team"]:
                            r["home_ml"] = o.get("price")
                        elif o["name"] == e["away_team"]:
                            r["away_ml"] = o.get("price")
                elif m["key"] == "totals":
                    for o in m["outcomes"]:
                        if o["name"].lower() == "over":
                            r["total"], r["over_price"] = o.get("point"), o.get("price")
                        elif o["name"].lower() == "under":
                            r["under_price"] = o.get("price")
            out.append(r)
    return out


def run():
    cap = int(os.environ.get("MAX_CREDITS", "13000"))
    plan = chosen(json.loads((DIR / "plan.json").read_text()), os.environ.get("KEYS"))
    # MARKETS=h2h (Nov 29, 2026): US-book moneylines at the 11 AM snapshot only, into <key>_ml.csv.gz,
    # 10 credits a day. The default (spreads,totals) writes the files the backtests read, as before.
    markets = os.environ.get("MARKETS", "spreads,totals")
    ml = markets == "h2h"
    cols, per = (COLS_ML, 10) if ml else (COLS, 20)
    for key, days in plan.items():
        if ml and key.endswith("_n"):
            continue
        sport = client.SPORTS[key.split("_")[0]]
        path = DIR / f"{key}{'_ml' if ml else ''}.csv.gz"
        done = set()
        if path.exists():
            with gzip.open(path, "rt", newline="") as f:
                done = {r["snapshot_day"] for r in csv.DictReader(f)}
        new = not path.exists()
        with gzip.open(path, "at", newline="") as f:
            w = csv.DictWriter(f, fieldnames=["snapshot_day"] + cols, extrasaction="ignore")
            if new:
                w.writeheader()
            for d in days:
                if d in done or not due(d, key):
                    continue
                if client.used_total + per > cap:
                    print(f"stopping: {client.used_total} credits used, cap {cap}")
                    return
                try:
                    snap, _ = client.get(f"/historical/sports/{sport}/odds", regions="us", markets=markets,
                                         oddsFormat="american", date=f"{d}T{snap_time(key)}")
                except Exception as ex:
                    print("  failed", key, d, repr(ex))
                    continue
                rows = rows_from(snap)
                for r in rows:
                    w.writerow({"snapshot_day": d, **r})
                if not rows:
                    w.writerow({"snapshot_day": d})      # marks the day as fetched, so a rerun doesn't pay again
                f.flush()
        print(key, "done; credits used so far", client.used_total)


if __name__ == "__main__":
    run()
    print("total credits used:", client.used_total, "remaining:", client.remaining()[0])
