"""NBA matchup grades: how tonight's opponent treats players like him, as a % against his normal.

Shown beside the model's projections. Points and rebounds projections also take a small share of the
grade (`APPLY`, grade ** 0.15) since Nov 30, 2026; assists and threes are display only.
Plan: CFB/NFL Model project doc `claude/plan-nba-matchup-grades-2026-11-30.md`.

For player P, stat S, opponent D (only games before tonight):
  pos     every player-game against D at P's position group (G, F, C): actual / normal, where normal
          is the player's own per-minute rate before that game times the minutes he played.
          Shrunk toward 1 with POS_PRIOR player-games.
  role    the same, only players at P's position whose per-minute rate in S was in the same third
          of the league as P's. Shrunk toward pos with ROLE_PRIOR player-games.
  hist    P's own games against D (this season and last), shrunk toward 1 with HIST_PRIOR games.
  pace    the game's expected possessions over P's team's average.
  grade = role * hist * pace;  pct = grade - 1;  sd = pct / (spread of every grade this season for S)

    python -m nbamodel.matchup            # writes docs/nba/matchups.json for today's games
"""
from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Callable

import numpy as np
import pandas as pd

from . import players as P
from . import data as _data
from . import propprob
from .data import CACHE, _get, team_box, schedule

STATS = P.STATS
# Shrinkage in expected counts (points, rebounds, ...), not games: 3 games of a 1.5-threes shooter
# hold far less than 3 games of a 25-point scorer. Weight = K expected counts of the prior.
K_POS, K_ROLE, K_HIST = 150.0, 150.0, 250.0
GOOD, FAIR = 20, 8
# Applied to the board's projections (provisional [whats_live: nba-matchup-adjustment], Ryan's call on the Nov 30, 2026 trade-off: points and
# rebounds passed three of four measures; recheck on the full 2026-27 season). projection * grade ** gamma
APPLY = {"points": 0.15, "rebounds": 0.15}
OUT = P.OUT / "matchups.json"
LABELS = [(1.0, "Strong"), (0.4, "Good"), (-0.4, "Neutral"), (-1.0, "Tough"), (-1e9, "Very tough")]
SUPPORT = {"pos": "players at his position vs this defence", "role": "players of his role vs this defence",
           "hist": "his history vs them", "pace": "the pace of this game"}


@dataclass
class Kit:
    """What differs between the NBA and college grades (college: cbbmodel/matchup.py). The method is
    the same; only the box scores, game length, which games count, the position groups, and whether
    the grade feeds the projections differ."""
    box: Callable                     # season -> one row per player who played (players.clean_box)
    team_min: float                   # 240 NBA, 200 college
    cache: Path                       # where the raw hoopR player and team box files are kept
    team_box: Callable                # season -> hoopR team box (for pace)
    state_today: Callable             # season -> players.State as of today
    tonight: Callable                 # (st, games, out_ids, abbr) -> players.tonight(...)
    season_types: tuple = (2,)        # regular season only (NBA); college adds 3 (postseason)
    pos_group: Callable = lambda x: x if x in ("G", "F", "C") else "F"
    apply: dict = field(default_factory=dict)   # stats whose projection takes grade ** gamma
    out: Path = None
    nba_extras: bool = True           # shot zones and play types (NBA play-by-play only)
    teams: set = None                 # defence tables: only games between these teams (college: Division I)


def label(sd):
    return next(l for t, l in LABELS if sd >= t)


def positions(season, kit=None):
    kit = kit or NBA_KIT
    raw = pd.read_parquet(kit.cache / f"player_box_{season}.parquet", columns=["athlete_id", "athlete_position_abbreviation"])
    raw = raw.dropna()
    raw["athlete_id"] = raw.athlete_id.astype(int)
    pos = raw.groupby("athlete_id").athlete_position_abbreviation.agg(lambda s: s.mode().iat[0])
    return pos.map(kit.pos_group).to_dict()


