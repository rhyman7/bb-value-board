"""P7 (Dec 3, 2026): the win chance on the game cards.

Plan: Project doc claude/plan-basketball-win-chance-scale-test-2026-12-03.md and its amendments,
both written before any scoring.

The cards show 1 / (1 + exp(-margin / 7.0)) (NBA) and / 6.5 (college), from the raw model margin.
Neither scale was fitted, and in the NBA the card's projection is the market-adjusted number, not
the raw margin. Versions:

  current   fixed scale on the raw model margin
  A         fixed scale on the card's projection       (college: identical to current)
  B         logistic scale fitted walk-forward (each season from the seasons before it), on the
            card's projection
  C         as B with a normal curve

The card's projection in past games: NBA, the closing spread where there is one (the live weight is
0), else the model margin; college, the blended model margin.

Measures, candidate minus current, tuning 2021-23 and holdout 2024-26, each league on its own:
Brier, log loss, and the largest calibration gap over ten equal bands (50+ games). A version goes to
the holdout only if better on all three tuning measures; kept only if better on all three holdout
measures, each by at least one standard error (paired, clustered by date; the gap's by a bootstrap
over dates). Tie-break: lower tuning log loss.

    python -m experiments.win_chance_scale_test          # writes experiments/out/win_chance_scale/
"""
from __future__ import annotations

import json
from math import erf, sqrt
from pathlib import Path

import numpy as np
import pandas as pd

from nbamodel import scoring

OUT = Path(__file__).resolve().parent / "out" / "win_chance_scale"
CACHE = Path(__file__).resolve().parent.parent / "data" / "cache" / "exp"
TUNE, HOLD = (2021, 2022, 2023), (2024, 2025, 2026)
FIXED = {"nba": 7.0, "cbb": 6.5}
EDGES = np.linspace(0, 1, 11)


def phi(x):
    return 0.5 * (1.0 + np.vectorize(erf)(np.asarray(x, float) / sqrt(2.0)))


def games(league):
    f = CACHE / f"p7_{league}.parquet"
    if f.exists():
        return pd.read_parquet(f)
    if league == "nba":
        from nbamodel import backtest
        g = backtest.run(2027, verbose=False)["games"]
        g = g[g.season <= 2026][["game_id", "season", "date", "margin", "m_margin", "close_spread"]].copy()
    else:
        from cbbmodel import backtest
        g = backtest.run(2026, verbose=False)["games"]
        g = g[g.season <= 2026][["game_id", "season", "date", "margin", "m_margin", "close_spread", "neutral"]].copy()
    f.parent.mkdir(parents=True, exist_ok=True)
    g.to_parquet(f)
    return g


def fit_scale(x, y, curve):
    """One-parameter fit of P(win) = curve(b * x), by maximum likelihood (golden-section on b)."""
    f = (lambda z: 1 / (1 + np.exp(-z))) if curve == "logistic" else phi

    def nll(b):
        p = np.clip(f(b * x), 1e-9, 1 - 1e-9)
        return -np.sum(y * np.log(p) + (1 - y) * np.log(1 - p))

    lo, hi = 0.01, 1.0
    gr = (sqrt(5) - 1) / 2
    c, d = hi - gr * (hi - lo), lo + gr * (hi - lo)
    for _ in range(80):
        if nll(c) < nll(d):
            hi = d
        else:
            lo = c
        c, d = hi - gr * (hi - lo), lo + gr * (hi - lo)
    return (lo + hi) / 2


def walk(df, col, curve):
    """Chance for every game from a scale fitted on all earlier seasons. Returns (chances, {season: b})."""
    f = (lambda z: 1 / (1 + np.exp(-z))) if curve == "logistic" else phi
    out = pd.Series(np.nan, index=df.index)
    bs = {}
    for s in sorted(df.season.unique()):
        tr = df[df.season < s].dropna(subset=[col])
        if tr.season.nunique() < 2:
            continue
        b = fit_scale(tr[col].to_numpy(float), (tr.margin > 0).to_numpy(float), curve)
        bs[int(s)] = round(float(b), 5)
        sel = df.season == s
        out[sel] = f(b * df.loc[sel, col].to_numpy(float))
    return out, bs


def max_gap(p, y):
    gaps = []
    idx = np.clip(np.digitize(p, EDGES[1:-1]), 0, 9)
    for k in range(10):
        m = idx == k
        if m.sum() >= 50:
            gaps.append(abs(p[m].mean() - y[m].mean()))
    return max(gaps) if gaps else float("nan")


def cluster_se(d, key):
    df = pd.DataFrame({"d": np.asarray(d, float), "k": np.asarray(key)})
    g = df.groupby("k").d.agg(["sum", "count"])
    n, m = len(df), len(g)
    r = g["sum"] - df.d.mean() * g["count"]
    return float(np.sqrt((r ** 2).sum() * m / (m - 1)) / n)


