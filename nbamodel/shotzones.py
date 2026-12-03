"""NBA shot zones from ESPN play-by-play (hoopR): where each player shoots and how each defence
does in every zone. Display only: shown on the matchup page beside the grade, not in it (plan:
CFB/NFL Model project doc `claude/plan-nba-shot-zones-2026-11-30.md`).

Geometry (feet): `coordinate_x` runs the length of the court (rims at x = +-41.75), `coordinate_y`
across it. Side comes from ESPN's shot-chart x (`coordinate_x_raw`, 0-50): under 25 is the
shooter's left as he faces the rim.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .data import CACHE, _get

ZONES = ["rim", "paint", "mid_l", "mid_c", "mid_r", "c3_l", "c3_r", "w3_l", "top3", "w3_r"]
NAMES = {"rim": "At the rim", "paint": "Paint", "mid_l": "Mid-range left", "mid_c": "Mid-range middle",
         "mid_r": "Mid-range right", "c3_l": "Left corner 3", "c3_r": "Right corner 3", "w3_l": "Left wing 3",
         "top3": "Top 3", "w3_r": "Right wing 3"}
K_FG = 150.0          # attempts of league FG% mixed into a defence's zone FG%


def shots(season: int, refresh: bool = False) -> pd.DataFrame:
    f = _get(f"pbp/parquet/play_by_play_{season}.parquet", CACHE / f"nba_pbp_{season}.parquet", refresh)
    import pyarrow.parquet as pq
    have = set(pq.ParquetFile(f).schema.names)
    cols = ["game_id", "game_date", "season_type", "type_text", "text", "shooting_play", "scoring_play", "points_attempted",
            "athlete_id_1", "team_id", "home_team_id", "away_team_id", "coordinate_x", "coordinate_y", "coordinate_x_raw"]
    d = pd.read_parquet(f, columns=[c for c in cols if c in have])
    # older seasons leave points_attempted blank: a three is named in the play text
    # (the play text or the spot beyond the arc; agrees with the column on 99.8% of 2026-27 shots)
    depth = 47.0 - d.coordinate_x.abs()
    beyond = ((depth <= 14) & (d.coordinate_y.abs() >= 22)) | ((depth > 14) & (np.sqrt((d.coordinate_x.abs() - 41.75) ** 2 + d.coordinate_y ** 2) >= 23.75))
    from_text = np.where(d.text.fillna("").str.contains("three point", case=False) | beyond, 3, 2)
    d["points_attempted"] = d["points_attempted"].fillna(pd.Series(from_text, index=d.index)) if "points_attempted" in d else from_text
    d = d[(d.season_type == 2) & d.shooting_play.fillna(False).astype(bool)
          & ~d.type_text.fillna("").str.contains("Free Throw") & d.athlete_id_1.notna() & d.coordinate_x.notna()].copy()
    d = d[d.points_attempted.isin([2, 3])]
    d["athlete_id"] = d.athlete_id_1.astype(int)
    d["team_id"] = d.team_id.astype(int)
    d["opp_id"] = np.where(d.team_id == d.home_team_id.astype(int), d.away_team_id.astype(int), d.home_team_id.astype(int))
    d["made"] = d.scoring_play.fillna(False).astype(bool).astype(int)
    d["pts"] = d.made * d.points_attempted
    d["date"] = pd.to_datetime(d.game_date)
    d["game_id"] = d.game_id.astype(str)
    d["zone"] = zone_of(d)
    return d[["game_id", "date", "athlete_id", "team_id", "opp_id", "zone", "points_attempted", "made", "pts"]]


def zone_of(d: pd.DataFrame) -> np.ndarray:
    depth = 47.0 - d.coordinate_x.abs()                        # feet from the baseline
    lat = d.coordinate_y.abs()
    from_rim = np.sqrt((d.coordinate_x.abs() - 41.75) ** 2 + d.coordinate_y ** 2)
    ang = np.degrees(np.arctan2(lat, (depth - 5.25).clip(lower=0.01)))   # 0 = straight out from the rim
    left = d.coordinate_x_raw.fillna(25) < 25
    three = d.points_attempted == 3
    z = np.where(three,
                 np.where(depth <= 14, np.where(left, "c3_l", "c3_r"),
                          np.where(ang <= 25, "top3", np.where(left, "w3_l", "w3_r"))),
                 np.where(from_rim <= 4, "rim",
                          np.where((depth <= 19) & (lat <= 8), "paint",
                                   np.where(ang <= 30, "mid_c", np.where(left, "mid_l", "mid_r")))))
    return z


def tables(sh: pd.DataFrame, before=None):
    """League, defence and player zone tables from shots (before a date if given)."""
    if before is not None:
        sh = sh[sh.date < pd.Timestamp(before)]
    lg = sh.groupby("zone").agg(att=("made", "size"), made=("made", "sum"), pts=("pts", "sum"))
    lg["fg"] = lg.made / lg.att
    lg["share"] = lg.att / lg.att.sum()
    games_d = sh.groupby("opp_id").game_id.nunique()
    dz = sh.groupby(["opp_id", "zone"]).agg(att=("made", "size"), made=("made", "sum")).reset_index()
    dz["fg_raw"] = dz.made / dz.att
    dz["fg"] = (dz.made + dz.zone.map(lg.fg) * K_FG) / (dz.att + K_FG)
    dz["att_pg"] = dz.att / dz.opp_id.map(games_d)
    dz["rank"] = dz.groupby("zone").fg_raw.rank(ascending=False, method="min").astype(int)
    dz["att_rank"] = dz.groupby("zone").att_pg.rank(ascending=False, method="min").astype(int)
    games_p = sh.groupby("athlete_id").game_id.nunique()
    pz = sh.groupby(["athlete_id", "zone"]).agg(att=("made", "size"), made=("made", "sum"), pts=("pts", "sum")).reset_index()
    tot = pz.groupby("athlete_id").att.transform("sum")
    pz["share"] = pz.att / tot
    pz["att_pg"] = pz.att / pz.athlete_id.map(games_p)
    return lg, dz, pz, games_d, games_p


def fit(pz_player: pd.DataFrame, dz_opp: pd.DataFrame, lg: pd.DataFrame) -> float:
    """His shot mix at this defence's zone FG% against the same mix at the league's, as a % (points)."""
    if pz_player.empty:
        return 0.0
    w = pz_player.set_index("zone").share
    v = pd.Series({z: (3 if z.endswith("3") or z.startswith(("c3", "w3")) else 2) for z in w.index})
    dfg = dz_opp.set_index("zone").fg.reindex(w.index).fillna(lg.fg.reindex(w.index))
    base = (w * lg.fg.reindex(w.index) * v).sum()
    return float((w * dfg * v).sum() / base - 1) if base > 0 else 0.0


def feed(sh: pd.DataFrame, players: list, abbr: dict, last_n: int = 10) -> dict:
    """Zone data for tonight's players and every defence they face."""
    lg, dz, pz, games_d, games_p = tables(sh)
    out = {"zones": ZONES, "names": NAMES,
           "league": {z: {"fg": round(float(lg.fg.get(z, np.nan)) * 100, 1), "share": round(float(lg.share.get(z, 0)) * 100, 1)} for z in ZONES},
           "defence": {}, "players": {}}
    for tid, g in dz.groupby("opp_id"):
        out["defence"][abbr.get(int(tid), str(tid))] = {
            "games": int(games_d.get(tid, 0)), "lg_att_pg": None,
            **{r.zone: {"fg": round(r.fg_raw * 100, 1), "fg_adj": round(r.fg * 100, 1), "rank": int(r.rank),
                        "att_pg": round(r.att_pg, 1), "att_rank": int(r.att_rank)} for r in g.itertuples()}}
    for p in players:
        a, opp = p["id"], p["opp_id"]
        mine = pz[pz.athlete_id == a]
        order = sh[sh.athlete_id == a].drop_duplicates("game_id").sort_values("date").game_id
        def recent(n):
            r = sh[(sh.athlete_id == a) & sh.game_id.isin(order.tail(n))]
            return r.groupby("zone").agg(att=("made", "size"), made=("made", "sum"))
        rz, r5 = recent(last_n), recent(5)
        pct = lambda t, z: round(t.made.get(z, 0) / t.att[z] * 100, 1) if t.att.get(z, 0) else None
        dzo = dz[dz.opp_id == opp]
        f = fit(mine, dzo, lg)
        main = mine.sort_values("att", ascending=False).zone.iloc[0] if len(mine) else None
        out["players"][str(a)] = {
            "games": int(games_p.get(a, 0)), "shots": int(mine.att.sum()), "main": main, "fit": round(f * 100, 1),
            **{r.zone: {"att_pg": round(r.att_pg, 1), "share": round(r.share * 100, 1), "fg": round(r.made / r.att * 100, 1),
                        "att": int(r.att), "made": int(r.made), "pps": round(r.pts / r.att, 2),
                        "l10_fg": pct(rz, r.zone), "l10_att": int(rz.att.get(r.zone, 0)),
                        "l5_fg": pct(r5, r.zone), "l5_att": int(r5.att.get(r.zone, 0))} for r in mine.itertuples()}}
    return out
