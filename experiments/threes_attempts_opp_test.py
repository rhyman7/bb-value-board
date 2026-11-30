"""Pre-set test: the threes opponent adjustment built from three-point attempts allowed (CFB/NFL Model
project doc `claude/plan-nba-threes-attempts-opponent-test-2026-11-30.md`, rule written before this run).

    python -m experiments.threes_attempts_opp_test /path/to/prop-ladder/data/history
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from nbamodel import players as P, propprob
from experiments import matchup_grade_test as G

WEIGHTS = [0.5, 1.0, 1.5, 2.0]
OUT = Path(__file__).resolve().parent.parent / "docs" / "nba" / "threes_attempts_opp_test.json"


def walk(attempts: bool):
    o_clean, o_add, o_opp = P.clean_box, P.State.add_game, P.State.opp_factor

    def clean_box(p):
        tpa = pd.to_numeric(p.get("three_point_field_goals_attempted"), errors="coerce").fillna(0.0)
        out = o_clean(p.assign(_tpa=tpa))
        # o_clean keeps only its own columns: bring attempts back by row order of the kept rows
        q = p.assign(_tpa=tpa)
        q = q[pd.to_numeric(q.minutes, errors="coerce").fillna(0) > 0].dropna(subset=["athlete_id"])
        q = q.assign(game_id=q.game_id.astype(str), athlete_id=q.athlete_id.astype(int))
        return out.merge(q[["game_id", "athlete_id", "_tpa"]].drop_duplicates(["game_id", "athlete_id"]),
                         on=["game_id", "athlete_id"], how="left").fillna({"_tpa": 0.0})

    def add_game(self, gp):
        o_add(self, gp)
        for tid, tp in gp.groupby("team_id"):
            opp = int(tp.opponent_team_id.iloc[0])
            v = float(tp["_tpa"].sum())
            self.allowed[opp]["_tpa"] += v
            self.league["_tpa"] += v

    def opp_factor(self, tid, stat):
        if stat != "threes":
            return o_opp(self, tid, stat)
        g = self.league["games"]
        if not g:
            return 1.0
        lg = self.league["_tpa"] / g
        a = self.allowed[tid]
        return (a["_tpa"] + lg * P.OPP_GAMES) / ((a["games"] + P.OPP_GAMES) * lg) if lg > 0 else 1.0

    if attempts:
        P.clean_box, P.State.add_game, P.State.opp_factor = clean_box, add_game, opp_factor
    try:
        x = P.project(P.walk(list(range(2020, 2027))), P.load_params())
    finally:
        P.clean_box, P.State.add_game, P.State.opp_factor = o_clean, o_add, o_opp
    x = x[(x.season >= 2021) & x.a_threes.notna()]
    return x.set_index(["game_id", "athlete_id"])


def run(hist_dir):
    base = walk(False)
    att = walk(True).reindex(base.index)
    beta = P.load_params()["beta"]["threes"]
    res = {"rule": "claude/plan-nba-threes-attempts-opponent-test-2026-11-30.md", "today_weight": beta,
           "tuning_mae_by_weight": {}, "mae": {}, "brier_vs_today": {}, "props_check": {}}
    tune = base.season.isin(G.TUNE)
    res["tuning_mae_by_weight"]["today (makes, 1.0)"] = round(float((base.a_threes - base.p_threes)[tune].abs().mean()), 5)
    res["factor_spread"] = {"makes_sd": round(float(base.opp_threes.std()), 4), "attempts_sd": round(float(att.opp_threes.std()), 4)}
    cand = {}
    for w in WEIGHTS:
        cand[w] = att.p_threes * att.opp_threes ** (w - beta)      # p already carries opp ** beta
        res["tuning_mae_by_weight"][w] = round(float((base.a_threes - cand[w])[tune].abs().mean()), 5)
    w_best = min(WEIGHTS, key=lambda w: res["tuning_mae_by_weight"][w])
    res["weight"] = w_best
    b = base.reset_index()
    b["c_threes"] = cand[w_best].to_numpy()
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
    mm["chg"] = mm.c_threes / mm.p_threes.where(mm.p_threes > 0) - 1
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
    pos = b.p_threes > 0
    res["change_spread"] = {"sd": round(float((b.c_threes[pos] / b.p_threes[pos] - 1).std()), 4)}
    checks = {"mae_tuning_better": res["mae"]["tuning"]["with_minus_without"] < 0,
              "mae_holdout_1se": res["mae"]["holdout"]["with_minus_without"] < -res["mae"]["holdout"]["se"],
              "brier_holdout_1se": m < -se}
    res["kept"] = {"checks": checks, "kept": all(checks.values())}
    OUT.write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    run(sys.argv[1])
