"""Closing lines for NBA games the line log missed (fix C8, Dec 5, 2026; Ryan chose option A2).

The live market ratings (nbamodel/pipeline.live_market) count this season's games with a close and
wait for market.MIN_THIS_SEASON of them. The backtest gets its closes from hoopR's Odds API consensus
closes from opening night; live, hoopR has none until the season ends and the ESPN line log
(docs/lines/nba_lines.csv) only started on Nov 18, 2026, so the live ratings never started. This
fills the gap with the same kind of number the backtest uses: the Odds API consensus (median of US
books) spread and total from a historical snapshot SNAP_BEFORE_MIN minutes before each tip.

One snapshot per distinct tip time: 10 credits x 2 markets = 20 credits each. Only games already
played with no line in the log are fetched. Resumable: games already in the file (with a line or a
"no match" row) are skipped, so a rerun never pays twice. Stops before MAX_CREDITS (env).

    python -m oddsapi.nba_backfill          # appends to docs/lines/nba_lines_backfill.csv
    python -m oddsapi.nba_backfill --plan   # how many games and snapshots, and the credits (free)

Runs only from the by-hand Action "NBA early-season lines backfill" (nba-lines-backfill.yml).
"""
from __future__ import annotations

import argparse
import os
import statistics
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "lines" / "nba_lines_backfill.csv"
COLUMNS = ["game_id", "tip", "snapshot", "close_spread", "close_total", "n_books", "source", "fetched_at"]
SNAP_BEFORE_MIN = 10
PER_SNAPSHOT = 20            # credits: spreads + totals, us region
SOURCE = "odds_api_hist_median_us"
TEAM_NAME = {"LA Clippers": "Los Angeles Clippers"}   # ESPN display name -> the Odds API's


def read() -> pd.DataFrame:
    if not OUT.exists():
        return pd.DataFrame(columns=COLUMNS)
    return pd.read_csv(OUT, dtype={"game_id": str})


def todo(sched: pd.DataFrame, logged_ids: set, done_ids: set, now: datetime) -> pd.DataFrame:
    """Regular-season games already played (tip before now) with no line in the log and not yet
    in the backfill file. `sched` is hoopR's schedule (game_id, date, season_type, team names)."""
    s = sched[sched.season_type == 2].copy()
    s["game_id"] = s.game_id.astype(str)
    s["tip"] = pd.to_datetime(s.date, utc=True)
    s = s[(s.tip < pd.Timestamp(now)) & ~s.game_id.isin(logged_ids) & ~s.game_id.isin(done_ids)]
    s["home_name"] = s.home_display_name.map(lambda n: TEAM_NAME.get(n, n))
    s["away_name"] = s.away_display_name.map(lambda n: TEAM_NAME.get(n, n))
    return s[["game_id", "tip", "home_name", "away_name"]].sort_values("tip")


def consensus(snap: dict, home: str, away: str, tip: pd.Timestamp):
    """(close_spread with + = home favored, close_total, n_books) from one historical snapshot for
    the event matching these teams within 3 hours of tip; None when no event or no book has both."""
    for e in snap.get("data", []):
        if e.get("home_team") != home or e.get("away_team") != away:
            continue
        ct = pd.Timestamp(e["commence_time"])
        if abs((ct - tip).total_seconds()) > 3 * 3600:
            continue
        sp, tot = [], []
        for b in e.get("bookmakers", []):
            hs = t = None
            for m in b.get("markets", []):
                for o in m.get("outcomes", []):
                    if m["key"] == "spreads" and o.get("name") == home:
                        hs = o.get("point")
                    elif m["key"] == "totals" and str(o.get("name", "")).lower() == "over":
                        t = o.get("point")
            if hs is not None and t is not None:
                sp.append(float(hs))
                tot.append(float(t))
        if not sp:
            return None
        # the Odds API gives the home spread with the Vegas sign (negative = home favored)
        return -statistics.median(sp), statistics.median(tot), len(sp)
    return None


def run(plan_only: bool = False, season: int | None = None):
    from nbamodel import data, lines as line_log
    now = datetime.now(timezone.utc)
    season = season or (now.year + 1 if now.month >= 8 else now.year)
    sched = data.schedule(season, refresh=True)
    logged = set(line_log.read("nba").dropna(subset=["close_spread", "close_total"]).game_id)
    games = todo(sched, logged, set(read().game_id), now)
    slots = sorted(games.tip.unique())
    cost = PER_SNAPSHOT * len(slots)
    print(f"season {season}: {len(games)} played games with no line, {len(slots)} tip times, about {cost} credits")
    if plan_only or games.empty:
        return
    from . import client
    cap = int(os.environ.get("MAX_CREDITS", "2700"))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    found = missed = 0
    for tip in slots:
        if client.used_total + PER_SNAPSHOT > cap:
            print(f"stopping: {client.used_total} credits used, cap {cap}")
            break
        at = (pd.Timestamp(tip) - timedelta(minutes=SNAP_BEFORE_MIN)).strftime("%Y-%m-%dT%H:%M:%SZ")
        try:
            snap, _ = client.get(f"/historical/sports/{client.SPORTS['nba']}/odds", regions="us",
                                 markets="spreads,totals", oddsFormat="american", date=at)
        except Exception as ex:
            print("  failed", at, repr(ex))
            continue
        stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
        rows = []
        for x in games[games.tip == tip].itertuples():
            c = consensus(snap, x.home_name, x.away_name, x.tip)
            if c is None:
                missed += 1
                print(f"  no line found: {x.game_id} {x.away_name} @ {x.home_name}")
            else:
                found += 1
            rows.append({"game_id": x.game_id, "tip": x.tip.isoformat(), "snapshot": snap.get("timestamp", at),
                         "close_spread": None if c is None else c[0], "close_total": None if c is None else c[1],
                         "n_books": 0 if c is None else c[2], "source": SOURCE, "fetched_at": stamp})
        # written after each snapshot, so a stop or failure keeps what was paid for
        pd.DataFrame(rows, columns=COLUMNS).to_csv(OUT, mode="a", header=not OUT.exists(), index=False)
    print(f"done: {found} games with a line, {missed} with none; credits used {client.used_total}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--season", type=int)
    a = ap.parse_args()
    run(a.plan, a.season)
    sys.exit(0)
