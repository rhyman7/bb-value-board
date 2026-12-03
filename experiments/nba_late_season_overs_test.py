"""Pre-set test: NBA overs in the final 14 days of the regular season (plan written Dec 3, 2026,
before any 2026-27 window game; Project doc `claude/plan-nba-late-season-overs-test-2026-12-03.md`).

Committed before the 2026-27 window opens. The rule below is copied from the plan and is not to be
changed after the window starts.

Holdout: the 2026-27 regular season (`--season 2027`), graded once, the day after it ends.
Tuning (already seen, reported only): 2020-21 to 2025-26 (`--tuning`). This script gives
379-291 (56.6%), +7.9% +/- 3.7% at the 11 AM price; the plan's 380-290, +8.2% differs by one game
(DET at PHI, Apr 9 2024, listed on two snapshot days: the plan's count used the day-before total
219.5, this script the game-day 223.0, following `oddsapi.snapshots.last_day_per_event`). Every
other season matches the plan exactly. The rule is unchanged.

Window: every regular-season game whose Eastern-time date falls in the 14 calendar days ending on
the last scheduled regular-season date (from hoopR's schedule; play-in and playoffs excluded).
Bet: the over in every window game, at the lower of the DraftKings and FanDuel totals in the 11 AM
ET snapshot (`data/odds/nba_<season>.csv.gz`, each event's last snapshot day). If the totals match,
the better over price. Games with no DK or FD total are excluded (count reported); pushes excluded.

Measures: (1) ROI at the 11 AM price, flat 1 unit; (2) over win rate; (3) the window against the
rest of the same season, graded the same way.

Rule (set before the run):
  PASS if all three hold: ROI >= 1 standard error above 0; over win rate > 52.38%; both ROI and
       win rate better than the rest of the season. A board tag may then be proposed to Ryan as
       provisional, rechecked in 2027-28.
  TRADE-OFF (for Ryan) if ROI > 0 but under 1 SE, or the window beats break-even but not the rest
       of the season. Recommendation: grade 2027-28 too and judge the two unseen seasons pooled.
  FAIL if ROI <= 0. Dropped, reported as not kept.

Reported, not used for the decision: the same games at hoopR's closing total at -110 and the move
from the 11 AM line to the close; days 1-7 against 8-14 before the end; favourites of 10+ points.

Research only: nothing here changes a board, the model or a scheduled task.
"""
from __future__ import annotations

import argparse
import gzip
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from experiments.opening_lines import NBA_ALIAS, match  # noqa: E402
from oddsapi.snapshots import last_day_per_event  # noqa: E402

ODDS = ROOT / "data" / "odds"
BOOKS = ("draftkings", "fanduel")
WINDOW_DAYS = 14


def dec(american):
    a = np.asarray(american, dtype=float)
    return np.where(a > 0, 1 + a / 100, 1 + 100 / np.abs(a))


def over_prices(season: int) -> pd.DataFrame:
    """One row per event: the lower DK/FD total and the best over price at that total."""
    with gzip.open(ODDS / f"nba_{season}.csv.gz", "rt") as f:
        d = pd.read_csv(f)
    d = d.dropna(subset=["event_id", "total", "over_price"])
    d = last_day_per_event(d)
    d = d[d.book.isin(BOOKS)].copy()
    # one quote per book: its latest snapshot on that day
    d["snap"] = pd.to_datetime(d.snapshot, utc=True)
    d = d.sort_values("snap").groupby(["event_id", "book"]).tail(1)
    d["over_dec"] = dec(d.over_price)
    rows = []
    for ev, g in d.groupby("event_id"):
        t = g.total.min()
        gg = g[g.total == t]
        best = gg.loc[gg.over_dec.idxmax()]
        rows.append({"event_id": ev, "home": best.home_team, "away": best.away_team,
                     "tip": best.commence_time, "total_11am": t, "over_dec": best.over_dec,
                     "book": best.book, "n_books": g.book.nunique()})
    o = pd.DataFrame(rows)
    o["tip"] = pd.to_datetime(o.tip, utc=True)
    o["date"] = o.tip.dt.tz_convert("America/New_York").dt.tz_localize(None).dt.normalize()
    return o


def last_regular_date(sched: pd.DataFrame) -> pd.Timestamp:
    s = sched[sched.season_type == 2]
    d = pd.to_datetime(s.date, utc=True).dt.tz_convert("America/New_York").dt.tz_localize(None).dt.normalize()
    return d.max()


