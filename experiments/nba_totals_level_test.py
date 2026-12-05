"""Fix E7: does a this-season level fix the NBA model total running high? (Dec 5, 2026)

Plan, saved before any scoring: CFB/NFL Model project doc `claude/plan-nba-totals-bias-2026-12-05.md`.

Rule (as written there):
- Versions add a this-season level to the walk-forward model total. For a game on date d in season s,
  over the n games of season s played before d:
    B(K), level from results: m_total + sum(final - m_total) / (n + K)
    C(K), level from the market: m_total + sum(close - m_total) / (n + K), over earlier games with a close
  K in {25, 100, 400}: six candidates.
- Measures (6), on graded games with a hoopR close: 1 average miss vs final (lower), 2 squared miss
  (lower), 3 O/U on the model's side vs the close (higher), 4 the same vs the line (Odds API morning
  consensus, median across books), 5 market weight vs the close (higher), 6 market weight vs the line.
  SEs: 1-4 paired by game; 5-6 the difference bootstrapped over game dates (1,000, seed 7).
- Tuning 2021-23, holdout 2024-26. A candidate reaches the holdout only if better on all 6 tuning
  measures; tie-break lowest tuning average miss; only the chosen one is read on the holdout.
- Kept only if better on all 6 on tuning and holdout, each holdout gain >= 1 SE. Otherwise a
  trade-off (it waits) or not kept.

    python -m experiments.nba_totals_level_test     # writes experiments/out/nba_totals_level/results.json
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from experiments.opening_lines import NBA_ALIAS, match, odds
from nbamodel import backtest, data, model

OUT = Path(__file__).resolve().parent / "out" / "nba_totals_level"
TUNING, HOLDOUT = [2021, 2022, 2023], [2024, 2025, 2026]
KS = [25, 100, 400]
SEED, NBOOT = 7, 1000


def add_levels(g: pd.DataFrame) -> pd.DataFrame:
    """Columns B<K> and C<K>: the model total plus the this-season level from games before each date."""
    g = g.sort_values(["season", "date", "game_id"]).copy()
    g["res_err"] = g.total - g.m_total
    g["mkt_err"] = g.close_total - g.m_total
    for s, x in g.groupby("season"):
        day = x.groupby("date").agg(rs=("res_err", "sum"), rn=("res_err", "count"),
                                    ms=("mkt_err", "sum"), mn=("mkt_err", "count"))
        prev = day.cumsum().shift(1).fillna(0.0)      # games before each date only
        p = prev.reindex(x.date).to_numpy()
        for k in KS:
            g.loc[x.index, f"B{k}"] = x.m_total.to_numpy() + p[:, 0] / (p[:, 1] + k)
            g.loc[x.index, f"C{k}"] = x.m_total.to_numpy() + p[:, 2] / (p[:, 3] + k)
    return g


def ou(m, ref, final):
    """+1 win, -1 loss, 0 push or no lean, for betting the model's side of `ref`."""
    return np.sign(final - ref) * np.sign(m - ref)


def weight(x, col, ref):
    w, _, n = model.market_weight(x.rename(columns={col: "_m", ref: "_r"}), "_m", "_r", "total")
    return w


def boot_weight_diff(x, cand, ref):
    rng = np.random.default_rng(SEED)
    days = x.date.unique()
    by = {d: i for d, i in x.groupby("date").indices.items()}
    diffs = []
    for _ in range(NBOOT):
        pick = rng.choice(days, len(days), replace=True)
        idx = np.concatenate([by[d] for d in pick])
        y = x.iloc[idx]
        diffs.append(weight(y, cand, ref) - weight(y, "m_total", ref))
    return float(np.std(diffs, ddof=1))


def paired(d):
    d = np.asarray(d, float)
    return float(d.mean()), float(d.std(ddof=1) / np.sqrt(len(d)))


def measures(x: pd.DataFrame, cand: str) -> dict:
    """Candidate minus current on the six measures; 'better' says the direction is the good one."""
    out = {}
    e_c, e_0 = (x[cand] - x.total), (x.m_total - x.total)
    out["1_avg_miss"] = (*paired(e_c.abs() - e_0.abs()), "lower")
    out["2_sq_miss"] = (*paired(e_c ** 2 - e_0 ** 2), "lower")
    out["3_ou_vs_close"] = (*paired(ou(x[cand], x.close_total, x.total) - ou(x.m_total, x.close_total, x.total)), "higher")
    xl = x.dropna(subset=["line_total"])
    out["4_ou_vs_line"] = (*paired(ou(xl[cand], xl.line_total, xl.total) - ou(xl.m_total, xl.line_total, xl.total)), "higher")
    out["5_weight_vs_close"] = (weight(x, cand, "close_total") - weight(x, "m_total", "close_total"),
                                boot_weight_diff(x, cand, "close_total"), "higher")
    out["6_weight_vs_line"] = (weight(xl, cand, "line_total") - weight(xl, "m_total", "line_total"),
                               boot_weight_diff(xl, cand, "line_total"), "higher")
    res = {}
    for k, (d, se, way) in out.items():
        good = d < 0 if way == "lower" else d > 0
        res[k] = {"diff": round(d, 5), "se": round(se, 5), "better": way, "is_better": bool(good),
                  "z": round(d / se, 2) if se else None}
    return res