def player_games(season, prev=None, kit=None):
    """Every player-game this season with what he did and his normal going in (rate x minutes),
    walking forward so each normal uses only earlier games. Returns (frame, State after the last game)."""
    kit = kit or NBA_KIT
    b = kit.box(season)
    st = P.State(prev, kit.team_min)
    rows = []
    for (day, gid), gp in b.groupby(["date", "game_id"]):
        for r in gp.itertuples():
            a = int(r.athlete_id)
            rates = {s: st.rate(a, s) for s in STATS}
            rows.append({"date": day, "game_id": gid, "athlete_id": a, "team_id": int(r.team_id),
                         "opp_id": int(r.opponent_team_id), "minutes": float(r.minutes),
                         **{f"a_{s}": float(getattr(r, s)) for s in STATS},
                         **{f"n_{s}": rates[s] * float(r.minutes) for s in STATS},
                         **{f"r_{s}": rates[s] for s in STATS}})
        st.add_game(gp)
    df = pd.DataFrame(rows)
    for s_ in STATS:
        c = df.groupby("athlete_id")[f"a_{s_}"]
        df[f"avg_{s_}"] = (c.cumsum() - df[f"a_{s_}"]) / c.cumcount().replace(0, np.nan)
    return df, st


def tiers(rates: pd.Series):
    """Thirds of the league by per-minute rate (players with 10+ minutes a game)."""
    q = rates.quantile([1 / 3, 2 / 3]).to_numpy()
    return lambda x: int(np.searchsorted(q, x))


def pace_table(season, kit=None):
    kit = kit or NBA_KIT
    tb = kit.team_box(season)
    tb = tb[tb.season_type.isin(kit.season_types)].copy()
    if kit.nba_extras:        # NBA: no All-Star weekend games, or their teams join the pace average (F11)
        tb = _data.drop_exhibition(tb, season).copy()
    for c in ["field_goals_attempted", "offensive_rebounds", "free_throws_attempted", "total_turnovers", "turnovers"]:
        tb[c] = pd.to_numeric(tb[c], errors="coerce").fillna(0)
    tov = tb.total_turnovers.where(tb.total_turnovers > 0, tb.turnovers)
    tb["poss"] = tb.field_goals_attempted - tb.offensive_rebounds + tov + 0.44 * tb.free_throws_attempted
    t = tb.groupby("team_id").poss.mean()
    return t.to_dict(), float(t.mean())


def ratio(df, s):
    return float(df[f"a_{s}"].sum()), float(df[f"n_{s}"].sum()), int(len(df))


def shrink(a, n, k, toward, K):
    """actual / normal, with K expected counts of `toward` mixed in."""
    if n <= 0:
        return toward
    return (a + toward * K) / (n + K)


def grade_one(pg, pos, hist_pg, tier_of, aid, mypos, opp, myrate, s, pace):
    vs = pg[(pg.opp_id == opp) & (pg.minutes >= 10)]
    vs_pos = vs[vs.pos == mypos]
    a, n, k = ratio(vs_pos, s)
    f_pos = shrink(a, n, k, 1.0, K_POS)
    t = tier_of[s](myrate)
    vs_role = vs_pos[vs_pos[f"r_{s}"].map(tier_of[s]) == t]
    a2, n2, k2 = ratio(vs_role, s)
    f_role = shrink(a2, n2, k2, f_pos, K_ROLE)
    mine = hist_pg[(hist_pg.athlete_id == aid) & (hist_pg.opp_id == opp)]
    a3, n3, k3 = ratio(mine, s)
    f_hist = shrink(a3, n3, k3, 1.0, K_HIST)
    g = f_role * f_hist * pace
    return {"grade": g, "pos": f_pos, "role": f_role, "hist": f_hist, "pace": pace,
            "n_pos": k, "n_role": k2, "n_hist": k3}


def season_spread(pg, hist_pg, s, tier_of, team_pace, lg_pace):
    """Spread of the combined grade (role x hist x pace) over every regular (15+ minutes a game)
    against every other defence this season: the SD scale for stat s."""
    d = pg[pg.minutes >= 10].copy()
    d["tier"] = d[f"r_{s}"].map(tier_of[s])
    role = {}
    for (opp, pos), g in d.groupby(["opp_id", "pos"]):
        f_pos = shrink(*ratio(g, s), 1.0, K_POS)
        for t in range(3):
            gt = g[g.tier == t]
            role[(opp, pos, t)] = shrink(*ratio(gt, s), f_pos, K_ROLE) if len(gt) else f_pos
    h = hist_pg.groupby(["athlete_id", "opp_id"])[[f"a_{s}", f"n_{s}"]].sum()
    hist = {k: shrink(r[0], r[1], 1, 1.0, K_HIST) for k, r in zip(h.index, h.to_numpy())}
    last = pg.groupby("athlete_id").last()
    regs = last[pg.groupby("athlete_id").minutes.mean() >= 15]
    opps = sorted(pg.opp_id.unique())
    vals = []
    for a, r in regs.iterrows():
        t = tier_of[s](r[f"r_{s}"])
        tp = team_pace.get(r.team_id, lg_pace)
        for o in opps:
            if o == r.team_id:
                continue
            pace = (tp + team_pace.get(o, lg_pace)) / 2 / tp
            vals.append(role.get((o, r.pos, t), 1.0) * hist.get((a, o), 1.0) * pace - 1)
    return float(np.std(vals)) or 0.05


