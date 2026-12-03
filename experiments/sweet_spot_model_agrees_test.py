"""Pre-set test: does requiring the NBA model to agree turn Prop Ladder's NBA sweet spot positive?

Rule written before this run: CFB/NFL Model project doc
`claude/plan-nba-sweet-spot-model-agrees-test-2026-11-30.md` (Nov 30, 2026, 2:40 PM ET).

Plays: Prop Ladder's 9-book number on its past ladders (prop-ladder data/history, rebuilt into graded
rungs by prop-ladder scripts/backtest/pl_backtest.py), DraftKings or FanDuel, edge 3-5%, price -100 to
-499, the books' 2+ rule, pushes out. Data rules fixed beforehand: DK/FD more than 15 implied points apart
on the same side dropped; DraftKings NBA December 2023 dropped; players with no projection row dropped.

Projections: nbamodel.players walk-forward (settings tuned 2020-21 to 2022-23), WITHOUT the two provisional
changes of Nov 30 (threes from attempts allowed, matchup grade). Combos are sums of the parts.

Versions: A(c) projection clears the rung by c (over: proj >= line*(1+c); under: proj <= line*(1-c)),
c in 0, .05, .10, .20, .30. B(d) model chance for the side (propprob) >= DK/FD implied + d, d in 0, .03,
single stats only. One version, chosen on tuning (2023-24 + 2024-25) among versions with 300+ plays,
return > 0 and > Today: highest return - 2 SE. Holdout 2025-26.

Per piece (points, rebounds, assists, threes, combos) and all together, four measures, all must pass:
 1 tuning return > 0; 2 tuning return > Today's; 3 holdout return above the dropped plays by 1+ SE
 (clustered by game); 4 holdout return > 0 by 2+ SE on 100+ plays.

    python -m experiments.sweet_spot_model_agrees_test RUNGS_DIR PROP_LADDER_DIR
"""
from __future__ import annotations

import glob
import json
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from nbamodel import players as P, propprob
from experiments.matchup_grade_test import norm

OUT = Path(__file__).resolve().parent.parent / "docs" / "nba" / "sweet_spot_model_agrees_test.json"
TUNE, HOLD = ["2024", "2025"], ["2026"]
SINGLE = {"points": "points", "rebounds": "rebounds", "assists": "assists", "threePointersMade": "threes"}
COMBO = {"points+rebounds": ["points", "rebounds"], "points+assists": ["points", "assists"],
         "rebounds+assists": ["rebounds", "assists"], "points+rebounds+assists": ["points", "rebounds", "assists"]}
PIECES = ["points", "rebounds", "assists", "threes", "combos"]
VERSIONS = [("A", c) for c in (0.0, 0.05, 0.10, 0.20, 0.30)] + [("B", d) for d in (0.0, 0.03)]


def imp(a):
    a = np.asarray(a, float)
    return np.where(a > 0, 100 / (a + 100), -a / (-a + 100))


def payout(a):
    a = np.asarray(a, float)
    return np.where(a > 0, a / 100, 100 / -a)


# ---- projections ------------------------------------------------------------------------------

def projections(attempts: bool) -> pd.DataFrame:
    """Walk-forward projections for 2023-24 to 2025-26; attempts=False turns off the Nov 30 threes change."""
    orig = P.State.__init__

    def init(self, *a, **k):
        orig(self, *a, **k)
        if not attempts:
            self.threes_by_attempts = False

    P.State.__init__ = init
    try:
        x = P.project(P.walk(list(range(2020, 2027))), P.load_params())
    finally:
        P.State.__init__ = orig
    x = x[(x.season >= 2024) & x.a_points.notna()].copy()
    x["key"] = x.name.map(norm)
    x["d"] = pd.to_datetime(x.date).dt.strftime("%Y-%m-%d")
    x = x.drop_duplicates(["key", "d"], keep=False)       # same name twice on a date: ambiguous, dropped
    return x.set_index(["key", "d"])[[f"p_{s}" for s in P.STATS]]


