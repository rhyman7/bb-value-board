"""Pre-set test of the NBA matchup grade (CFB/NFL Model project doc
`claude/plan-nba-matchup-grades-2026-11-30.md`, rule written before this run).

Walk forward 2020-21 to 2025-26: the board's player projections (players.walk / project) and, for
the same player-games, the matchup grade from nbamodel.matchup's pieces using only earlier games.
Candidate = projection * grade ** gamma, one gamma per stat fitted on 2021-23 by least squares.

    python -m experiments.matchup_grade_test /path/to/prop-ladder/data/history
"""
from __future__ import annotations

import json
import re
import sys
import unicodedata
from pathlib import Path

import numpy as np
import pandas as pd

from nbamodel import players as P, propprob
from nbamodel import matchup as M
from nbamodel.data import team_box

STATS = P.STATS
TUNE, HOLD = [2021, 2022, 2023], [2024, 2025, 2026]
OUT = Path(__file__).resolve().parent.parent / "docs" / "nba" / "matchup_grade_test.json"


def before(target, src, keys, cols):
    """Sums of `cols` over src rows with the same keys and an earlier date, for every target row."""
    agg = src.groupby(keys + ["date"])[cols].sum().reset_index().sort_values("date")
    cum = agg.groupby(keys)[cols].cumsum()
    agg[cols] = cum
    t = target[keys + ["date"]].reset_index().sort_values("date")
    m = pd.merge_asof(t, agg, on="date", by=keys, allow_exact_matches=False)
    return m.set_index("index").reindex(target.index)[cols].fillna(0.0)


def pace_before(target, season):
    tb = team_box(season)
    tb = tb[tb.season_type == 2].copy()
    for c in ["field_goals_attempted", "offensive_rebounds", "free_throws_attempted", "total_turnovers", "turnovers"]:
        tb[c] = pd.to_numeric(tb[c], errors="coerce").fillna(0)
    tov = tb.total_turnovers.where(tb.total_turnovers > 0, tb.turnovers)
    tb["poss"] = tb.field_goals_attempted - tb.offensive_rebounds + tov + 0.44 * tb.free_throws_attempted
    tb["team_id"] = tb.team_id.astype(int)
    tb["date"] = pd.to_datetime(tb.game_date)
    tb["one"] = 1.0
    tb["lg"] = 0
    own = before(target.rename(columns={"team_id": "team_id"}), tb, ["team_id"], ["poss", "one"])
    opp = before(target[["opp_id", "date"]].rename(columns={"opp_id": "team_id"}), tb, ["team_id"], ["poss", "one"])
    lg = before(target.assign(lg=0), tb, ["lg"], ["poss", "one"])
    lgm = (lg.poss / lg.one.replace(0, np.nan)).fillna(100.0)
    tp = ((own.poss + lgm * 5) / (own.one + 5))       # five league-average games early on
    op = ((opp.poss + lgm * 5) / (opp.one + 5))
    return ((tp + op) / 2 / tp).to_numpy()


def grades(x):
    """grade pieces for every row of the walk (players with a row), season by season."""
    out = []
    prev_pg, prev_st = None, None
    for season in range(2020, 2027):
        pg, st = M.player_games(season, prev_st.carry() if prev_st else None)
        pos = {**(M.positions(season - 1) if season > 2020 else {}), **M.positions(season)}
        pg["pos"] = pg.athlete_id.map(pos).fillna("F")
        if prev_pg is not None:
            regs = prev_pg[prev_pg.minutes >= 10].groupby("athlete_id").last()
        else:
            regs = pg[pg.minutes >= 10].groupby("athlete_id").last()
        tier_of = {s: M.tiers(regs[f"r_{s}"]) for s in STATS}
        t = x[x.season == season].copy()
        if len(t):
            t["pos"] = t.athlete_id.map(pos).fillna("F")
            t = t.rename(columns={"opp_id": "opp_id"})
            d = pg[pg.minutes >= 10].copy()
            hist_src = pd.concat([prev_pg, pg]) if prev_pg is not None else pg
            pace = pace_before(t.assign(team_id=t.team_id.astype(int)), season)
            for s in STATS:
                d["tier"] = d[f"r_{s}"].map(tier_of[s])
                t["tier"] = t[f"rate_{s}"].map(tier_of[s])
                a, n = f"a_{s}", f"n_{s}"
                ps = before(t, d, ["opp_id", "pos"], [a, n])
                rs = before(t, d, ["opp_id", "pos", "tier"], [a, n])
                hs = before(t, hist_src, ["athlete_id", "opp_id"], [a, n])
                f_pos = (ps[a] + M.K_POS) / (ps[n] + M.K_POS)
                f_role = (rs[a] + f_pos * M.K_ROLE) / (rs[n] + M.K_ROLE)
                f_hist = (hs[a] + M.K_HIST) / (hs[n] + M.K_HIST)
                t[f"g_{s}"] = (f_role * f_hist * pace).to_numpy()
            out.append(t)
        prev_pg, prev_st = pg, st
    return pd.concat(out)