def summarise(x: pd.DataFrame) -> dict:
    x = x[x.res != 0]
    n = len(x)
    if not n:
        return {"n": 0}
    win = (x.res > 0)
    pnl = np.where(win, x.over_dec - 1, -1.0)
    return {"n": n, "w": int(win.sum()), "l": int((~win).sum()), "win": win.mean(),
            "roi": pnl.mean(), "roi_se": pnl.std(ddof=1) / np.sqrt(n)}


def season_frame(season: int, last_date: str | None = None) -> tuple[pd.DataFrame, pd.Timestamp, int]:
    from nbamodel import data
    sched = data.schedule(season)
    end = pd.Timestamp(last_date) if last_date else last_regular_date(sched)
    o = over_prices(season)
    m = match(o.rename(columns={"home": "home", "away": "away"}), sched, NBA_ALIAS).dropna(subset=["game_id"])
    g = data.games(season)[["game_id", "total", "margin"]]
    x = m.merge(g, on="game_id")            # regular-season games only (play-in/playoffs drop here)
    x = x[x.date <= end].copy()
    x["days_left"] = (end - x.date).dt.days
    x["window"] = x.days_left < WINDOW_DAYS
    x["res"] = np.sign(x.total - x.total_11am)
    cl = data.closing_lines()
    x = x.merge(cl, on="game_id", how="left")
    # games in the window with no DK/FD total in the snapshot
    s = sched[sched.season_type == 2].copy()
    s["date"] = pd.to_datetime(s.date, utc=True).dt.tz_convert("America/New_York").dt.tz_localize(None).dt.normalize()
    sched_window = int(((end - s.date).dt.days.between(0, WINDOW_DAYS - 1)).sum())
    missing = sched_window - int(x.window.sum())
    x["season"] = season
    return x, end, missing


def fmt(s: dict) -> str:
    if not s.get("n"):
        return "no games"
    return (f"{s['w']}-{s['l']} ({s['win']:.1%}), ROI {s['roi']:+.1%} +/- {s['roi_se']:.1%} (n={s['n']})")


def close_line(x: pd.DataFrame) -> str:
    y = x.dropna(subset=["close_total"])
    r = np.sign(y.total - y.close_total)
    w, l = int((r > 0).sum()), int((r < 0).sum())
    clv = (y.close_total - y.total_11am).mean()
    return f"at the close, -110: {w}-{l} ({w / max(w + l, 1):.1%}); close minus 11 AM total {clv:+.2f} pts"


def decide(win: dict, rest: dict) -> str:
    if not win.get("n"):
        return "NO GAMES"
    if win["roi"] <= 0:
        return "FAIL: ROI at or below 0. Not kept."
    better = win["roi"] > rest.get("roi", -np.inf) and win["win"] > rest.get("win", -np.inf)
    if win["roi"] >= win["roi_se"] and win["win"] > 0.5238 and better:
        return "PASS: propose a provisional board tag to Ryan; recheck in 2027-28."
    return "TRADE-OFF for Ryan: grade 2027-28 too and judge the two unseen seasons pooled."


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--season", type=int, default=2027, help="season by its end year (default 2027 = 2026-27)")
    ap.add_argument("--last-date", default=None, help="last regular-season date (YYYY-MM-DD); default from hoopR's schedule")
    ap.add_argument("--tuning", action="store_true", help="report the already-seen seasons 2021-2026 instead")
    a = ap.parse_args(argv)
    seasons = range(2021, 2027) if a.tuning else [a.season]
    frames = []
    for s in seasons:
        x, end, missing = season_frame(s, None if a.tuning else a.last_date)
        frames.append(x)
        w, r = x[x.window], x[~x.window]
        print(f"{s - 1}-{str(s)[2:]}: last regular-season date {end.date()}; window {fmt(summarise(w))}; "
              f"rest {fmt(summarise(r))}; window games with no DK/FD total: {missing}")
    X = pd.concat(frames, ignore_index=True)
    W, Rr = X[X.window], X[~X.window]
    sw, sr = summarise(W), summarise(Rr)
    print("\nWindow:", fmt(sw))
    print("Rest of season:", fmt(sr))
    print("Reported only:", close_line(W))
    print("  days 1-7 before the end:", fmt(summarise(W[W.days_left < 7])),
          "| days 8-14:", fmt(summarise(W[W.days_left >= 7])))
    fav = W[W.close_spread.abs() >= 10] if "close_spread" in W else W.iloc[0:0]
    print("  favourite of 10+ (close):", fmt(summarise(fav)))
    if not a.tuning:
        print("\nDecision:", decide(sw, sr))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
