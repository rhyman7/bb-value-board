"""Prop lines from the pre-tip loop, for games the board build missed (fix C4, Dec 4, 2026).

The board build reads prop lines for every game inside the six hours before its tip
(oddsapi.props.due). When builds ran late, games tipped with no line read: Nov 30 (0 of 7 games)
and Dec 1 (0 of 8), and on Dec 2 the two 7 PM games, because the evening build ran at 7:08 PM. The
pre-tip loop runs every 30 minutes, so each run reads props itself for any game tipping within its
window (pretip.WINDOW_HOURS) that has no prop line in today's player log:

- the same call as the build (oddsapi.props.today_props: about 6 credits a game, plus 4 for Kalshi);
- at most one read per game per RETRY (books that have posted nothing are not asked every run),
  each read recorded in docs/lines/nba_props_reads.csv;
- the lines go on the feed's player rows (the cards), into docs/players/nba_log.csv and, for the
  first half, docs/lines/nba_soft.csv;
- prop picks are made as the build makes them, unless the injury list for either team has changed
  since the build made the player projections (Ryan's choice A, Dec 4, 2026): fresh lines against
  projections that predate the news would show edges that aren't there. Those games get their
  lines logged and no picks ("held" in the reads log).

Games that already have lines are not read again: this is not a closing read (the closing price of
each pick is read by nbamodel/prop_close.py, fix B6). scripts/props_backstop.py still runs after
this and starts a build only if a game near tip is still without lines.
"""
from __future__ import annotations

import copy
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
READS = ROOT / "docs" / "lines" / "nba_props_reads.csv"
READ_COLS = ["fetched_at", "date", "game_id", "minutes_to_tip", "players_with_lines", "picks", "held"]
RETRY = timedelta(minutes=60)
LINES = ("line_points", "line_rebounds", "line_assists", "line_threes")


def logged_games(log_path: Path, day: str) -> set[str]:
    """Game ids with at least one prop line in the player log on `day`."""
    if not log_path.exists():
        return set()
    lg = pd.read_csv(log_path, dtype={"game_id": str})
    lg = lg[lg.date == day]
    cols = [c for c in LINES if c in lg.columns]
    if lg.empty or not cols:
        return set()
    return set(lg[lg[cols].notna().any(axis=1)].game_id)


def recent_reads(now: datetime, path: Path = READS) -> set[str]:
    """Game ids read inside the last RETRY."""
    if not path.exists():
        return set()
    r = pd.read_csv(path, dtype={"game_id": str})
    if r.empty:
        return set()
    t = pd.to_datetime(r.fetched_at, utc=True)
    return set(r[t > pd.Timestamp(now.astimezone(timezone.utc) - RETRY)].game_id)


def to_read(game_ids, logged: set[str], recent: set[str]) -> list[str]:
    return [str(g) for g in game_ids if str(g) not in logged and str(g) not in recent]


def news_since_build(build_ids, now_ids, last_team: dict, team_ids) -> str | None:
    """Why picks are held for a game, or None. build_ids: the injury list the build's player
    projections used (feed['outIds']); now_ids: the list read now. A change counts when the player
    added or dropped last played for one of the game's teams."""
    if now_ids is None:
        return "injury report not read"
    if build_ids is None:
        return "build's injury list not in the feed"
    changed = {str(a) for a in set(map(str, build_ids)) ^ set(map(str, now_ids))}
    teams = {int(t) for t in team_ids}
    hit = sorted(a for a in changed if last_team.get(a) in teams)
    return f"injury list changed since the build ({len(hit)} player{'s' if len(hit) != 1 else ''})" if hit else None


def _last_team(season) -> dict:
    from . import availability
    pb = availability.player_box(season, refresh=False)
    pb = pb[pb.minutes > 0].sort_values("date")
    return {str(a): int(t) for a, t in pb.groupby("athlete_id").team_id.last().items()}


def _append_reads(rows):
    if not rows:
        return
    READS.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows, columns=READ_COLS).to_csv(READS, mode="a", header=not READS.exists(), index=False)