def clustered(diff, groups):
    d = pd.DataFrame({"d": diff, "g": groups}).dropna()
    n = len(d)
    m = d.d.mean()
    s = d.groupby("g").d.agg(["sum", "count"])
    var = ((s["sum"] - m * s["count"]) ** 2).sum() / n ** 2
    return float(m), float(np.sqrt(var)), int(n)


# ---- props -----------------------------------------------------------------------------------

def norm(name):
    n = unicodedata.normalize("NFKD", str(name)).encode("ascii", "ignore").decode().lower()
    n = re.sub(r"[^a-z ]", "", n)
    return " ".join(w for w in n.split() if w not in {"jr", "sr", "ii", "iii", "iv"})


def amer_dec(a):
    a = np.asarray(a, float)
    return np.where(a > 0, 1 + a / 100, 1 + 100 / np.abs(a))


def power_novig(po, pu):
    """Power method: find k with po**k + pu**k = 1."""
    lo, hi = np.full_like(po, 0.5), np.full_like(po, 3.0)
    for _ in range(50):
        k = (lo + hi) / 2
        f = po ** k + pu ** k - 1
        lo = np.where(f > 0, k, lo)
        hi = np.where(f > 0, hi, k)
    return po ** ((lo + hi) / 2)


MKT = {"player_points": "points", "player_rebounds": "rebounds", "player_assists": "assists", "player_threes": "threes"}


def load_props(hist_dir):
    rows, alts = [], []
    for season in HOLD:
        f = Path(hist_dir) / f"NBA_{season}.csv.gz"
        d = pd.read_csv(f, usecols=["event_id", "commence", "snapshot", "market", "player", "line",
                                    "draftkings_o", "draftkings_u", "fanduel_o", "fanduel_u"])
        d = d[pd.to_datetime(d.snapshot) < pd.to_datetime(d.commence)]
        last = d.groupby("event_id").snapshot.transform("max")
        d = d[d.snapshot == last]
        d["date"] = pd.to_datetime(d.commence).dt.tz_convert("America/New_York").dt.tz_localize(None).dt.normalize()
        d["key"] = d.player.map(norm)
        main = d[d.market.isin(MKT)].copy()
        main["stat"] = main.market.map(MKT)
        main = main.dropna(subset=["draftkings_o", "draftkings_u", "fanduel_o", "fanduel_u"])
        main["bal"] = (amer_dec(main.draftkings_o) - amer_dec(main.draftkings_u)).__abs__()
        main = main.sort_values("bal").drop_duplicates(["event_id", "key", "stat"])
        main["season"] = season
        rows.append(main)
        alt = d[d.market.isin([m + "_alternate" for m in MKT])].copy()
        alt["stat"] = alt.market.str.replace("_alternate", "").map(MKT)
        alt["season"] = season
        alts.append(alt)
    return pd.concat(rows, ignore_index=True), pd.concat(alts, ignore_index=True)