def build(season, games, out_ids, abbr, today, kit=None, st=None, proj=None):
    """games: [(game_id, home_id, away_id)]. Returns the matchups feed. st and proj: today's player
    state and projections when the caller already has them (college's pipeline)."""
    kit = kit or NBA_KIT
    prev_pg, prev_st = player_games(season - 1, kit=kit)
    pg, _ = player_games(season, prev_st.carry(), kit=kit)
    pos = {**positions(season - 1, kit), **positions(season, kit)}
    for d in (pg, prev_pg):
        d["pos"] = d.athlete_id.map(pos).fillna("F")
    hist_pg = pd.concat([prev_pg, pg], ignore_index=True)
    regs = pg[pg.minutes >= 10].groupby("athlete_id").last()
    tier_of = {s: tiers(regs[f"r_{s}"]) for s in STATS}
    team_pace, lg_pace = pace_table(season, kit)
    spread = {s: season_spread(pg, hist_pg, s, tier_of, team_pace, lg_pace) for s in STATS}
    st = kit.state_today(season) if st is None else st
    proj = kit.tonight(st, games, out_ids, abbr) if proj is None else proj
    k = propprob.load()
    box = kit.box(season)
    out_players, cards, factors = [], [], {}
    for gid, hid, aid_ in games:
        for side, tid, opp in (("home", hid, aid_), ("away", aid_, hid)):
            game_pace = (team_pace.get(tid, lg_pace) + team_pace.get(opp, lg_pace)) / 2
            pace = game_pace / team_pace.get(tid, lg_pace)
            for p in proj.get(gid, {}).get(side, []):
                a = p["id"]
                show = p["minutes"] >= 18          # the pages list regulars; every player gets factors
                mypos = pos.get(a, "F")
                mine = box[box.athlete_id == a].sort_values("date")
                rec = {"id": a, "opp_id": int(opp), "name": p["name"], "team": p["team"], "opp": p["opp"], "pos": mypos,
                       "game_id": gid, "minutes": p["minutes"], "stats": {}}
                for s in STATS:
                    myrate = st.rate(a, s)
                    g = grade_one(pg, pos, hist_pg, tier_of, a, mypos, opp, myrate, s, pace)
                    pct = g["grade"] - 1
                    sd = pct / spread[s]
                    ev = "Good" if g["n_role"] >= GOOD else ("Fair" if g["n_role"] >= FAIR else "Thin")
                    sup = [key for key in ("role", "hist", "pace") if abs(g[key] - 1) >= 0.01 and (g[key] - 1) * pct > 0]
                    base = p[s]
                    if s in kit.apply:
                        f_ = g["grade"] ** kit.apply[s]
                        factors.setdefault(str(a), {})[s] = round(f_, 4)
                        mu = round(base * f_, 1)
                    else:
                        mu = base
                    if not show:
                        continue
                    rung = max(1, int(np.floor((p["avg"][s] or mu))))
                    c = propprob.cdf_table([mu], k[s])[0]
                    dist = [round(float(c[0]), 4)] + [round(float(c[i] - c[i - 1]), 4) for i in range(1, min(len(c), 61))]
                    last10 = [int(x) for x in mine[s].tail(10).tolist()]
                    season_vals = mine[s].tolist()
                    rec["stats"][s] = {
                        "proj": mu, "proj_before_grade": base, "avg": p["avg"][s], "pct": round(pct * 100, 1), "sd": round(sd, 2),
                        "label": label(sd), "evidence": ev,
                        "parts": {kk: round((g[kk] - 1) * 100, 1) for kk in ("pos", "role", "hist", "pace")},
                        "n": {"pos": g["n_pos"], "role": g["n_role"], "hist": g["n_hist"]},
                        "supports": [SUPPORT[x] for x in sup],
                        "rung": rung, "p_rung": round(1 - float(c[rung - 1]), 3),
                        "hits": sum(v >= rung for v in season_vals), "games": len(season_vals),
                        "last10": last10, "dist": dist,
                    }
                    cards.append({**({} if s not in kit.apply else {"applied": True}),"id": a, "name": p["name"], "team": p["team"], "opp": p["opp"], "stat": s,
                                  "proj": mu, "proj_before_grade": base, "avg": p["avg"][s], "pct": round(pct * 100, 1), "sd": round(sd, 2),
                                  "evidence": ev, "supports": rec["stats"][s]["supports"]})
                if show:
                    rec["recent_vs"] = recent_vs(pg, st.names, abbr, opp, mypos)
                    out_players.append(rec)
    # what each defence allows, per position, per game, with ranks (1 = allows the most)
    allow = defence_tables(season, kit)
    zones = None
    plays = None
    if kit.nba_extras:
      try:    # shot zones (display only; plan: claude/plan-nba-shot-zones-2026-11-30.md)
        from . import shotzones
        zones = shotzones.feed(shotzones.shots(season, refresh=True), out_players, abbr)
        for rec in out_players:
            z = zones["players"].get(str(rec["id"]))
            if z:
                rec["stats"]["points"]["parts"]["zones"] = z["fit"]
      except Exception as e:
        print("shot zones failed:", repr(e))
      try:    # play types and shot types from the play-by-play (display only; plan: claude/plan-nba-play-types-2026-12-10.md)
        from . import playtypes
        plays = playtypes.feed(playtypes.classify(playtypes.events(season)), out_players, abbr)
      except Exception as e:
        print("play types failed:", repr(e))
    return {"generatedAt": pd.Timestamp.now(tz="UTC").isoformat(timespec="seconds"), "date": today,
            "spread": spread, "zones": zones, "plays": plays, "applied": kit.apply, "factors": factors, "players": out_players, "cards": cards, "defence": allow,
            "n_teams": len(allow),
            "note": ("A small share (grade ** 0.15) of the points and rebounds grades is in the model's projections. Assists and threes are display only. Not proven."
                     if kit.apply else "Display only: not in the model's projections. Not proven until the pre-set test passes.")}