def compare(d, cand, cur):
    y = (d.margin > 0).to_numpy(float)
    pc, p0 = np.clip(d[cand].to_numpy(float), 1e-6, 1 - 1e-6), np.clip(d[cur].to_numpy(float), 1e-6, 1 - 1e-6)
    key = d.date.dt.strftime("%Y-%m-%d").to_numpy()
    db = (pc - y) ** 2 - (p0 - y) ** 2
    ll = lambda p: -(y * np.log(p) + (1 - y) * np.log(1 - p))
    dl = ll(pc) - ll(p0)
    rng = np.random.default_rng(20261203)
    days = np.unique(key)
    by = {k: np.where(key == k)[0] for k in days}
    boots = []
    for _ in range(500):
        ix = np.concatenate([by[k] for k in rng.choice(days, len(days))])
        boots.append(max_gap(pc[ix], y[ix]) - max_gap(p0[ix], y[ix]))
    return {"games": int(len(d)),
            "brier": {"current": float(((p0 - y) ** 2).mean()), "cand": float(((pc - y) ** 2).mean()), "diff": float(db.mean()),
                      "se": cluster_se(db, key), "murphy": scoring.murphy_pair(p0, pc, y)},
            "log_loss": {"current": float(ll(p0).mean()), "cand": float(ll(pc).mean()), "diff": float(dl.mean()), "se": cluster_se(dl, key)},
            "max_gap": {"current": float(max_gap(p0, y)), "cand": float(max_gap(pc, y)),
                        "diff": float(max_gap(pc, y) - max_gap(p0, y)), "se": float(np.nanstd(boots, ddof=1))}}


def better(m, by_se):
    k = 1.0 if by_se else 0.0
    return {x: bool(m[x]["diff"] < -k * m[x]["se"]) for x in ("brier", "log_loss", "max_gap")}


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    res = {"plan": "claude/plan-basketball-win-chance-scale-test-2026-12-03.md", "tuning": TUNE, "holdout": HOLD, "leagues": {}}
    for league in ("nba", "cbb"):
        g = games(league).sort_values(["date", "game_id"]).reset_index(drop=True)
        g["date"] = pd.to_datetime(g.date)
        g["card"] = g.close_spread.where(g.close_spread.notna(), g.m_margin) if league == "nba" else g.m_margin
        k = FIXED[league]
        g["p_current"] = 1 / (1 + np.exp(-g.m_margin / k))
        g["p_A"] = 1 / (1 + np.exp(-g.card / k))
        g["p_B"], bB = walk(g, "card", "logistic")
        g["p_C"], bC = walk(g, "card", "normal")
        g["p_market"], _ = walk(g, "close_spread", "logistic")
        lg = {"scales": {"fixed_points": k, "B_points_by_season": {s: round(1 / b, 2) for s, b in bB.items()},
                         "C_sd_by_season": {s: round(1 / b, 2) for s, b in bC.items()}}, "versions": {}, "accounting": []}
        for s in TUNE + HOLD:
            x = g[g.season == s]
            lg["accounting"].append({"season": s, "games": int(len(x)), "with_model_margin": int(x.m_margin.notna().sum()),
                                     "with_closing_spread": int(x.close_spread.notna().sum()),
                                     "scored": int(x[["p_current", "p_B", "p_C"]].notna().all(axis=1).sum())})
        ok = g[["p_current", "p_A", "p_B", "p_C"]].notna().all(axis=1)
        T, H = g[ok & g.season.isin(TUNE)], g[ok & g.season.isin(HOLD)]
        for name in ("A", "B", "C"):
            if league == "cbb" and name == "A":
                lg["versions"]["A"] = {"note": "identical to current: the college card shows the model margin"}
                continue
            mt = compare(T, f"p_{name}", "p_current")
            v = {"tuning": mt, "tuning_better": better(mt, False)}
            v["to_holdout"] = bool(all(v["tuning_better"].values()))
            if v["to_holdout"]:
                mh = compare(H, f"p_{name}", "p_current")
                v["holdout"], v["holdout_better_by_1se"] = mh, better(mh, True)
                v["passes"] = bool(all(v["holdout_better_by_1se"].values()))
            else:
                v["passes"] = False
            lg["versions"][name] = v
            print(f"{league} {name}: tuning brier {mt['brier']['diff']:+.5f} ll {mt['log_loss']['diff']:+.5f} gap {mt['max_gap']['diff']:+.4f}"
                  f" -> {'holdout' if v['to_holdout'] else 'stops'}", end="")
            if v["to_holdout"]:
                h = v["holdout"]
                print(f" | holdout brier {h['brier']['diff']:+.5f} ({h['brier']['se']:.5f}) ll {h['log_loss']['diff']:+.5f} ({h['log_loss']['se']:.5f}) "
                      f"gap {h['max_gap']['diff']:+.4f} ({h['max_gap']['se']:.4f}) passes {v['passes']}", end="")
            print()
        passed = [n for n, v in lg["versions"].items() if v.get("passes")]
        lg["kept"] = min(passed, key=lambda n: lg["versions"][n]["tuning"]["log_loss"]["cand"]) if passed else None
        # the market beside it (reported): a walk-forward logistic fit on the closing spread, where there is one
        mk = g[ok & g.p_market.notna()]
        lg["market_reported"] = {}
        for label, seasons in (("tuning", TUNE), ("holdout", HOLD)):
            x = mk[mk.season.isin(seasons)]
            if len(x) >= 200:
                y = (x.margin > 0).to_numpy(float)
                lg["market_reported"][label] = {"games": int(len(x)), **{c: round(float(((x[c] - y) ** 2).mean()), 5)
                                                                        for c in ("p_market", "p_current", "p_A", "p_B", "p_C")}}
        res["leagues"][league] = lg
        print(league, "kept:", lg["kept"], "| scales", lg["scales"])
    (OUT / "results.json").write_text(json.dumps(res, indent=1, default=lambda o: o.item() if hasattr(o, "item") else str(o)))


if __name__ == "__main__":
    main()