def run(now: datetime, soon: pd.DataFrame, feed_path: Path, inj, season: int) -> int:
    """soon: the pre-tip run's games (schedule rows in its window that are on the board). Returns
    the number of games read."""
    if not os.environ.get("ODDS_API_KEY"):
        return 0
    from oddsapi import props as oprops
    from . import players, proppicks, soft
    from .pipeline import TEAM_NAME
    today = now.date()
    day = today.isoformat()
    need = to_read(soon.game_id.astype(str), logged_games(players.NBA.log_file, day), recent_reads(now))
    if not need:
        print("pre-tip props: every game in the window has prop lines (or was read inside the hour)")
        return 0
    feed = json.loads(feed_path.read_text())
    by_id = {str(g["id"]): g for g in feed.get("games", [])}
    sched = {str(x.game_id): x for x in soon.itertuples()}
    teams = {g: (TEAM_NAME.get(sched[g].home_display_name, sched[g].home_display_name),
                 TEAM_NAME.get(sched[g].away_display_name, sched[g].away_display_name)) for g in need}
    props = oprops.today_props(teams, day)
    sub = {g: copy.deepcopy(by_id[g]["players"]) for g in need if (by_id.get(g) or {}).get("players")}
    oprops.attach(sub, props)
    with_lines = {g: sum(1 for sd in ("home", "away") for r in e.get(sd, []) if r.get("props")) for g, e in sub.items()}
    got = [g for g, n in with_lines.items() if n]
    if got:
        for g in got:                               # the cards: lines on the feed's player rows
            by_id[g]["players"] = sub[g]
        feed_path.write_text(json.dumps(feed, indent=1, allow_nan=False))
        players.log(today, {g: sub[g] for g in got})
        hl = {g: v for g, v in oprops.GAME_LINES.items() if g in got and v}
        if hl:
            soft.log(today, [by_id[g] for g in got], hl)
    # picks, unless the news has moved since the build's player projections
    held = {}
    if got:
        try:
            last_team = _last_team(season)
        except Exception as e:
            print("pre-tip props: player teams not read:", repr(e))
            last_team = None
        now_ids = None if not inj else [str(a) for a in inj]
        for g in got:
            x = sched[g]
            held[g] = ("player teams not read" if last_team is None else
                       news_since_build(feed.get("outIds"), now_ids, last_team, (x.home_id, x.away_id)))
    n_picks = {}
    allowed = {g: sub[g] for g in got if not held.get(g)}
    if allowed:
        try:
            from . import prop_close
            frozen = prop_close.frozen_games(day, {g: sched[g].et for g in allowed}, now)
            rows = [r for r in proppicks.picks(today, allowed) if str(r["game_id"]) not in frozen]
            proppicks.log(today, rows, set(allowed), frozen)
            for r in rows:
                n_picks[r["game_id"]] = n_picks.get(r["game_id"], 0) + 1
            lp = pd.read_csv(proppicks.LOG, dtype={"game_id": str})
            tonight = lp[lp.date == day].sort_values("edge", ascending=False).to_dict("records")
            proppicks.grade(season, today, tonight)
        except Exception as e:
            print("pre-tip props: picks failed:", repr(e))
    stamp = now.astimezone(timezone.utc).isoformat(timespec="seconds")
    _append_reads([{"fetched_at": stamp, "date": day, "game_id": g,
                    "minutes_to_tip": int((sched[g].et - now).total_seconds() // 60),
                    "players_with_lines": with_lines.get(g, 0), "picks": n_picks.get(g, 0),
                    "held": held.get(g) or ""} for g in need])
    for g in need:
        print(f"pre-tip props: {sched[g].away_abbreviation} @ {sched[g].home_abbreviation}: "
              f"{with_lines.get(g, 0)} players with lines, {n_picks.get(g, 0)} picks"
              + (f"; picks held ({held[g]})" if held.get(g) else ""))
    return len(need)