STAT_COLS = {"pts": "points", "fgm": "field_goals_made", "fga": "field_goals_attempted", "3pm": "three_point_field_goals_made",
             "3pa": "three_point_field_goals_attempted", "ftm": "free_throws_made", "fta": "free_throws_attempted",
             "oreb": "offensive_rebounds", "dreb": "defensive_rebounds", "reb": "rebounds", "ast": "assists", "tov": "turnovers"}


def defence_tables(season, kit=None):
    """Per game, what each defence allows to each position group (all players combined), with ranks
    among the teams (1 = allows the most): 30 in the NBA, Division I in college."""
    kit = kit or NBA_KIT
    raw = pd.read_parquet(kit.cache / f"player_box_{season}.parquet")
    raw = raw[raw.season_type.isin(kit.season_types)].copy()
    if kit.nba_extras:        # NBA: no All-Star weekend games, or their teams are ranked as defences (F11)
        raw = _data.drop_exhibition(raw, season).copy()
    raw = raw[pd.to_numeric(raw.minutes, errors="coerce").fillna(0) > 0]
    if kit.teams is not None:
        raw = raw[pd.to_numeric(raw.team_id, errors="coerce").isin(kit.teams)
                  & pd.to_numeric(raw.opponent_team_id, errors="coerce").isin(kit.teams)]
    for c in STAT_COLS.values():
        raw[c] = pd.to_numeric(raw[c], errors="coerce").fillna(0)
    raw["pos"] = raw.athlete_position_abbreviation.map(kit.pos_group)
    raw["opp"] = raw.opponent_team_abbreviation
    per = raw.groupby(["opp", "pos", "game_id"])[list(STAT_COLS.values())].sum().reset_index()
    out = {}
    for pos_, g in per.groupby("pos"):
        m = g.groupby("opp")[list(STAT_COLS.values())].mean()
        n = g.groupby("opp").size()
        m["fg%"] = m.field_goals_made / m.field_goals_attempted * 100
        m["3p%"] = m.three_point_field_goals_made / m.three_point_field_goals_attempted * 100
        m["ft%"] = m.free_throws_made / m.free_throws_attempted * 100
        cols = {**{k: v for k, v in STAT_COLS.items()}, "fg%": "fg%", "3p%": "3p%", "ft%": "ft%"}
        for team in m.index:
            row = {}
            for k_, c in cols.items():
                v = m.at[team, c]
                rank = int(m[c].rank(ascending=False, method="min").at[team])   # 1 = allows (or forces) the most
                row[k_] = [round(float(v), 1), rank]
            row["games"] = int(n.at[team])
            out.setdefault(team, {})[pos_] = row
    return out


