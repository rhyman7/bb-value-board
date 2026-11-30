"""Pre-set test: the threes opponent adjustment pulled further toward average (CFB/NFL Model project doc
`claude/plan-nba-threes-opponent-shrink-test-2026-11-30.md`, rule written before this run).

    python -m experiments.threes_opp_shrink_test /path/to/prop-ladder/data/history
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from nbamodel import players as P, propprob
from experiments import matchup_grade_test as G

KS = [20, 30, 40, 60]
OUT = Path(__file__).resolve().parent.parent / "docs" / "nba" / "threes_opp_shrink_test.json"
_orig = P.State.opp_factor


def walk_with(k_threes):
    """The board's walk with the threes shrink set to k_threes (others unchanged)."""
    def opp_factor(self, tid, stat):
        if stat != "threes" or k_threes is None:
            return _orig(self, tid, stat)
        g = self.league["games"]
        if not g:
            return 1.0
        lg = self.league[stat] / g
        a = self.allowed[tid]
        return (a[stat] + lg * k_threes) / ((a["games"] + k_threes) * lg)
    P.State.opp_factor = opp_factor
    try:
        x = P.project(P.walk(list(range(2020, 2027))), P.load_params())
    finally:
        P.State.opp_factor = _orig
    x = x[(x.season >= 2021) & x.a_threes.notna()]
    return x.set_index(["game_id", "athlete_id"])


def run(hist_dir):
    base = walk_with(None)
    res = {"rule": "claude/plan-nba-threes-opponent-shrink-test-2026-11-30.md", "tuning_mae_by_k": {}, "mae": {},
           "brier_vs_today": {}, "props_check": {}, "kept": {}}
    cands = {}
    tune = base.season.isin(G.TUNE)
    for k in KS:
        c = walk_with(k)
        cands[k] = c.p_threes.reindex(base.index)
        res["tuning_mae_by_k"][k] = round(float((base.a_threes - cands[k])[tune].abs().mean()), 5)
    res["tuning_mae_by_k"]["10 (today)"] = round(float((base.a_threes - base.p_threes)[tune].abs().mean()), 5)
    k_best = min(KS, key=lambda k: res["tuning_mae_by_k"][k])
    res["k"] = k_best
    b = base.reset_index()
    b["c_threes"] = cands[k_best].to_numpy()
    for name, ss in (("tuning", G.TUNE), ("holdout", G.HOLD)):
        h = b[b.season.isin(ss)]
        diff = (h.a_threes - h.c_threes).abs() - (h.a_threes - h.p_threes).abs()
        m, se, n = G.clustered(diff.to_numpy(), h.game_id.to_numpy())
        res["mae"][name] = {"with_minus_without": round(m, 6), "se": round(se, 6), "n": n}
    main, _ = G.load_props(hist_dir)
    b["key"] = b.name.map(G.norm)
    b["date"] = pd.to_datetime(b.date).dt.normalize()
    mm = main[main.stat == "threes"].merge(b[["key", "date", "a_threes", "p_threes", "c_threes"]], on=["key", "date"])
    mm = mm[~np.isclose(mm.line, np.round(mm.line)) | (mm.a_threes != mm.line)]
    mm["over"] = (mm.a_threes > mm.line).astype(float)
    k = propprob.load()["threes"]
    pb = propprob.chances(mm.p_threes.to_numpy(), mm.line.to_numpy(), k)
    pc = propprob.chances(mm.c_threes.to_numpy(), mm.line.to_numpy(), k)
    pb_, pc_ = pb[0] / (pb[0] + pb[1]), pc[0] / (pc[0] + pc[1])
    m, se, n = G.clustered(((pc_ - mm.over) ** 2 - (pb_ - mm.over) ** 2).to_numpy(), mm.event_id.to_numpy())
    res["brier_vs_today"] = {"with_minus_without": round(m, 6), "se": round(se, 6), "n": n}
    mm["chg"] = mm.c_threes / mm.p_threes - 1
    for se_, h in mm.groupby("season"):
        def rec(df, side):
            if not len(df):
                return {"n": 0}
            win = df.over if side == "o" else 1 - df.over
            dec = np.maximum(G.amer_dec(df[f"draftkings_{side}"]), G.amer_dec(df[f"fanduel_{side}"]))
            ret = win * (dec - 1) - (1 - win)
            return {"n": int(len(df)), "win": round(float(win.mean()), 3), "return": round(float(ret.mean()), 3),
                    "return_se": round(float(ret.std() / np.sqrt(len(df))), 3)}
        res["props_check"][int(se_)] = {"overs_lowered_3pct": rec(h[h.chg <= -.03], "o"),
                                        "unders_raised_3pct": rec(h[h.chg >= .03], "u"),
                                        "all_overs": rec(h, "o"), "all_unders": rec(h, "u")}
    res["change_spread"] = {"sd": round(float((b.c_threes / b.p_threes - 1).std()), 4)}
    checks = {"mae_tuning_better": res["mae"]["tuning"]["with_minus_without"] < 0,
              "mae_holdout_1se": res["mae"]["holdout"]["with_minus_without"] < -res["mae"]["holdout"]["se"],
              "brier_holdout_1se": m < -se}
    res["kept"] = {"checks": checks, "kept": all(checks.values())}
    OUT.write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    run(sys.argv[1])
