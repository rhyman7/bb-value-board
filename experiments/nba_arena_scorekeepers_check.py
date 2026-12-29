"""NBA arena scorekeepers and assists: does an arena's habit carry forward? (pre-set check, Dec 29, 2026)

    python experiments/nba_arena_scorekeepers_check.py --stage tuning
    python experiments/nba_arena_scorekeepers_check.py --stage holdout   # only after the tuning gate

Plan (saved before any arena's rate was computed): Project doc
claude/plan-nba-arena-scorekeepers-check-2026-12-29.md. Read-only: no board, model, stake or task
changes, no Odds API credits, no prop price.

DEFINITIONS (fixed)
  Games     regular season, not at a neutral site, not in the 2020 bubble. An arena = its home team.
  Rate      a visiting team-game's assists / field goals made.
  Baseline  that visitor's rate over its other road games that season, this arena left out.
  Effect    arena-season mean of (rate - baseline) over visiting team-games there.
  Candidate predict (rate - baseline) with the arena's effect from earlier seasons, shrunk by
            n / (n + K). A all earlier seasons; C the last two. K in 20, 41, 82, 164. Baseline: 0.

SEASONS (hoopR numbering, the year the season ends)
  effects from 2015; tuning 2017-2021; holdout 2022-2026; 2027 to date reported only.

MEASURES AND RULE
  1 carry-over  arena-seasons 2017-2026: correlation of the season's effect with the effect over
                all earlier seasons; SE from resampling arenas.
  2 squared error, candidate minus zero, on visiting team-games, clustered by arena-season.
  The version and K are chosen on tuning by squared error and must beat zero there, or the
  holdout is not read. The idea goes on only if the chosen version beats zero on the holdout by
  1 SE and the carry-over correlation is above zero by 2 SE.

Writes experiments/out/nba_arena_scorekeepers_check_<stage>.json.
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
from nbamodel import data as D  # noqa: E402

OUT = HERE / "out"
FIRST, TUNING, HOLDOUT, CURRENT = 2015, (2017, 2021), (2022, 2026), 2027
KS = (20, 41, 82, 164)


def load() -> tuple[pd.DataFrame, list[dict]]:
    rows, acct = [], []
    for s in range(FIRST, CURRENT + 1):
        t = D.team_box(s, refresh=(s == CURRENT))
        sch = D.schedule(s, refresh=(s == CURRENT))[["game_id", "neutral_site"]].drop_duplicates("game_id")
        n0 = len(t)
        t = t[t["season_type"] == 2]
        n1 = len(t)
        t = t.merge(sch, on="game_id", how="left")
        d = pd.to_datetime(t["game_date"])
        bubble = (s == 2020) & (d >= pd.Timestamp("2020-07-01"))
        keep = ~(t["neutral_site"].fillna(False).astype(bool) | bubble)
        t = t[keep & (t["field_goals_made"].astype(float) > 0)]
        v = t[t["team_home_away"] == "away"].copy()
        h = t[t["team_home_away"] == "home"].copy()
        v["arena"] = v["opponent_team_abbreviation"]
        h["arena"] = h["team_abbreviation"]
        for x, side in ((v, "away"), (h, "home")):
            x["side"] = side
            x["team"] = x["team_abbreviation"]
            x["season"] = s
            x["ast_rate"] = x["assists"].astype(float) / x["field_goals_made"].astype(float)
            x["blk_rate"] = x["blocks"].astype(float) / (x["field_goals_attempted"].astype(float))  # reported only
            x["fgm"] = x["field_goals_made"].astype(float)
            rows.append(x[["season", "game_id", "side", "team", "arena", "ast_rate", "blk_rate", "fgm"]])
        acct.append({"season": s, "team_games": n0, "regular_season": n1, "left_out_neutral_or_bubble": int(n1 - keep.sum()), "visiting_team_games": len(v)})
    return pd.concat(rows, ignore_index=True), acct


def add_resid(x: pd.DataFrame, col: str) -> pd.DataFrame:
    """rate minus the team's rate in its other games on the same side that season, this arena left out."""
    x = x.copy()
    g = x.groupby(["season", "side", "team"])[col]
    tot, n = g.transform("sum"), g.transform("count")
    ga = x.groupby(["season", "side", "team", "arena"])[col]
    tot_a, n_a = ga.transform("sum"), ga.transform("count")
    x["res"] = x[col] - (tot - tot_a) / (n - n_a).replace(0, np.nan)
    return x[x["res"].notna()]


def prior(x: pd.DataFrame, window: int | None) -> pd.DataFrame:
    out = []
    for s in sorted(x["season"].unique()):
        p = x[(x["season"] < s) & ((x["season"] >= s - window) if window else True)]
        if len(p):
            out.append(p.groupby("arena")["res"].agg(["sum", "count"]).reset_index().assign(season=s))
    return pd.concat(out, ignore_index=True)


def _se(v, groups) -> float:
    g = pd.Series(np.asarray(v, float)).groupby(np.asarray(groups)).sum()
    return float(g.std(ddof=1) * np.sqrt(len(g)) / len(v))


