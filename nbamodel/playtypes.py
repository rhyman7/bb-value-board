"""How each player scores, from ESPN play-by-play (hoopR): play types and shot types worked out from the
play text, assists and the game clock, for the matchup page. Display only (plan: CFB/NFL Model project doc
`claude/plan-nba-play-types-2026-12-10.md`).

NBA.com's own play types (Synergy), shot types and defender matchups were the first choice, but NBA.com
does not answer from GitHub's servers (probe Dec 10, 2026: every call timed out). These are stand-ins built
from what ESPN records about every shot, so they are close to NBA.com's categories, not the same:

  Transition  a shot within 7 seconds of his team winning the ball on a defensive rebound or a turnover
  Putback     ESPN's putback / tip shots, or a shot within 4 seconds of his team's offensive rebound
  Cut         cutting layups and dunks, alley-oops
  Post-up     turnaround and hook shots
  Drive       driving layups, dunks and floaters
  Off the dribble  pull-ups and step-backs
  Spot-up     ESPN's plain "Jump Shot" (pull-ups, step-backs, fadeaways, turnarounds and running
              jumpers carry their own labels, so a plain jump shot is the stand-still one)
  Other       everything else (fadeaways, running jumpers, plain and running layups and dunks)

ESPN records an assist only on made shots, so "assisted" can't mark a catch-and-shoot attempt: a missed
one would fall out. The label is used instead.

Points per shot leave out free throws (the play-by-play doesn't tie a free throw to the play that drew it).
Shot types (jumpers only): Catch and shoot = plain "Jump Shot" (as Spot-up); Pull-up = pull-ups and step-backs.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .data import CACHE, _get

PLAYS = ["transition", "putback", "cut", "post", "drive", "dribble", "spotup", "other"]
NAMES = {"transition": "Transition", "putback": "Putback", "cut": "Cut", "post": "Post-up", "drive": "Drive",
         "dribble": "Off the dribble", "spotup": "Spot-up", "other": "Other"}
SHOTS = ["catch", "pullup"]
SHOT_NAMES = {"catch": "Catch and shoot", "pullup": "Pull-up"}
K_PPS = 60.0           # shots of league points-per-shot mixed into a defence's number


def events(season: int, refresh: bool = False) -> pd.DataFrame:
    f = _get(f"pbp/parquet/play_by_play_{season}.parquet", CACHE / f"nba_pbp_{season}.parquet", refresh)
    import pyarrow.parquet as pq
    have = set(pq.ParquetFile(f).schema.names)
    cols = ["game_id", "game_date", "season_type", "sequence_number", "type_text", "text", "shooting_play",
            "scoring_play", "score_value", "points_attempted", "athlete_id_1", "team_id", "home_team_id",
            "away_team_id", "start_game_seconds_remaining", "is_assisted", "is_putback_type", "coordinate_x", "coordinate_y"]
    d = pd.read_parquet(f, columns=[c for c in cols if c in have])
    from . import data
    d = data.drop_exhibition(d[d.season_type == 2], season).copy()      # no All-Star weekend games (F11)
    d["seq"] = pd.to_numeric(d.sequence_number, errors="coerce")
    d = d.sort_values(["game_id", "seq"])
    return d


def classify(d: pd.DataFrame) -> pd.DataFrame:
    """One row per field-goal attempt with its play type, shot type, made and points."""
    tt = d.type_text.fillna("")
    t = d.text.fillna("")
    home, away = d.home_team_id, d.away_team_id
    team = pd.to_numeric(d.team_id, errors="coerce")
    other = np.where(team == home, away, home)
    secs = pd.to_numeric(d.start_game_seconds_remaining, errors="coerce")
    # possession wins: a defensive rebound by `team`, or a turnover by `team` (the other side wins it)
    gain_team = np.where(tt.str.contains("Defensive Rebound"), team,
                         np.where(tt.str.contains("Turnover", case=False), other, np.nan))
    oreb_team = np.where(tt.str.contains("Offensive Rebound"), team, np.nan)
    g = pd.DataFrame({"game_id": d.game_id.values, "gain_team": gain_team, "gain_t": np.where(np.isnan(gain_team), np.nan, secs),
                      "oreb_team": oreb_team, "oreb_t": np.where(np.isnan(oreb_team), np.nan, secs)}, index=d.index)
    g[["gain_team", "gain_t", "oreb_team", "oreb_t"]] = g.groupby("game_id")[["gain_team", "gain_t", "oreb_team", "oreb_t"]].ffill()
    shot = d.shooting_play.fillna(False).astype(bool) & ~tt.str.contains("Free Throw") & d.athlete_id_1.notna()
    s = d[shot].copy()
    gs = g[shot]
    s["team_id"] = team[shot].astype(int)
    s["opp_id"] = other[shot.to_numpy()].astype(int)
    s["athlete_id"] = s.athlete_id_1.astype(int)
    s["date"] = pd.to_datetime(s.game_date)
    s["game_id"] = s.game_id.astype(str)
    st = tt[shot]
    sx = t[shot]
    sec = secs[shot]
    # the shot's value: the column where filled, otherwise the play text or a spot beyond the arc
    pa = pd.to_numeric(s.get("points_attempted"), errors="coerce") if "points_attempted" in s else pd.Series(np.nan, index=s.index)
    depth = 47.0 - pd.to_numeric(s.coordinate_x, errors="coerce").abs()
    y = pd.to_numeric(s.coordinate_y, errors="coerce").abs()
    beyond = ((depth <= 14) & (y >= 22)) | ((depth > 14) & (np.sqrt((47 - depth - 41.75) ** 2 + y ** 2) >= 23.75))
    pa = pa.where(pa.isin([2, 3]), np.where(sx.str.contains("three point", case=False) | beyond, 3, 2))
    s["value"] = pa.astype(int)
    s["made"] = s.scoring_play.fillna(False).astype(bool).astype(int)
    s["pts"] = s.made * s.value
    putback = (s.is_putback_type.fillna(False).astype(bool) if "is_putback_type" in s else False) | st.str.contains("Putback|Tip")
    trans = (gs.gain_team.to_numpy() == s.team_id.to_numpy()) & ((gs.gain_t - sec).to_numpy() <= 7) & ((gs.gain_t - sec).to_numpy() >= 0)
    after_oreb = (gs.oreb_team.to_numpy() == s.team_id.to_numpy()) & ((gs.oreb_t - sec).to_numpy() <= 4) & ((gs.oreb_t - sec).to_numpy() >= 0)
    plain = st.str.fullmatch(r"(Jump Shot|Jump Shot Bank)")
    pull = st.str.contains("Pullup|Step Back")
    play = np.select(
        [putback | after_oreb, trans, st.str.contains("Cutting|Alley Oop"), st.str.contains("Turnaround|Hook"),
         st.str.contains("Driving"), pull, plain],
        ["putback", "transition", "cut", "post", "drive", "dribble", "spotup"], "other")
    s["play"] = play
    s["shot"] = np.select([plain, pull], ["catch", "pullup"], "")
    s["efg_pts"] = s.made * np.where(s.value == 3, 1.5, 1.0)     # eFG: a made three counts 1.5
    return s[["game_id", "date", "athlete_id", "team_id", "opp_id", "play", "shot", "value", "made", "pts", "efg_pts"]]


def feed(sh: pd.DataFrame, players: list, abbr: dict, last_n: int = 10) -> dict:
    """Play types and shot types for tonight's players and every defence."""
    games_p = sh.groupby("athlete_id").game_id.nunique()
    games_d = sh.groupby("opp_id").game_id.nunique()
    lg = sh.groupby("play").agg(att=("made", "size"), pts=("pts", "sum"))
    lg["pps"] = lg.pts / lg.att
    lg["share"] = lg.att / lg.att.sum()
    jl = sh[sh.shot != ""].groupby("shot").agg(att=("made", "size"), e=("efg_pts", "sum"))
    jl["efg"] = jl.e / jl.att
    jl["share"] = jl.att / sh.groupby("shot").size().sum()
    out = {"plays": PLAYS, "names": NAMES, "shots": SHOTS, "shot_names": SHOT_NAMES,
           "league": {p: {"pps": round(float(lg.pps.get(p, np.nan)), 2), "share": round(float(lg.share.get(p, 0)) * 100, 1)} for p in PLAYS},
           "league_shots": {k: {"efg": round(float(jl.efg.get(k, np.nan)) * 100, 1), "share": round(float(jl.share.get(k, 0)) * 100, 1)} for k in SHOTS},
           "defence": {}, "players": {}}
    # defences: points per shot allowed and shots allowed a game, by play; eFG allowed by shot type
    dp = sh.groupby(["opp_id", "play"]).agg(att=("made", "size"), pts=("pts", "sum")).reset_index()
    dp["pps_raw"] = dp.pts / dp.att
    dp["pps"] = (dp.pts + dp.play.map(lg.pps) * K_PPS) / (dp.att + K_PPS)
    dp["att_pg"] = dp.att / dp.opp_id.map(games_d)
    dp["rank"] = dp.groupby("play").pps.rank(ascending=False, method="min").astype(int)
    dp["att_rank"] = dp.groupby("play").att_pg.rank(ascending=False, method="min").astype(int)
    ds = sh[sh.shot != ""].groupby(["opp_id", "shot"]).agg(att=("made", "size"), e=("efg_pts", "sum")).reset_index()
    ds["efg"] = (ds.e + ds.shot.map(jl.efg) * K_PPS) / (ds.att + K_PPS)
    ds["rank"] = ds.groupby("shot").efg.rank(ascending=False, method="min").astype(int)
    for tid in sh.opp_id.unique():
        key = abbr.get(int(tid), str(tid))
        rec = {"games": int(games_d.get(tid, 0))}
        for r in dp[dp.opp_id == tid].itertuples():
            rec[r.play] = {"pps": round(r.pps, 2), "rank": int(r.rank), "att_pg": round(r.att_pg, 1), "att_rank": int(r.att_rank)}
        rec["shots"] = {r.shot: {"efg": round(r.efg * 100, 1), "rank": int(r.rank)} for r in ds[ds.opp_id == tid].itertuples()}
        out["defence"][key] = rec
    for p in players:
        a = p["id"]
        mine = sh[sh.athlete_id == a]
        if mine.empty:
            continue
        order = mine.drop_duplicates("game_id").sort_values("date").game_id
        rec10 = mine[mine.game_id.isin(order.tail(last_n))]
        tot, tot10 = len(mine), max(len(rec10), 1)
        r = {"games": int(games_p.get(a, 0)), "shots": int(tot)}
        for pl, g in mine.groupby("play"):
            g10 = rec10[rec10.play == pl]
            r[pl] = {"att_pg": round(len(g) / max(r["games"], 1), 1), "share": round(len(g) / tot * 100, 1),
                     "pps": round(g.pts.sum() / len(g), 2), "fg": round(g.made.mean() * 100, 1), "att": int(len(g)),
                     "l10_share": round(len(g10) / tot10 * 100, 1), "l10_pps": round(g10.pts.sum() / len(g10), 2) if len(g10) else None}
        jm = mine[mine.shot != ""]
        r["shots_split"] = {k: {"share": round((jm.shot == k).mean() * 100, 1) if len(jm) else 0.0,
                                "efg": round(jm[jm.shot == k].efg_pts.mean() * 100, 1) if (jm.shot == k).any() else None,
                                "att": int((jm.shot == k).sum())} for k in SHOTS}
        main = mine.play.value_counts().index[0]
        r["main"] = main
        out["players"][str(a)] = r
    return out