def run(hist_dir):
    params = P.load_params()
    x = P.walk(list(range(2020, 2027)))
    x = P.project(x, params)
    x = x[x.season >= 2021]
    g = grades(x)
    g = g[g[f"a_points"].notna()].copy()          # players who played
    res = {"rule": "claude/plan-nba-matchup-grades-2026-11-30.md", "gamma": {}, "mae": {}, "brier_vs_model": {},
           "brier_vs_books": {}, "props_check": {}, "kept": {}}
    # SD scale per season: spread of the previous season's grades (frozen before the season)
    spread = {s: {int(se): float((gg[f"g_{s}"] - 1).std()) for se, gg in g.groupby("season")} for s in STATS}
    for s in STATS:
        t = g[g.season.isin(TUNE)]
        best = None
        for gam in np.arange(0, 2.01, 0.05):
            e = float(((t[f"a_{s}"] - t[f"p_{s}"] * t[f"g_{s}"] ** gam) ** 2).mean())
            if best is None or e < best[0]:
                best = (e, round(float(gam), 2))
        res["gamma"][s] = best[1]
        g[f"c_{s}"] = g[f"p_{s}"] * g[f"g_{s}"] ** best[1]
        res["mae"][s] = {}
        for name, ss in (("tuning", TUNE), ("holdout", HOLD)):
            h = g[g.season.isin(ss)]
            diff = (h[f"a_{s}"] - h[f"c_{s}"]).abs() - (h[f"a_{s}"] - h[f"p_{s}"]).abs()
            m, se, n = clustered(diff.to_numpy(), h.game_id.to_numpy())
            res["mae"][s][name] = {"with_minus_without": round(m, 5), "se": round(se, 5), "n": n,
                                   "mae_without": round(float((h[f"a_{s}"] - h[f"p_{s}"]).abs().mean()), 4)}
        g[f"sd_{s}"] = (g[f"g_{s}"] - 1) / g.season.map(lambda se: spread[s].get(int(se) - 1, spread[s][int(se)]))
    # props
    main, alt = load_props(hist_dir)
    g["key"] = g.name.map(norm)
    g["date"] = pd.to_datetime(g.date).dt.normalize()
    k = propprob.load()
    for s in STATS:
        mm = main[main.stat == s].merge(g[["key", "date", "game_id", f"a_{s}", f"p_{s}", f"c_{s}", f"sd_{s}"]], on=["key", "date"])
        mm = mm[~np.isclose(mm.line, np.round(mm.line)) | (mm[f"a_{s}"] != mm.line)]   # pushes out
        mm["over"] = (mm[f"a_{s}"] > mm.line).astype(float)
        po_m, pu_m, _ = propprob.chances(mm[f"p_{s}"].to_numpy(), mm.line.to_numpy(), k[s])
        po_c, pu_c, _ = propprob.chances(mm[f"c_{s}"].to_numpy(), mm.line.to_numpy(), k[s])
        nv = []
        for b in ("draftkings", "fanduel"):
            po, pu = 1 / amer_dec(mm[f"{b}_o"]), 1 / amer_dec(mm[f"{b}_u"])
            nv.append(power_novig(po, pu))
        book = (nv[0] + nv[1]) / 2
        pm = po_m / (po_m + pu_m)
        pc = po_c / (po_c + pu_c)
        bm, bc, bb = (pm - mm.over) ** 2, (pc - mm.over) ** 2, (book - mm.over) ** 2
        m1, se1, n1 = clustered((bc - bm).to_numpy(), mm.event_id.to_numpy())
        m2, se2, n2 = clustered((bc - bb).to_numpy(), mm.event_id.to_numpy())
        res["brier_vs_model"][s] = {"with_minus_without": round(m1, 6), "se": round(se1, 6), "n": n1}
        res["brier_vs_books"][s] = {"with_grade_minus_books": round(m2, 6), "se": round(se2, 6), "n": n2,
                                    "without_grade_minus_books": round(float((bm - bb).mean()), 6)}
        # props check: SD +1 overs, SD -1 unders, at the better DK/FD price, per season
        pc_ = {}
        for se_, h in mm.groupby("season"):
            o = h[h[f"sd_{s}"] >= 1.0]
            u = h[h[f"sd_{s}"] <= -1.0]
            def rec(df, side):
                if not len(df):
                    return {"n": 0}
                win = df.over if side == "o" else 1 - df.over
                dec = np.maximum(amer_dec(df[f"draftkings_{side}"]), amer_dec(df[f"fanduel_{side}"]))
                ret = win * (dec - 1) - (1 - win)
                return {"n": int(len(df)), "win": round(float(win.mean()), 3), "return": round(float(ret.mean()), 3),
                        "return_se": round(float(ret.std() / np.sqrt(len(df))), 3)}
            pc_[int(se_)] = {"overs_sd_plus1": rec(o, "o"), "unders_sd_minus1": rec(u, "u"),
                             "all_overs": rec(h, "o"), "all_unders": rec(h, "u")}
        # alternate rung: overs SD +1, the highest line still priced -300 or shorter at the better book
        aa = alt[alt.stat == s].merge(g[["key", "date", f"a_{s}", f"sd_{s}"]], on=["key", "date"])
        aa = aa[aa[f"sd_{s}"] >= 1.0].copy()
        aa["dec"] = np.fmax(amer_dec(aa.draftkings_o), amer_dec(aa.fanduel_o))     # a missing book is NaN, ignored
        aa = aa[aa.dec.notna() & (aa.dec <= 1 + 100 / 300)].sort_values("line").drop_duplicates(["event_id", "key"], keep="last")
        if len(aa):
            win = (aa[f"a_{s}"] > aa.line).astype(float)
            ret = win * (aa.dec - 1) - (1 - win)
            pc_["alt_rung_overs_sd_plus1_all_seasons"] = {"n": int(len(aa)), "win": round(float(win.mean()), 3),
                                                          "return": round(float(ret.mean()), 4),
                                                          "return_se": round(float(ret.std() / np.sqrt(len(aa))), 4)}
        res["props_check"][s] = pc_
        res["matched_main_lines"] = res.get("matched_main_lines", 0) + int(len(mm))
    # the rule: every measure better; holdout measures by 1 SE
    for s in STATS:
        mt, mh = res["mae"][s]["tuning"], res["mae"][s]["holdout"]
        b1, b2 = res["brier_vs_model"][s], res["brier_vs_books"][s]
        checks = {
            "mae_tuning_better": mt["with_minus_without"] < 0,
            "mae_holdout_1se": mh["with_minus_without"] < -mh["se"],
            "brier_vs_model_1se": b1["with_minus_without"] < -b1["se"],
            "brier_vs_books_1se": b2["with_grade_minus_books"] < -b2["se"],
        }
        res["kept"][s] = {"checks": checks, "kept": all(checks.values())}
    OUT.write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    run(sys.argv[1])
