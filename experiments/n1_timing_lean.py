"""N1: timing advice from the model's lean, basketball (NBA and college).

Pre-set test, Review tracker item N1. Plan (saved before any run, approved by Ryan Dec 19, 2026):
claude/plan-n1-timing-from-model-lean-2026-12-19.md (Project doc). The rule:

- Same games and definitions as nbamodel/openers.py (the weekly opening-line report): from the
  line log (nbamodel/lines.py), the first logged line of a finished game with the model's own
  number from the same run is the FLAG; the last logged line before tip is the CLOSE.
- A game gets a call if the model is far enough from the flag line: spreads
  |model margin - line| >= 2 points, totals |model total - line| >= 3 points. The side the model
  leans to is "take it now", the other "can wait"; below the gap, no call.
- Pieces (judged on their own): NBA spreads, NBA totals, college spreads, college totals.
- Measures, over called games (one row per game, so the SE is clustered by game):
    1. points: average line move toward the model's side, flag -> close;
    2. direction: share moved toward minus share moved away (no move counts as neither).
- Windows by flag time (the first logged row's fetched_at): TUNING before 2026-12-20 05:00 UTC
  (already seen; a gate only: a piece goes on only if both measures are above zero there);
  HOLDOUT on or after it, read once on Apr 13, 2027 (after the NBA regular season ends Apr 11).
  A piece passes only if it passed the gate and both holdout measures are above zero by at
  least 1 standard error. Under 100 called holdout games: can't be judged.
- Reported, not judged: lead time (flag more or less than 48 h before the close row, as the plan says), and
  favourites and underdogs (spreads).

Nothing on any board changes. 0 Odds API credits.

    python experiments/n1_timing_lean.py --stage tuning
    python experiments/n1_timing_lean.py --stage holdout      # Apr 13, 2027, once

Writes experiments/out/n1_timing_lean_<stage>.json. The holdout stage refuses to run before
2027-04-12 and refuses to run twice.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from nbamodel import lines, openers  # noqa: E402

OUT = HERE / "out"
CUT = pd.Timestamp("2026-12-20 05:00", tz="UTC")
HOLDOUT_NOT_BEFORE = pd.Timestamp("2027-04-12", tz="UTC")
GAP = {"spread": 2.0, "total": 3.0}
SEASON = 2027


def rows_for(league: str) -> tuple[pd.DataFrame, dict]:
    log = lines.read(league)
    log["fetched_at"] = pd.to_datetime(log["fetched_at"], utc=True)
    first = log.drop_duplicates("game_id", keep="first").set_index("game_id")
    last = log.drop_duplicates("game_id", keep="last").set_index("game_id")
    d = pd.DataFrame({
        "flag": first.fetched_at, "close_at": last.fetched_at,
        "open_spread": first.close_spread, "open_total": first.close_total,
        "model_margin": first.model_margin, "model_total": first.model_total,
        "close_spread": last.close_spread, "close_total": last.close_total,
    }).reset_index()
    res = openers._results(league, SEASON)
    acct = {"games_in_line_log": int(len(d))}
    d = d.merge(res[["game_id"]], on="game_id", how="inner")
    acct["finished_games_with_a_result"] = int(len(d))
    out = []
    for market, mcol, ocol, ccol in (("spread", "model_margin", "open_spread", "close_spread"),
                                     ("total", "model_total", "open_total", "close_total")):
        x = d.dropna(subset=[mcol, ocol, ccol]).copy()
        acct[f"{market}_dropped_missing_line_or_model"] = int(len(d) - len(x))
        gap = x[mcol] - x[ocol]
        side = np.sign(gap)
        x = x.assign(market=market, model=x[mcol], line_flag=x[ocol], line_close=x[ccol], gap=gap,
                     called=(gap.abs() >= GAP[market]) & (gap != 0),
                     move=(x[ccol] - x[ocol]) * side,
                     lead_h=(x["close_at"] - x["flag"]).dt.total_seconds() / 3600,
                     window=np.where(x["flag"] >= CUT, "holdout", "tuning"))
        if market == "spread":
            x["model_side_fav"] = ((side > 0) & (x[ocol] > 0)) | ((side < 0) & (x[ocol] < 0))
        out.append(x[["game_id", "market", "flag", "model", "line_flag", "line_close", "gap", "called", "move",
                      "lead_h", "window"] + (["model_side_fav"] if market == "spread" else [])])
    return pd.concat(out, ignore_index=True), acct


def mean_se(v: pd.Series) -> dict:
    v = v.dropna().astype(float)
    n = len(v)
    if n == 0:
        return {"n": 0, "mean": None, "se": None}
    se = float(v.std(ddof=1) / np.sqrt(n)) if n > 1 else None
    return {"n": n, "mean": round(float(v.mean()), 4), "se": round(se, 4) if se is not None else None}


def score(x: pd.DataFrame) -> dict:
    c = x[x["called"]]
    d = np.sign(c["move"])
    res = {"games_with_flag_and_close": int(len(x)), "called": int(len(c)),
           "points": mean_se(c["move"]), "direction": mean_se(d),
           "toward_pct": round(float((d > 0).mean() * 100), 1) if len(c) else None,
           "away_pct": round(float((d < 0).mean() * 100), 1) if len(c) else None,
           "reported": {"lead_over_48h": mean_se(c.loc[c["lead_h"] > 48, "move"]),
                        "lead_48h_or_less": mean_se(c.loc[c["lead_h"] <= 48, "move"])}}
    if "model_side_fav" in c and c["model_side_fav"].notna().any():
        res["reported"]["model_side_favourite"] = mean_se(c.loc[c["model_side_fav"] == True, "move"])  # noqa: E712
        res["reported"]["model_side_underdog"] = mean_se(c.loc[c["model_side_fav"] == False, "move"])  # noqa: E712
    return res


def verdict(r: dict, stage: str) -> str:
    p, d = r["points"], r["direction"]
    if r["called"] == 0 or p["mean"] is None:
        return "no called games"
    if stage == "tuning":
        return "passes the gate" if (p["mean"] > 0 and d["mean"] > 0) else "fails the gate (not read on the holdout)"
    if r["called"] < 100:
        return "can't be judged (under 100 called games)"
    ok = all(m["se"] is not None and m["mean"] - m["se"] > 0 for m in (p, d))
    return "passes" if ok else "does not pass"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", choices=["tuning", "holdout"], required=True)
    a = ap.parse_args()
    out = OUT / f"n1_timing_lean_{a.stage}.json"
    if a.stage == "holdout":
        if pd.Timestamp.now(tz="UTC") < HOLDOUT_NOT_BEFORE:
            sys.exit("holdout is read once, on Apr 13, 2027 (not before 2027-04-12)")
        if out.exists():
            sys.exit(f"{out} exists: the holdout is read once")
    res = {"stage": a.stage, "cut": str(CUT), "gaps": GAP, "pieces": {}, "accounting": {}}
    for league in ("nba", "cbb"):
        rows, acct = rows_for(league)
        w = rows[rows["window"] == a.stage]
        acct[f"{a.stage}_rows_by_market"] = {m: int((w["market"] == m).sum()) for m in ("spread", "total")}
        res["accounting"][league] = acct
        for market in ("spread", "total"):
            r = score(w[w["market"] == market])
            r["verdict"] = verdict(r, a.stage)
            res["pieces"][f"{league}_{market}"] = r
    OUT.mkdir(exist_ok=True)
    out.write_text(json.dumps(res, indent=1, default=str) + "\n")
    print(json.dumps({k: (v["called"], v["points"], v["direction"], v["verdict"]) for k, v in res["pieces"].items()}, indent=1))
    print(json.dumps(res["accounting"], indent=1))


if __name__ == "__main__":
    main()
