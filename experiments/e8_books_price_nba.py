"""Pre-set test (Dec 5, 2026, fix E8), NBA piece P5: the books' no-vig chance, or a capped blend
toward the model, as the prop-pick chance, instead of today's 0.3 x model + 0.7 x market.

    python -m experiments.e8_books_price_nba

Plan, written before any run: Project doc claude/plan-e8-books-price-props-2026-12-05.md (the
football pieces are rhyman7/fb-value-board experiments/e8_books_price_test.py).

  current  0.3 x model + 0.7 x A (nbamodel/proppicks.py; weight in docs/nba/prop_dist.json)
  A        market no-vig over chance: power method (proppicks.no_vig_power) on the median decimal over/under prices
  B        A + clip(0.2 x (model - A), +-3 points); legs more than 25 points apart stay at A
Model: the board's projection (nbamodel/players walk-forward) and the live spreads k
(docs/nba/prop_dist.json, read only, never written here), chance of the over given no push.

Tuning: past props (data/odds/nba_props.csv.gz, every book 60 minutes before tip) for 2024-25 and
2025-26 (w = 0.3 was fit on 2023-24). 6 measures: Brier, all four stats, each season (2); per stat,
both seasons pooled (4). A version goes to the holdout only if better than current on all 6;
tie-break B if its pooled Brier beats A's by >= 1 SE, else A. Holdout: games tipped from Dec 6,
2026, read in January, not here. SEs clustered by game (date and player's team are not in the
quotes, so the cluster is the event). Props check reported: sides 2+ points over the best
US-regulated price's break-even, record and flat return.

Writes experiments/out/e8_books_price_nba.json. Changes nothing on the board.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from nbamodel import players as P, propprob
from oddsapi.prop_history import PATH
from oddsapi.props import MARKETS, _norm

OUT = Path(__file__).resolve().parent / "out" / "e8_books_price_nba.json"
OFFSHORE = {"betonlineag", "bovada", "mybookieag"}
W, CAP, CONFLICT, EV_MIN = 0.2, 0.03, 0.25, 0.02
SEASONS = [2025, 2026]


def cl(d, game):
    s = pd.DataFrame({"d": np.asarray(d, float), "g": np.asarray(game)}).dropna()
    t = s.groupby("g").d.agg(["sum", "count"])
    n, m = len(s), len(t)
    r = t["sum"] - s.d.mean() * t["count"]
    return float(s.d.mean()), (float(np.sqrt((r ** 2).sum() * m / (m - 1)) / n) if m > 1 else float("nan")), n


def murphy(pc, pn, y, edges=np.linspace(0, 1, 11)):
    def one(p):
        b = np.clip(np.digitize(p, edges[1:-1]), 0, len(edges) - 2)
        ybar = y.mean()
        rel = res = 0.0
        for k in np.unique(b):
            m = b == k
            rel += m.sum() * (p[m].mean() - y[m].mean()) ** 2
            res += m.sum() * (y[m].mean() - ybar) ** 2
        return {"brier": float(((p - y) ** 2).mean()), "reliability": rel / len(y), "resolution": res / len(y),
                "uncertainty": float(ybar * (1 - ybar))}
    a, b = one(pc), one(pn)
    return {"current": a, "candidate": b, "change": {k: b[k] - a[k] for k in ("brier", "reliability", "resolution")}}


def compare(d, cur, new):
    if d is None or len(d) == 0:
        return {"props": 0}
    y, pc, pn = d.hit.to_numpy(float), d[cur].to_numpy(float), d[new].to_numpy(float)
    m, se, n = cl((pn - y) ** 2 - (pc - y) ** 2, d.game)
    return {"props": n, "games": int(d.game.nunique()), "diff": m, "se": se, "brier_current": float(((pc - y) ** 2).mean()),
            "brier_version": float(((pn - y) ** 2).mean()), "over_rate": float(y.mean()), "says_current": float(pc.mean()),
            "says_version": float(pn.mean()), "murphy": murphy(pc, pn, y)}


def power_dec(o, u):
    """proppicks.no_vig_power on decimal prices (medians of decimals; a median of American prices
    across the +/- divide is meaningless)."""
    a, b = 1 / o, 1 / u
    lo, hi = 0.2, 5.0
    for _ in range(60):
        k = (lo + hi) / 2
        if a ** k + b ** k > 1:
            lo = k
        else:
            hi = k
    return a ** ((lo + hi) / 2)


def frame():
    k = json.loads(propprob.PARAMS.read_text())["k"]
    q = pd.read_csv(PATH).dropna(subset=["player", "line"])
    acc = {"quotes": int(len(q))}
    q["stat"] = q.market.map(MARKETS)
    q["date"] = pd.to_datetime(q.commence_time, utc=True).dt.tz_convert("America/New_York").dt.strftime("%Y-%m-%d")
    q["who"] = q.player.map(_norm)
    q["legal"] = ~q.book.isin(OFFSHORE)
    dec = lambda a: np.where(a > 0, 1 + a / 100, 1 + 100 / -a)
    q = q[(q.over.abs() >= 100) & (q.under.abs() >= 100)]          # American prices; anything else is a bad quote
    acc["bad_price_quotes_dropped"] = acc["quotes"] - int(len(q))
    q["dov"], q["dun"] = dec(q.over.to_numpy(float)), dec(q.under.to_numpy(float))
    walk = P.walk([2020, 2021, 2022, 2023, 2024, 2025, 2026])
    proj = P.project(walk, P.load_params())
    proj = proj[proj.a_minutes.notna() & proj.season.isin(SEASONS)].copy()
    proj["date"] = pd.to_datetime(proj.date).dt.strftime("%Y-%m-%d")
    proj["who"] = proj.name.map(_norm)
    long = pd.concat([proj[["date", "who", "season", f"p_{s}", f"a_{s}"]].rename(columns={f"p_{s}": "proj", f"a_{s}": "actual"})
                      .assign(stat=s) for s in P.STATS])
    key = ["date", "who", "stat"]
    long = long[~long.duplicated(key, keep=False)]
    q = q[pd.to_datetime(q.date) >= "2024-10-01"]
    acc["quotes_2024_25_on"] = int(len(q))
    acc["player_stat_nights_quoted"] = int(q[key].drop_duplicates().shape[0])
    j = q.merge(long, on=key, how="inner")
    acc["player_stat_nights_matched"] = int(j[key].drop_duplicates().shape[0])
    j = j.join(j.groupby(key).line.median().rename("cons"), on=key)
    j = j[j.line == j.cons]
    rows = []
    for (date, who, stat), g in j.groupby(key):
        lg = g[g.legal]
        r = g.iloc[0]
        rows.append({"game": r.event_id, "date": date, "who": who, "stat": stat, "season": int(r.season), "line": float(r.line),
                     "proj": float(r.proj), "actual": float(r.actual), "med_over": float(g.dov.median()),
                     "med_under": float(g.dun.median()), "books": int(g.book.nunique()),
                     "best_over_dec": float(lg.dov.max()) if len(lg) else np.nan,
                     "best_under_dec": float(lg.dun.max()) if len(lg) else np.nan})
    c = pd.DataFrame(rows)
    acc["at_consensus_line"] = int(len(c))
    c = c.dropna(subset=["med_over", "med_under"])
    c = c[c.actual != c.line]
    acc["graded_no_push"] = int(len(c))
    po, pu, pp = np.zeros(len(c)), np.zeros(len(c)), np.zeros(len(c))
    for s in P.STATS:
        m = (c.stat == s).to_numpy()
        a, b, p = propprob.chances(c.proj.to_numpy()[m], c.line.to_numpy()[m], k[s])
        po[m], pu[m], pp[m] = a, b, p
    c["model"] = po / np.maximum(po + pu, 1e-9)
    c["A"] = [power_dec(o, u) for o, u in zip(c.med_over, c.med_under)]
    gap = c.model - c.A
    c["B"] = np.where(np.abs(gap) <= CONFLICT, c.A + np.clip(W * gap, -CAP, CAP), c.A)
    w = json.loads(propprob.PARAMS.read_text())["w"]
    c["current"] = w * c.model + (1 - w) * c.A
    c["hit"] = (c.actual > c.line).astype(float)
    acc["by_season"] = c.season.value_counts().sort_index().to_dict()
    acc["by_stat"] = c.stat.value_counts().to_dict()
    return c, acc, w


def props_check(d, col):
    p = d[col].to_numpy(float)
    eo, eu = p - 1 / d.best_over_dec.to_numpy(float), (1 - p) - 1 / d.best_under_dec.to_numpy(float)
    so = eo >= eu
    e = np.where(so, eo, eu)
    m = np.isfinite(e) & (e >= EV_MIN)
    if not m.sum():
        return {"sides": 0}
    x = d[m]
    s = so[m]
    dec = np.where(s, x.best_over_dec, x.best_under_dec)
    won = np.where(s, x.hit == 1, x.hit == 0)
    ret = np.where(won, dec - 1, -1.0)
    mm, se, n = cl(ret, x.game)
    return {"sides": n, "won": int(won.sum()), "lost": int((~won).sum()), "return": mm, "se": se}


def main():
    c, acc, w = frame()
    meas = {f"{i + 1}_all_{s}": c[c.season == s] for i, s in enumerate(SEASONS)}
    for i, st in enumerate(P.STATS):
        meas[f"{i + 3}_{st}_pooled"] = c[c.stat == st]
    res = {"plan": "claude/plan-e8-books-price-props-2026-12-05.md", "current_w": w, "accounting": acc, "versions": {}}
    for v in ("A", "B"):
        t = {k: compare(f, "current", v) for k, f in meas.items()}
        better = {k: bool(x["props"] > 0 and x["diff"] < 0) for k, x in t.items()}
        res["versions"][v] = {"measures": t, "better": better, "passes_tuning": all(better.values())}
        print(v, {k: (round(x["diff"], 5), round(x["se"], 5), x["props"]) for k, x in t.items()}, flush=True)
    res["pooled"] = {v: compare(c, "current", v) for v in ("A", "B", "model")}
    res["pooled"]["B_minus_A"] = compare(c, "A", "B")
    ok = [v for v in ("A", "B") if res["versions"][v]["passes_tuning"]]
    ba = res["pooled"]["B_minus_A"]
    res["to_holdout"] = ("B" if ba["diff"] < 0 and -ba["diff"] >= ba["se"] else "A") if len(ok) == 2 else (ok[0] if ok else None)
    res["props_check"] = {v: props_check(c, v) for v in ("model", "current", "A", "B")}
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(res, indent=1, default=lambda o: o.item() if hasattr(o, "item") else str(o)))
    print("to holdout:", res["to_holdout"], "| pooled", {k: (round(v["diff"], 5), round(v["se"], 5)) for k, v in res["pooled"].items()})


if __name__ == "__main__":
    main()
