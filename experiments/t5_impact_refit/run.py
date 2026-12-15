"""Plan T5 (claude/plan-t5-nba-impact-today-2026-12-14.md): impact ratings refitted before every game
day (F) against the old 14-day cuts (B). Runs the NBA backtest both ways and compares, paired by game:
margin RMSE, margin MAE and the model's own win-chance Brier. Tuning 2017-2020, holdout 2021-2026.
Ships if no measure is worse by more than 0.5 SE (clustered by game day) on either stretch.

    python -m experiments.t5_impact_refit.run
"""
import json
import pickle
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from nbamodel import backtest, impact                      # noqa: E402
from nbamodel.pipeline import WIN_SCALE                    # noqa: E402

OUT = Path(__file__).resolve().parent
LAST = 2027


def games(daily: bool) -> pd.DataFrame:
    p = OUT / f"games_{'daily' if daily else '14d'}.pkl"
    if p.exists():
        return pd.read_pickle(p)
    impact.REFIT_EVERY_DAY = daily
    r = backtest.run(LAST, verbose=False)
    g = r["games"]
    g.to_pickle(p)
    (OUT / f"summary_{'daily' if daily else '14d'}.json").write_text(json.dumps(r["summary"], indent=1, default=str))
    (OUT / f"coefs_{'daily' if daily else '14d'}.pkl").write_bytes(pickle.dumps(r["coefs"]))
    return g


def clustered_se(d: np.ndarray, day: np.ndarray) -> float:
    df = pd.DataFrame({"d": d - d.mean(), "day": day})
    s = df.groupby("day").d.sum().to_numpy()
    return float(np.sqrt((s ** 2).sum()) / len(d))


def main():
    b, f = games(False), games(True)
    cols = ["game_id", "season", "date", "margin", "close_spread", "m_margin", "imp_diff"]
    x = b[cols].merge(f[["game_id", "m_margin", "imp_diff"]], on="game_id", suffixes=("_b", "_f"))
    x = x[x.season < LAST].dropna(subset=["margin", "m_margin_b", "m_margin_f"])
    win = (x.margin > 0).astype(float)
    pb = 1 / (1 + np.exp(-x.m_margin_b / WIN_SCALE))
    pf = 1 / (1 + np.exp(-x.m_margin_f / WIN_SCALE))
    x["se_b"], x["se_f"] = (x.margin - x.m_margin_b) ** 2, (x.margin - x.m_margin_f) ** 2
    x["ae_b"], x["ae_f"] = (x.margin - x.m_margin_b).abs(), (x.margin - x.m_margin_f).abs()
    x["br_b"], x["br_f"] = (win - pb) ** 2, (win - pf) ** 2
    x = x[x.margin != 0]
    res = {}
    for name, lo, hi in (("tuning 2017-20", 2017, 2020), ("holdout 2021-26", 2021, 2026)):
        for which in ("all games", "with a close"):
            s = x[(x.season >= lo) & (x.season <= hi)]
            if which == "with a close":
                s = s[s.close_spread.notna()]
            if not len(s):
                continue
            day = s.date.astype(str).to_numpy()
            row = {"games": int(len(s))}
            # RMSE: paired difference of squared error, delta method for the SE of the RMSE change
            rb, rf = np.sqrt(s.se_b.mean()), np.sqrt(s.se_f.mean())
            d = (s.se_f - s.se_b).to_numpy()
            row["rmse"] = [round(rb, 4), round(rf, 4), round(rf - rb, 4), round(clustered_se(d, day) / (2 * rb), 4)]
            for k in ("ae", "br"):
                d = (s[k + "_f"] - s[k + "_b"]).to_numpy()
                row["mae" if k == "ae" else "brier"] = [round(s[k + "_b"].mean(), 5), round(s[k + "_f"].mean(), 5),
                                                        round(d.mean(), 5), round(clustered_se(d, day), 5)]
            row["imp_diff_move"] = {"mean_abs": round(float((s.imp_diff_f - s.imp_diff_b).abs().mean()), 3),
                                    "max_abs": round(float((s.imp_diff_f - s.imp_diff_b).abs().max()), 3)}
            res[f"{name}, {which}"] = row
    (OUT / "results.json").write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