def recent_vs(pg, names, abbr, opp, mypos, n=24):
    """Recent players at this position against this opponent, newest first: minutes, their season
    average going in (rounded down, the 'line') and what they did, for every stat."""
    d = pg[(pg.opp_id == opp) & (pg.pos == mypos)].sort_values(["date", "minutes"], ascending=[False, False]).head(n)
    return [{"date": r.date.strftime("%m/%d"), "name": names.get(r.athlete_id, ""), "team": abbr.get(r.team_id, ""),
             "min": int(round(r.minutes)), "starter": bool(r.minutes >= 24),
             **{s: [int(np.floor(getattr(r, f"avg_{s}"))) if not np.isnan(getattr(r, f"avg_{s}")) else None,
                    int(getattr(r, f"a_{s}"))] for s in STATS}} for r in d.itertuples()]


NBA_KIT = Kit(box=P.box, team_min=240.0, cache=CACHE, team_box=team_box,
              state_today=lambda season: P.state_today(season, refresh=False),
              tonight=lambda st, games, out_ids, abbr: P.tonight(st, games, out_ids, abbr),
              apply=APPLY, out=OUT)


def write(season, games, out_ids, abbr, today):
    """Called by the pipeline with today's games and the injury report."""
    feed = build(season, games, out_ids, abbr, today)
    feed["injuries"] = "injury report (Out or Doubtful)"
    OUT.write_text(json.dumps(feed, separators=(",", ":")))
    return feed


def apply(proj, feed, game_ids):
    """Multiply today's points and rebounds projections by the grade factor, in place.

    game_ids: the games the grades were built for (today's). The factors are keyed by player, so
    without this a player's later-day projections took today's opponent's grade too (24 rows on
    Dec 13, 2026; fix H23, review finding bb F-02). Only these games' entries are touched."""
    n, keep = 0, {str(g) for g in game_ids}
    for gid, entry in proj.items():
        if str(gid) not in keep:
            continue
        for side in ("home", "away"):
            for r in entry.get(side, []) or []:
                f = feed["factors"].get(str(r["id"]))
                if f:
                    for s, v in f.items():
                        r[s] = round(r[s] * v, 1)
                    n += 1
    return n


def main(day: str | None = None):
    today = day or date.today().isoformat()
    season = 2027
    s = schedule(season)
    s["day"] = pd.to_datetime(s.date, utc=True).dt.tz_convert("America/New_York").dt.date.astype(str)
    s = s[s.day == today]
    abbr = {}
    for r in schedule(season).itertuples():
        abbr[int(r.home_id)] = r.home_abbreviation
        abbr[int(r.away_id)] = r.away_abbreviation
    games = [(str(r.id), int(r.home_id), int(r.away_id)) for r in s.itertuples()]
    # the live board passes the injury report; standing alone, regulars who missed the last two games
    st = P.state_today(season, refresh=False)
    out_ids = set()
    for _, h, a in games:
        out_ids |= P.inferred_out(st, h) | P.inferred_out(st, a)
    feed = build(season, games, out_ids, abbr, today)
    feed["injuries"] = "inferred (missed last two games)"
    OUT.write_text(json.dumps(feed, separators=(",", ":")))
    print(f"{len(feed['players'])} players, {len(feed['cards'])} cards -> {OUT}")


if __name__ == "__main__":
    import sys
    main(sys.argv[1] if len(sys.argv) > 1 else None)