# ---- plays ------------------------------------------------------------------------------------

def load_rungs(rungs_dir):
    cols = ["season", "event", "date", "player", "stat", "line", "po", "n", "dko", "dku", "fdo", "fdu", "actual"]
    r = pd.concat([pd.read_parquet(f, columns=cols) for f in sorted(glob.glob(f"{rungs_dir}/NBA_rungs_*.parquet"))],
                  ignore_index=True)
    r["season"] = r.season.astype(str)
    r = r[r.stat.isin(list(SINGLE) + list(COMBO))].reset_index(drop=True)   # modeled stats only
    # main line per prop (as in prop-ladder pl_fix_test.load): a rung DK or FD posts both sides of, nearest 50%
    two = []
    for b in ("dk", "fd"):
        io, iu = imp(r[b + "o"].fillna(-110)), imp(r[b + "u"].fillna(-110))
        two.append(np.where(r[b + "o"].notna() & r[b + "u"].notna(), io / (io + iu), np.nan))
    with np.errstate(all="ignore"):
        pb = np.nanmean(np.vstack(two), axis=0)
    gap = np.abs(np.where(np.isnan(pb), r.po, pb) - 0.5) + np.where(np.isnan(pb), 1, 0)
    key = r.event + "|" + r.player.fillna("") + "|" + r.stat
    order = np.argsort(gap, kind="stable")
    first = pd.DataFrame({"key": key.to_numpy()[order], "line": r.line.to_numpy()[order]}).groupby("key").line.first()
    r["is_main"] = r.line.to_numpy() == key.map(first).to_numpy()
    return r


def plays(r, pcol="po"):
    r = r[r.actual.notna() & (r.n >= 2)]
    out = []
    for side in ("o", "u"):
        for bk in ("dk", "fd"):
            x = r[r[bk + side].between(-499, -100)].copy()      # sweet-spot prices only (saves memory)
            x["side"], x["book"], x["price"] = side, bk, x[bk + side].astype(float)
            other = "fd" if bk == "dk" else "dk"
            x["other_imp"] = imp(x[other + side].fillna(np.nan))
            x["true"] = x[pcol] if side == "o" else 1 - x[pcol]
            x["edge"] = x["true"] - imp(x.price)
            win = (x.actual > x.line) if side == "o" else (x.actual < x.line)
            x = x[x.actual != x.line]
            x["win"] = win[x.index].astype(float)
            x["ret"] = np.where(x.win > 0, payout(x.price), -1.0)
            out.append(x)
    p = pd.concat(out, ignore_index=True)
    p = p[(p.edge >= 0.03) & (p.edge < 0.05) & (p.price <= -100) & (p.price >= -499)]
    # data rules fixed beforehand
    bad = p.other_imp.notna() & ((imp(p.price) - p.other_imp).abs() > 0.15)
    dec23 = (p.book == "dk") & p.date.astype(str).str.startswith("2023-12")
    return p[~bad & ~dec23].copy()


def attach(p, proj):
    p = p[p.stat.isin(list(SINGLE) + list(COMBO))].copy()
    p["key"] = p.player.fillna("").str.replace(r"\s*\([^)]*\)\s*$", "", regex=True).map(norm)
    idx = pd.MultiIndex.from_arrays([p.key, p.date.astype(str)])
    pr = proj.reindex(idx)
    proj_val = np.full(len(p), np.nan)
    for st, s in SINGLE.items():
        m = (p.stat == st).to_numpy()
        proj_val[m] = pr[f"p_{s}"].to_numpy()[m]
    for st, parts in COMBO.items():
        m = (p.stat == st).to_numpy()
        proj_val[m] = sum(pr[f"p_{s}"].to_numpy() for s in parts)[m]
    p["proj"] = proj_val
    p["piece"] = p.stat.map({**{k: v for k, v in SINGLE.items()}, **{k: "combos" for k in COMBO}})
    p = p[p.proj.notna()].copy()
    # model chance for the side (singles only), pushes excluded as in the threes test
    k = propprob.load()
    p["mchance"] = np.nan
    for st, s in SINGLE.items():
        m = (p.stat == st).to_numpy()
        if not m.any():
            continue
        po, pu, _ = propprob.chances(p.proj.to_numpy()[m], p.line.to_numpy()[m], k[s])
        pov = po / np.maximum(po + pu, 1e-12)
        p.loc[m, "mchance"] = np.where(p.side.to_numpy()[m] == "o", pov, 1 - pov)
    return p