def mse_table(v: pd.DataFrame, lo: int, hi: int) -> dict:
    d = v[v["season"].between(lo, hi)]
    cl = (d["arena"] + d["season"].astype(str)).to_numpy()
    out = {"visiting_team_games": len(d), "mse_zero": round(float((d["res"] ** 2).mean()), 6), "versions": {}}
    for name, window in (("A", None), ("C", 2)):
        m = d.merge(prior(v, window), on=["season", "arena"], how="left")
        for k in KS:
            pred = (m["sum"].fillna(0) / (m["count"].fillna(0) + k)).to_numpy()
            diff = (m["res"].to_numpy() - pred) ** 2 - m["res"].to_numpy() ** 2
            out["versions"][f"{name}{k}"] = {"diff": round(float(diff.mean()), 7), "se": round(_se(diff, cl), 7)}
    return out


def carry(v: pd.DataFrame, lo: int, hi: int, seed: int = 7) -> dict:
    now = v[v["season"].between(lo, hi)].groupby(["season", "arena"])["res"].mean().rename("now").reset_index()
    p = prior(v, None)
    p["past"] = p["sum"] / p["count"]
    m = now.merge(p[["season", "arena", "past"]], on=["season", "arena"])
    r = float(m["now"].corr(m["past"]))
    rng = np.random.default_rng(seed)
    parts = {a: t for a, t in m.groupby("arena")}
    names = list(parts)
    boots = []
    for _ in range(2000):
        b = pd.concat([parts[a] for a in rng.choice(names, len(names))])
        boots.append(b["now"].corr(b["past"]))
    return {"arena_seasons": len(m), "corr": round(r, 4), "se": round(float(np.std(boots, ddof=1)), 4),
            "sd_now": round(float(m["now"].std(ddof=1)), 5), "slope": round(float(np.polyfit(m["past"], m["now"], 1)[0]), 4)}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", choices=["tuning", "holdout"], required=True)
    a = ap.parse_args(argv)
    OUT.mkdir(exist_ok=True)
    x, acct = load()
    v = add_resid(x[x["side"] == "away"], "ast_rate")
    tpath = OUT / "nba_arena_scorekeepers_check_tuning.json"
    if a.stage == "tuning":
        t = mse_table(v, *TUNING)
        best = min(t["versions"], key=lambda k: t["versions"][k]["diff"])
        rep = {"stage": "tuning", "seasons": TUNING, "accounting": [r for r in acct if r["season"] <= TUNING[1]],
               "tuning": t, "chosen": best, "gate": bool(t["versions"][best]["diff"] < 0)}
    else:
        if not tpath.exists():
            sys.exit("run --stage tuning first")
        tun = json.loads(tpath.read_text())
        if not tun["gate"]:
            sys.exit("no version beat zero on tuning: the holdout is not read")
        h = mse_table(v, *HOLDOUT)
        ch = h["versions"][tun["chosen"]]
        co = carry(v, TUNING[0], HOLDOUT[1])
        passed = bool(ch["diff"] + ch["se"] < 0 and co["corr"] - 2 * co["se"] > 0)
        hv = v[v["season"].between(*HOLDOUT)]
        tot = hv.groupby("arena").agg(n=("res", "size"), res=("res", "mean"), fgm=("fgm", "mean")).sort_values("res")
        fgm = float(hv["fgm"].mean())
        # reported only: the home team's rate at home minus its own road rate that season
        road = x[x["side"] == "away"].groupby(["season", "team"])["ast_rate"].mean().rename("road").reset_index()
        hm = x[x["side"] == "home"].merge(road, on=["season", "team"], how="inner")
        hm["res"] = hm["ast_rate"] - hm["road"]
        vb = add_resid(x[x["side"] == "away"], "blk_rate")
        # lasting spread: sd of the predictable part = slope * sd of the prior effect, about corr * sd_now
        rep = {"stage": "holdout", "seasons": HOLDOUT, "accounting": acct, "chosen": tun["chosen"], "holdout": h, "chosen_holdout": ch,
               "carry_over_visitors_assists": co, "verdict": "goes on to a lines step" if passed else "stops here",
               "carry_over_first_half_2017_2021": carry(v, 2017, 2021), "carry_over_second_half_2022_2026": carry(v, 2022, 2026),
               "carry_over_home_team_assists": carry(hm, TUNING[0], HOLDOUT[1]), "carry_over_visitors_blocks": carry(vb, TUNING[0], HOLDOUT[1]),
               "mean_visitor_fgm": round(fgm, 2),
               "lasting_effect_sd_rate": round(abs(co["corr"]) * co["sd_now"], 5),
               "lasting_effect_sd_assists_per_visiting_team_game": round(abs(co["corr"]) * co["sd_now"] * fgm, 3),
               "lowest_arenas_holdout": {k: [int(r.n), round(float(r.res), 4), round(float(r.res * r.fgm), 2)] for k, r in tot.head(5).iterrows()},
               "highest_arenas_holdout": {k: [int(r.n), round(float(r.res), 4), round(float(r.res * r.fgm), 2)] for k, r in tot.tail(5).iterrows()},
               "reported_current_season": mse_table(v, CURRENT, CURRENT)}
    (OUT / f"nba_arena_scorekeepers_check_{a.stage}.json").write_text(json.dumps(rep, indent=1))
    print(json.dumps(rep, indent=1))


if __name__ == "__main__":
    main()
