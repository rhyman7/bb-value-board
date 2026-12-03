"""T4 for moneylines (Project doc claude/plan-last-two-backfill-items-2026-11-29.md; rule written before the pull).

    python -m experiments.backfill_ml_test --nba <backtest pickle> --cbb <backtest pickle>

Per game: Pinnacle's no-vig moneyline chance at 11 AM (data/odds/<league>_pinnacle_all.csv.gz), the best
US-regulated moneyline on either side at the same snapshot (data/odds/<league>_<season>_ml.csv.gz, pulled
Nov 29, 2026), EV = chance x decimal price - 1. One bet per game: the higher EV. Closing line value: EV of
the price taken at the win chance the closing spread implies (normal, sd 12.5), where the backtest has one.
Rule: at EV 2%+, return above 0 and CLV above 0, both by 2 SE, on NBA 2020-21 to 2023-24. College reported.
Writes docs/backfill_ml_test.json.
"""
import argparse, json, pickle
from statistics import NormalDist
import numpy as np, pandas as pd
from . import backfill_5m_tests as T

N = NormalDist()
OUT = T.OUT.parent / "backfill_ml_test.json"


def run(league, bt):
    x, _ = T.load(league, bt)
    ids = x.drop_duplicates("event_id").set_index("event_id")
    pin = T.pinnacle(league).dropna(subset=["home_ml", "away_ml"])
    us = pd.concat([T.read(f"{league}_{s}_ml.csv.gz").assign(season=s) for s in T.SEASONS[league]], ignore_index=True)
    us = us[~us.book.isin(T.EXCLUDE)].dropna(subset=["home_ml", "away_ml"])
    usg = {k: g for k, g in us.groupby(["event_id", "snapshot_day"])}
    rows = []
    from oddsapi.snapshots import last_day_per_event
    pin = last_day_per_event(pin)      # one snapshot day a game: a re-listed game was graded twice
    for (eid, day), pg in pin.groupby(["event_id", "snapshot_day"]):
        g = usg.get((eid, day))
        if g is None or eid not in ids.index:
            continue
        p, gm = pg.iloc[-1], ids.loc[eid]
        a, b = 1 / T.dec(p.home_ml), 1 / T.dec(p.away_ml)
        ph = float(a / (a + b))
        dh, da = float(T.dec(g.home_ml).max()), float(T.dec(g.away_ml).max())
        evh, eva = ph * dh - 1, (1 - ph) * da - 1
        side, ev, d, pw = ("home", evh, dh, ph) if evh >= eva else ("away", eva, da, 1 - ph)
        if gm.margin == 0:
            continue
        won = (gm.margin > 0) == (side == "home")
        clv = None
        if "close_spread" in gm and pd.notna(gm.close_spread):
            # the backtest's close_spread is the market's expected home margin (T.sharp: home handicap = -close_spread)
            pc_home = N.cdf(gm.close_spread / T.SD_SPREAD)
            clv = (pc_home if side == "home" else 1 - pc_home) * d - 1
        rows.append({"event_id": eid, "season": int(gm.season), "side": side, "fav": bool(pw >= 0.5), "ev": ev,
                     "ret": d - 1 if won else -1.0, "clv": clv, "p": pw, "won": bool(won)})
    d = pd.DataFrame(rows).sort_values("ev").drop_duplicates("event_id", keep="last")
    out = {"games": int(len(d)), "pinnacle_says": round(float(d.p.mean()), 4), "won": round(float(d.won.mean()), 4)}
    for lab, seasons in (("2020-21 to 2023-24 (unseen)", [2021, 2022, 2023, 2024]), ("2024-25 and 2025-26", [2025, 2026])):
        z = d[d.season.isin(seasons)]
        r = {f"ev {int(t * 100)}%+": T.summ(z[z.ev >= t].ret, z[z.ev >= t].clv) for t in (0.0, 0.02, 0.03, 0.05)}
        r["ev 2%+ favourites"] = T.summ(z[(z.ev >= 0.02) & z.fav].ret, z[(z.ev >= 0.02) & z.fav].clv)
        r["ev 2%+ underdogs"] = T.summ(z[(z.ev >= 0.02) & ~z.fav].ret, z[(z.ev >= 0.02) & ~z.fav].clv)
        r["by_season_ev2"] = {int(s): T.summ(v[v.ev >= 0.02].ret) for s, v in z.groupby("season")}
        out[lab] = r
    u = out["2020-21 to 2023-24 (unseen)"]["ev 2%+"]
    out["strategy"] = bool(u.get("n", 0) > 1 and u["roi"] > 0 and u["roi"] >= 2 * (u["roi_se"] or 1e9)
                           and u.get("clv_pts", -1) > 0 and u["clv_pts"] >= 2 * u["clv_se"])
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--nba", required=True); ap.add_argument("--cbb", required=True)
    a = ap.parse_args()
    res = {lg: run(lg, pickle.load(open(p, "rb"))) for lg, p in (("nba", a.nba), ("cbb", a.cbb))}
    OUT.write_text(json.dumps(res, indent=1, default=str)); print(json.dumps(res, indent=1, default=str))
