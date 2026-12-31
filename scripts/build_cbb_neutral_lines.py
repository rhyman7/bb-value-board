"""The books' line for every neutral-floor college game on file (N4 part 2, Dec 31, 2026).

    python scripts/build_cbb_neutral_lines.py     # writes data/cbb_neutral_lines.csv.gz, prints the accounting

Why: ESPN's own file puts some neutral-floor spreads on the wrong team (2022-23: 36 of 729 that can be checked),
so the model can't be graded on them. Source: the 11 AM ET snapshots in data/odds. Pinnacle's spread, or the
median of the US books where Pinnacle has none. Matched to the schedule by date and team name, either way
round, since books and ESPN often list a neutral game's teams in opposite order.

Columns: game_id, season, home (the team `spread` belongs to), spread (its expected margin, + = favored), book
("pinnacle" or "us_median"). Seasons 2020-21 to 2025-26: the odds history starts in mid-2020, so 2018-19 and
2019-20 have no book line. Finished seasons, so it is run once; run it again only if data/odds changes.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from cbbmodel import data  # noqa: E402
from experiments.backfill_5m_tests import consensus, read  # noqa: E402
from experiments.opening_lines import match  # noqa: E402

OUT = ROOT / "data" / "cbb_neutral_lines.csv.gz"
SEASONS = range(2021, 2027)


def by_game(x, sched):
    """{game_id: the schedule's home team's expected margin}. x: event_id, home, away, date, spread (Vegas
    sign for x.home: negative = favored)."""
    one = match(x.reset_index(drop=True), sched).dropna(subset=["game_id"]).drop_duplicates("game_id")
    out = dict(zip(one.game_id, -one.spread.astype(float)))
    rest = x[~x.event_id.isin(set(one.event_id))].rename(columns={"home": "away", "away": "home"}).reset_index(drop=True)
    two = match(rest, sched).dropna(subset=["game_id"]).drop_duplicates("game_id")
    for gid, sp in zip(two.game_id, two.spread.astype(float)):
        out.setdefault(gid, sp)
    return out


def last_snapshot(d):
    """One row per event: its last snapshot before tip."""
    d = d.dropna(subset=["spread"]).sort_values(["snap", "event_id"]).groupby("event_id").last().reset_index()
    d["date"] = d.tip.dt.tz_convert("America/New_York").dt.tz_localize(None).dt.normalize()
    return d


def main():
    p = read("cbb_pinnacle_all.csv.gz")
    p = last_snapshot(p[p.book == "pinnacle"].rename(columns={"home_team": "home", "away_team": "away", "home_spread": "spread"}))
    rows, acct = [], []
    for s in SEASONS:
        sched, g = data.schedule(s), data.games(s)
        n = g[g.neutral]
        lo, hi = pd.Timestamp(s - 1, 8, 1), pd.Timestamp(s, 8, 1)
        pin = by_game(p[(p.date >= lo) & (p.date < hi)], sched)
        us = by_game(last_snapshot(consensus(read(f"cbb_{s}.csv.gz"))), sched)
        for r in n.itertuples():
            v, book = (pin[r.game_id], "pinnacle") if r.game_id in pin else (us.get(r.game_id), "us_median")
            if v is not None:
                rows.append((r.game_id, s, r.home, 0.0 + v, book))
        mine = [x for x in rows if x[1] == s]
        late = n[n.date.dt.month.isin([3, 4])]
        have = {x[0] for x in mine}
        acct.append({"season": s, "neutral": len(n), "with_line": len(mine), "pct": round(100 * len(mine) / len(n), 1),
                     "pinnacle": sum(x[4] == "pinnacle" for x in mine), "mar_apr": len(late), "mar_apr_with_line": int(late.game_id.isin(have).sum())})
    pd.DataFrame(rows, columns=["game_id", "season", "home", "spread", "book"]).sort_values(["season", "game_id"]).to_csv(OUT, index=False, compression={"method": "gzip", "mtime": 0})
    print(pd.DataFrame(acct).to_string(index=False))


if __name__ == "__main__":
    main()
