"""College matchup grades: the NBA method (nbamodel/matchup.py) on Division I box scores.

How today's defence treats each regular (18+ projected minutes) in points, rebounds, assists and
threes, as a % against his own normal and in SD. The grade is built exactly as the NBA's (position,
role, his history against them, pace), with three differences:
  - two position groups, guards and forwards/centers: college box scores list few centers;
  - only games between two Division I teams, regular season and postseason;
  - display only: the grade is never in the college projections (no pre-set test for college).
No shot zones or play types (NBA only). Ryan approved the mockup "MOCKUP · College matchup grades"
on Dec 16, 2026 (Unfinished audit tracker item U9).

    python -m cbbmodel.matchup [YYYY-MM-DD]     # writes docs/cbb/matchups.json for that day's games
"""
from __future__ import annotations

import json
from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd

from nbamodel import matchup as M, players as P

from . import data, players as CP

OUT = CP.DOCS / "matchups.json"
ET = ZoneInfo("America/New_York")


def kit(teams=None):
    L = CP.CBB
    return M.Kit(box=L.box, team_min=L.team_min, cache=data.CACHE, team_box=data.team_box,
                 state_today=lambda season: P.state_today(season, refresh=False, lg=L),
                 tonight=lambda st, games, out_ids, abbr: P.tonight(st, games, out_ids, abbr, lg=L),
                 season_types=(2, 3), pos_group=lambda x: "G" if x in ("G", "PG", "SG") else "F",
                 apply={}, out=OUT, nba_extras=False, teams=teams)


def colors(sched, keep):
    """Team colours from the schedule (hoopR): {abbreviation: [primary, secondary]} for the teams shown."""
    out = {}
    for side in ("home", "away"):
        for r in sched[[f"{side}_abbreviation", f"{side}_color", f"{side}_alternate_color"]].itertuples(index=False):
            a, c, c2 = r
            if a in keep and isinstance(c, str) and c:
                out[a] = ["#" + c.lstrip("#"), "#" + (c2 if isinstance(c2, str) and c2 else "ffffff").lstrip("#")]
    return out


def write(season, games, out_ids, abbr, today, sched, d1, st=None, proj=None):
    """games: today's [(game_id, home_id, away_id)] between Division I teams. Display only."""
    feed = M.build(season, games, out_ids, abbr, today, kit=kit({int(t) for t in d1}), st=st, proj=proj)
    shown = {p["team"] for p in feed["players"]} | {p["opp"] for p in feed["players"]}
    feed["defence"] = {k: v for k, v in feed["defence"].items() if k in shown}    # n_teams keeps the full count
    feed["colors"] = colors(sched, shown)
    feed["injuries"] = "regulars who sat their last 2 games, plus ESPN's Out and Doubtful list"
    feed["note"] = "Display only: never in the college projections. Not tested for college."
    for p in feed["players"]:            # the page draws rungs well inside 45
        for s in p["stats"].values():
            s["dist"] = s["dist"][:45]
    OUT.write_text(json.dumps(feed, separators=(",", ":"), allow_nan=False))
    return feed


def main(day=None):
    today = day or datetime.now(ET).date().isoformat()
    season = int(today[:4]) + 1 if int(today[5:7]) >= 8 else int(today[:4])
    sched = data.schedule(season)
    d1 = data.division_one(sched)
    s = sched[sched.home_id.astype(int).isin(d1) & sched.away_id.astype(int).isin(d1)].copy()
    s["day"] = pd.to_datetime(s.date, utc=True).dt.tz_convert(ET).dt.date.astype(str)
    s = s[s.day == today]
    abbr = {}
    for r in sched.itertuples():
        abbr[int(r.home_id)] = r.home_abbreviation
        abbr[int(r.away_id)] = r.away_abbreviation
    games = [(str(r.game_id), int(r.home_id), int(r.away_id)) for r in s.itertuples()]
    st = P.state_today(season, refresh=False, lg=CP.CBB)
    out_ids = set()
    for _, h, a in games:
        out_ids |= P.inferred_out(st, h) | P.inferred_out(st, a)
    feed = write(season, games, out_ids, abbr, today, sched, d1, st=st)
    print(f"{len(feed['players'])} players, {len(feed['cards'])} cards -> {OUT}")


if __name__ == "__main__":
    import sys
    main(sys.argv[1] if len(sys.argv) > 1 else None)