def agrees(p, v):
    kind, t = v
    if kind == "A":
        return np.where(p.side == "o", p.proj >= p.line * (1 + t), p.proj <= p.line * (1 - t))
    return (p.mchance.notna() & (p.mchance >= imp(p.price) + t)).to_numpy()


# ---- statistics -------------------------------------------------------------------------------

def roi(d):
    if len(d) == 0:
        return {"n": 0, "roi": None, "se": None}
    y, g = d.ret.to_numpy(), d.event.to_numpy()
    m = y.mean()
    s = pd.DataFrame({"r": y - m, "g": g}).groupby("g").r.sum()
    se = float(np.sqrt((s ** 2).sum()) / len(y))
    return {"n": int(len(y)), "games": int(d.event.nunique()), "roi": round(float(m), 4), "se": round(se, 4),
            "win": round(float(d.win.mean()), 4)}


def kept_vs_dropped(d, keep):
    """Return of kept plays minus dropped plays, clustered-by-game SE (OLS on [1, kept])."""
    y = d.ret.to_numpy()
    x = np.asarray(keep, float)
    if x.sum() == 0 or x.sum() == len(x):
        return {"diff": None, "se": None}
    X = np.column_stack([np.ones_like(x), x])
    XtX_inv = np.linalg.inv(X.T @ X)
    b = XtX_inv @ X.T @ y
    e = y - X @ b
    meat = np.zeros((2, 2))
    for _, ix in pd.Series(np.arange(len(y))).groupby(d.event.to_numpy()):
        s = X[ix.to_numpy()].T @ e[ix.to_numpy()]
        meat += np.outer(s, s)
    V = XtX_inv @ meat @ XtX_inv
    return {"diff": round(float(b[1]), 4), "se": round(float(np.sqrt(V[1, 1])), 4)}


def name(v):
    return f"{v[0]}({v[1]:g})"