def levels(x: pd.DataFrame, cols) -> dict:
    """Descriptive: each column's average miss, bias vs close/final, O/U records, weights."""
    out = {}
    xl = x.dropna(subset=["line_total"])
    for c in cols:
        r_c = ou(x[c], x.close_total, x.total)
        r_l = ou(xl[c], xl.line_total, xl.total)
        out[c] = {"games": int(len(x)), "avg_miss": round(float((x[c] - x.total).abs().mean()), 3),
                  "minus_close": round(float((x[c] - x.close_total).mean()), 2),
                  "minus_final": round(float((x[c] - x.total).mean()), 2),
                  "ou_vs_close": f"{int((r_c > 0).sum())}-{int((r_c < 0).sum())}",
                  "ou_vs_line": f"{int((r_l > 0).sum())}-{int((r_l < 0).sum())}",
                  "weight_vs_close": round(weight(x, c, "close_total"), 3),
                  "weight_vs_line": round(weight(xl, c, "line_total"), 3) if len(xl) else None}
    out["close"] = {"avg_miss": round(float((x.close_total - x.total).abs().mean()), 3)}
    out["line"] = {"avg_miss": round(float((xl.line_total - xl.total).abs().mean()), 3), "games": int(len(xl))}
    return out


def main():
    bt = backtest.run(2027, verbose=False)["games"]
    bt["game_id"] = bt.game_id.astype(str)
    acct = {}
    for s in TUNING + HOLDOUT:
        b = bt[bt.season == s]
        acct[s] = {"backtest_games": int(len(b)), "with_close": int(b.close_total.notna().sum()),
                   "with_market_ratings": int(b.has_mk.sum())}
    g = add_levels(bt[bt.season.isin(TUNING + HOLDOUT)])
    g = g[g.close_total.notna()].copy()

    # the line: Odds API morning consensus on game day
    o = pd.concat([odds(f"nba_{s}").assign(season=s) for s in TUNING + HOLDOUT], ignore_index=True)
    sched = pd.concat([data.schedule(s) for s in TUNING + HOLDOUT], ignore_index=True)
    m = match(o, sched, NBA_ALIAS)
    for s in TUNING + HOLDOUT:
        ms = m[m.season == s]
        acct[s]["odds_events"] = int(len(ms))
        acct[s]["odds_matched_to_schedule"] = int(ms.game_id.notna().sum())
    m = m.dropna(subset=["game_id"]).drop_duplicates("game_id")
    m["game_id"] = m.game_id.astype(str)
    m = m[m.morning_snap < m.tip]       # a line read before tip
    g = g.merge(m[["game_id", "morning_total", "hours_before"]].rename(columns={"morning_total": "line_total"}), on="game_id", how="left")
    for s in TUNING + HOLDOUT:
        x = g[g.season == s]
        acct[s]["graded_with_close"] = int(len(x))
        acct[s]["graded_with_line"] = int(x.line_total.notna().sum())
        acct[s]["pct_with_line"] = round(100 * x.line_total.notna().mean(), 1)

    cands = [f"{v}{k}" for v in "BC" for k in KS]
    tune = g[g.season.isin(TUNING)]
    res = {"rule": __doc__, "sample_accounting": acct,
           "median_hours_line_before_tip": round(float(g.hours_before.median()), 1),
           "tuning": {c: measures(tune, c) for c in cands},
           "tuning_levels": levels(tune, ["m_total"] + cands),
           "tuning_no_market_ratings": levels(tune[~tune.has_mk.astype(bool)], ["m_total"] + cands)}
    passing = [c for c in cands if all(v["is_better"] for v in res["tuning"][c].values())]
    res["passed_tuning"] = passing
    if passing:
        chosen = min(passing, key=lambda c: res["tuning_levels"][c]["avg_miss"])
        hold = g[g.season.isin(HOLDOUT)]
        res["chosen"] = chosen
        res["holdout"] = measures(hold, chosen)
        res["holdout_levels"] = levels(hold, ["m_total", chosen])
        res["holdout_no_market_ratings"] = levels(hold[~hold.has_mk.astype(bool)], ["m_total", chosen])
        h = res["holdout"]
        res["verdict"] = ("kept" if all(v["is_better"] and v["z"] is not None and abs(v["z"]) >= 1 for v in h.values())
                          else "trade-off")
    else:
        res["chosen"] = None
        res["verdict"] = "not kept (no candidate better on all 6 tuning measures; holdout not read)"
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "results.json").write_text(json.dumps(res, indent=1, default=str))
    print(json.dumps({k: res[k] for k in ("passed_tuning", "chosen", "verdict")}, indent=1))


if __name__ == "__main__":
    main()
