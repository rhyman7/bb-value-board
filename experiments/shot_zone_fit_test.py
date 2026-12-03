"""Pre-set test: NBA shot-zone fit in the points and threes projections (CFB/NFL Model project doc
`claude/plan-nba-shot-zone-fit-test-2026-11-30.md`, rule written before this run).

Baseline = the board as live: projection, points x matchup grade ** 0.15. Candidate = baseline x
(1 + fit) ** delta, delta per stat fitted on 2020-21 to 2022-23, scored on 2023-24 to 2025-26.

    python -m experiments.shot_zone_fit_test /path/to/prop-ladder/data/history
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from nbamodel import players as P, propprob, shotzones as Z, matchup as M
from experiments import matchup_grade_test as G

TUNE, HOLD = G.TUNE, G.HOLD
THREES = ["c3_l", "c3_r", "w3_l", "top3", "w3_r"]
VAL = {z: (3 if z in THREES else 2) for z in Z.ZONES}
OUT = Path(__file__).resolve().parent.parent / "docs" / "nba" / "shot_zone_fit_test.json"


def fits(g):
    """points and threes fit for every row, season by season, from shots before the game."""
    out = []
    prev = None
    for season in range(2020, 2027):
        sh = Z.shots(season)
        sh["att"] = 1.0
        t = g[g.season == season].copy()
        if len(t) and prev is not None:
            mix_src = pd.concat([prev, sh])
            lg_prev = prev.groupby("zone").made.mean()
            w, f, L = {}, {}, {}
            for z in Z.ZONES:
                sz, mz = sh[sh.zone == z], mix_src[mix_src.zone == z]
                d = G.before(t, sz, ["opp_id"], ["att", "made"])
                lg = G.before(t.assign(k=0), sz.assign(k=0), ["k"], ["att", "made"])
                L[z] = (lg.made / lg.att.replace(0, np.nan)).fillna(lg_prev.get(z, 0.4)).to_numpy()
                f[z] = ((d.made + L[z] * Z.K_FG) / (d.att + Z.K_FG)).to_numpy()
                w[z] = G.before(t, mz, ["athlete_id"], ["att"]).att.to_numpy()
            tot = sum(w[z] for z in Z.ZONES)
            num = sum(w[z] * f[z] * VAL[z] for z in Z.ZONES)
            den = sum(w[z] * L[z] * VAL[z] for z in Z.ZONES)
            t["fit_points"] = np.where((tot >= 20) & (den > 0), num / np.where(den > 0, den, 1) - 1, 0.0)
            w3 = sum(w[z] for z in THREES)
            n3 = sum(w[z] * f[z] for z in THREES)
            d3 = sum(w[z] * L[z] for z in THREES)
            t["fit_threes"] = np.where((tot >= 20) & (w3 > 0) & (d3 > 0), n3 / np.where(d3 > 0, d3, 1) - 1, 0.0)
            out.append(t)
        prev = sh
    return pd.concat(out)


def run(hist_dir):
    params = P.load_params()
    x = P.walk(list(range(2020, 2027)))
    x = P.project(x, params)
    x = x[x.season >= 2021]
    g = G.grades(x)
    g = g[g.a_points.notna()].copy()
    g["b_points"] = g.p_points * g.g_points ** M.APPLY["points"]
    g["b_threes"] = g.p_threes
    g = fits(g)
    res = {"rule": "claude/plan-nba-shot-zone-fit-test-2026-11-30.md", "delta": {}, "fit_spread": {}, "mae": {},
           "brier_vs_baseline": {}, "props_check": {}, "kept": {}}
    for s in ("points", "threes"):
        fc = f"fit_{s}"
        res["fit_spread"][s] = {"sd": round(float(g[fc].std()), 4), "p5": round(float(g[fc].quantile(.05)), 4),
                                "p95": round(float(g[fc].quantile(.95)), 4), "zero_share": round(float((g[fc] == 0).mean()), 3)}
        t = g[g.season.isin(TUNE)]
        best = None
        for dl in np.arange(0, 3.01, 0.1):
            e = float(((t[f"a_{s}"] - t[f"b_{s}"] * (1 + t[fc]) ** dl) ** 2).mean())
            if best is None or e < best[0]:
                best = (e, round(float(dl), 1))
        res["delta"][s] = best[1]
        g[f"c_{s}"] = g[f"b_{s}"] * (1 + g[fc]) ** best[1]
        res["mae"][s] = {}
        for name, ss in (("tuning", TUNE), ("holdout", HOLD)):
            h = g[g.season.isin(ss)]
            diff = (h[f"a_{s}"] - h[f"c_{s}"]).abs() - (h[f"a_{s}"] - h[f"b_{s}"]).abs()
            m, se, n = G.clustered(diff.to_numpy(), h.game_id.to_numpy())
            res["mae"][s][name] = {"with_minus_without": round(m, 5), "se": round(se, 5), "n": n}
    main, _ = G.load_props(hist_dir)
    g["key"] = g.name.map(G.norm)
    g["date"] = pd.to_datetime(g.date).dt.normalize()
    k = propprob.load()
    for s in ("points", "threes"):
        mm = main[main.stat == s].merge(g[["key", "date", "game_id", f"a_{s}", f"b_{s}", f"c_{s}", f"fit_{s}"]], on=["key", "date"])
        mm = mm[~np.isclose(mm.line, np.round(mm.line)) | (mm[f"a_{s}"] != mm.line)]
        mm["over"] = (mm[f"a_{s}"] > mm.line).astype(float)
        pb = propprob.chances(mm[f"b_{s}"].to_numpy(), mm.line.to_numpy(), k[s])
        pc = propprob.chances(mm[f"c_{s}"].to_numpy(), mm.line.to_numpy(), k[s])
        pb_ = pb[0] / (pb[0] + pb[1]); pc_ = pc[0] / (pc[0] + pc[1])
        diff = (pc_ - mm.over) ** 2 - (pb_ - mm.over) ** 2
        m, se, n = G.clustered(diff.to_numpy(), mm.event_id.to_numpy())
        res["brier_vs_baseline"][s] = {"with_minus_without": round(m, 6), "se": round(se, 6), "n": n}
        pcs = {}
        for se_, h in mm.groupby("season"):
            def rec(df, side):
                if not len(df):
                    return {"n": 0}
                win = df.over if side == "o" else 1 - df.over
                dec = np.maximum(G.amer_dec(df[f"draftkings_{side}"]), G.amer_dec(df[f"fanduel_{side}"]))
                ret = win * (dec - 1) - (1 - win)
                return {"n": int(len(df)), "win": round(float(win.mean()), 3), "return": round(float(ret.mean()), 3),
                        "return_se": round(float(ret.std() / np.sqrt(len(df))), 3)}
            pcs[int(se_)] = {"overs_fit_plus5": rec(h[h[f"fit_{s}"] >= .05], "o"),
                             "unders_fit_minus5": rec(h[h[f"fit_{s}"] <= -.05], "u"),
                             "all_overs": rec(h, "o"), "all_unders": rec(h, "u")}
        res["props_check"][s] = pcs
        mt, mh, b = res["mae"][s]["tuning"], res["mae"][s]["holdout"], res["brier_vs_baseline"][s]
        checks = {"mae_tuning_better": mt["with_minus_without"] < 0,
                  "mae_holdout_1se": mh["with_minus_without"] < -mh["se"],
                  "brier_holdout_1se": b["with_minus_without"] < -b["se"]}
        res["kept"][s] = {"checks": checks, "kept": all(checks.values())}
    OUT.write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    run(sys.argv[1])