def run(rungs_dir, pl_dir):
    rungs = load_rungs(rungs_dir)
    base = plays(rungs)
    del rungs
    proj = projections(attempts=False)
    p = attach(base, proj)
    res = {"rule": "claude/plan-nba-sweet-spot-model-agrees-test-2026-11-30.md",
           "counts": {"sweet_spot_all_stats_after_data_rules": int(len(base)),
                      "note": "rungs loaded for modeled stats only",
                      "with_projection": int(len(p))}}
    tune, hold = p[p.season.isin(TUNE)], p[p.season.isin(HOLD)]

    # ---- choose the version on tuning
    t_today = roi(tune)
    cands = {}
    for v in VERSIONS:
        r = roi(tune[agrees(tune, v)])
        r["lower"] = round(r["roi"] - 2 * r["se"], 4) if r["n"] else None
        r["qualifies"] = bool(r["n"] >= 300 and r["roi"] > 0 and r["roi"] > t_today["roi"])
        cands[name(v)] = r
    res["tuning_today"] = t_today
    res["tuning_versions"] = cands
    q = [v for v in VERSIONS if cands[name(v)]["qualifies"]]
    chosen = max(q, key=lambda v: cands[name(v)]["lower"]) if q else None
    res["chosen"] = name(chosen) if chosen else None

    # ---- measures per piece (the holdout is read only if a version was chosen)
    def measures(sub_t, sub_h, v):
        kt = agrees(sub_t, v)
        out = {"tuning_today": roi(sub_t), "tuning_filtered": roi(sub_t[kt])}
        m1 = out["tuning_filtered"]["n"] > 0 and out["tuning_filtered"]["roi"] > 0
        m2 = out["tuning_filtered"]["n"] > 0 and out["tuning_filtered"]["roi"] > out["tuning_today"]["roi"]
        kh = agrees(sub_h, v)
        out["holdout_today"] = roi(sub_h)
        out["holdout_filtered"] = roi(sub_h[kh])
        out["holdout_dropped"] = roi(sub_h[~kh])
        out["holdout_kept_minus_dropped"] = kept_vs_dropped(sub_h, kh)
        kd = out["holdout_kept_minus_dropped"]
        m3 = kd["diff"] is not None and kd["diff"] > kd["se"]
        hf = out["holdout_filtered"]
        m4 = hf["n"] >= 100 and hf["roi"] > 2 * hf["se"]
        out["checks"] = {"1_tuning_above_0": bool(m1), "2_tuning_above_today": bool(m2),
                         "3_holdout_above_dropped_1se": bool(m3), "4_holdout_signal_2se_100": bool(m4)}
        out["passes"] = all(out["checks"].values())
        return out

    res["pieces"] = {}
    if chosen:
        res["all_pieces"] = measures(tune, hold, chosen)
        for pc in PIECES:
            if chosen[0] == "B" and pc == "combos":
                res["pieces"][pc] = "not judged (no model chance for combos)"
                continue
            res["pieces"][pc] = measures(tune[tune.piece == pc], hold[hold.piece == pc], chosen)

    # ---- reported, not judged
    rep = {}
    if chosen:
        kh = agrees(hold, chosen)
        k_ = hold[kh]
        rep["by_side"] = {s: roi(k_[k_.side == s]) for s in ("o", "u")}
        rep["by_book"] = {b: roi(k_[k_.book == b]) for b in ("dk", "fd")}
        rep["calibration_holdout_filtered"] = {"hit": round(float(k_.win.mean()), 4) if len(k_) else None,
                                               "nine_book_true": round(float(k_["true"].mean()), 4) if len(k_) else None,
                                               "implied": round(float(imp(k_.price).mean()), 4) if len(k_) else None,
                                               "model_chance_singles": round(float(k_.mchance.mean()), 4) if k_.mchance.notna().any() else None}
        rep["main_vs_alternate"] = {"main": roi(k_[k_.is_main == True]), "alternate": roi(k_[k_.is_main != True])}
        # every version on the holdout, for the record (not used to choose anything)
        rep["holdout_every_version"] = {name(v): roi(hold[agrees(hold, v)]) for v in VERSIONS}
        # live model (with the Nov 30 threes change; the matchup grade is not in players.py)
        live = attach(base, projections(attempts=True))
        lt, lh = live[live.season.isin(TUNE)], live[live.season.isin(HOLD)]
        rep["live_model"] = {"tuning": roi(lt[agrees(lt, chosen)]), "holdout": roi(lh[agrees(lh, chosen)])}
        # Fixed page's NBA number (v3) instead of the 9-book number
        try:
            sys.path.insert(0, os.path.join(pl_dir, "scripts", "backtest"))
            os.environ["OUT_DIR"] = rungs_dir
            import pl_fix_test as F
            import pl_margin_test as M
            F.OUT = rungs_dir
            fr = F.load("NBA").reset_index(drop=True)
            fr["today"] = fr.po
            fr["v3"], _ = M.v3(fr, fr.season.isin(F.TUNE["NBA"]))
            fp = attach(plays(fr.assign(po=fr.v3)), proj)
            ft, fh = fp[fp.season.isin(TUNE)], fp[fp.season.isin(HOLD)]
            rep["fixed_v3"] = {"tuning_today": roi(ft), "tuning_filtered": roi(ft[agrees(ft, chosen)]),
                               "holdout_today": roi(fh), "holdout_filtered": roi(fh[agrees(fh, chosen)])}
        except Exception as e:      # reported only
            rep["fixed_v3"] = f"not run: {e!r}"
    res["reported"] = rep
    OUT.write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1))
    return res


if __name__ == "__main__":
    run(sys.argv[1], sys.argv[2])
