"""Pre-set test: cut projected minutes when a blowout is likely (NBA and college basketball).

Rule written before this run: CFB/NFL Model Project doc `claude/plan-nba-blowout-minutes-test-2026-12-01.md`
(Dec 1, 2026). Summary of what this script does, exactly as the plan fixes it:

- The board's player projections (`nbamodel.players.walk` / `project`, the board's own fitted params) are
  the baseline. The new input is s = |median home spread across books at the 11 AM ET snapshot on game
  day| (`data/odds/<lg>_<season>.csv.gz`, matched to games by `experiments.opening_lines.match`).
- Versions add two terms to the projected minutes (before the board's clip), fitted by least squares on
  the minutes the player actually played minus the board's projected minutes, tuning seasons only. The
  board's existing minutes coefficients are held fixed, so a gain can only come from the new terms.
    A: e * s/10 and s/10        (e = the player's slowest-decay recent-minutes average)
    B: e * p20 and p20          (p20 = chance the final margin is 20+ either way: normal centred on the
                                 spread, sd 12.5 NBA; college sd fitted on tuning games only)
  Every stat then moves through minutes (rates, opponent factors, teammates-out and the board's last
  calibration step are untouched). Games with no matched spread keep the board's projection.
- Choice on tuning alone: of A and B, those with lower tuning minutes MAE than the board; the lower one.
  If neither, stop (the holdout is not read).
- Seasons (end year): tuning 2021-2023 (2020-21 to 2022-23), holdout 2024-2026. 2027 (2026-27 to date)
  is reported, not judged (no 2026-27 odds file exists yet, so it shows the board unchanged).
- Pieces: NBA and College, judged separately.
- Measures, candidate minus board, SE clustered by game, players who played:
    NBA (12): MAE of points, rebounds, assists, threes on tuning (4) and holdout (4); Brier of the over
    chance at the DraftKings/FanDuel main line on holdout (4), `nbamodel.propprob`, as in the
    matchup-grade test.
    College (8): the 8 MAE measures. College prop Brier is reported, not judged.
- Kept only if better on every measure on both periods, each holdout measure by at least 1 SE.

    python -m experiments.blowout_minutes_test /path/to/prop-ladder/data/history

Writes docs/nba/blowout_minutes_test.json. Research only: nothing on the board changes.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from statistics import NormalDist

import numpy as np
import pandas as pd

from nbamodel import players as P, propprob
from experiments.opening_lines import NBA_ALIAS, match, odds
from experiments.matchup_grade_test import amer_dec, clustered, norm, power_novig, MKT

STATS = P.STATS
TUNE, HOLD, LIVE = [2021, 2022, 2023], [2024, 2025, 2026], [2027]
OUT = Path(__file__).resolve().parent.parent / "docs" / "nba" / "blowout_minutes_test.json"
NBA_SD = 12.5
N = NormalDist()


# ---- spreads -------------------------------------------------------------------------------------

def spreads(lg: str, seasons, schedule, alias=None):
    """game_id -> morning (11 AM ET) home margin from the books, plus sample accounting per season."""
    rows, acct = [], {}
    for s in seasons:
        try:
            o = odds(f"{lg}_{s}")
        except FileNotFoundError:
            acct[s] = {"odds_events": 0, "matched": 0}
            continue
        m = match(o, schedule(s), alias)
        acct[s] = {"odds_events": int(len(m)), "matched": int(m.game_id.notna().sum())}
        m = m.dropna(subset=["game_id"])
        rows.append(m[["game_id", "morning_margin"]].assign(season=s))
    sp = pd.concat(rows, ignore_index=True).drop_duplicates("game_id", keep="last")
    return sp.set_index("game_id").morning_margin, acct


# ---- projections with a minutes change ------------------------------------------------------------

def project_delta(df, params, lg, delta):
    """`players.project`, with `delta` added to the raw minutes before the clip."""
    df = df.copy()
    X = P.min_features(df)
    raw = sum(X[k] * v for k, v in params["minutes"].items())
    df["p_minutes"] = np.clip(raw + delta, 0.0, lg.max_min)
    for s in STATS:
        df[f"p_{s}"] = (df[f"rate_{s}"] * df.p_minutes * df[f"opp_{s}"] ** params["beta"][s]
                        * (1 + params["u"][s] * df[f"mshare_{s}"]))
    for s, (c0, c1, c2) in params.get("cal", {}).items():
        df[f"p_{s}"] = np.maximum(0.0, c0 + c1 * df[f"p_{s}"] + c2 * df[f"avg_{s}"].fillna(df[f"p_{s}"]))
    df["p_minutes"] = df.p_minutes.clip(upper=lg.max_min)
    return df


def features(x, version, sd):
    e = x[f"ewm{int(P.ALPHAS[-1] * 100)}"].to_numpy(float)
    m = x["spread_margin"].to_numpy(float)
    has = ~np.isnan(m)
    if version == "A":
        z = np.where(has, np.abs(m) / 10.0, 0.0)
    else:
        z = np.where(has, np.array([1 - N.cdf((20 - abs(v)) / sd) + N.cdf((-20 - abs(v)) / sd) if h else 0.0
                                    for v, h in zip(m, has)]), 0.0)
    return np.column_stack([e * z, z])


# ---- props ---------------------------------------------------------------------------------------

def load_main(hist_dir, prefix, seasons):
    rows = []
    for season in seasons:
        f = Path(hist_dir) / f"{prefix}_{season}.csv.gz"
        if not f.exists():
            continue
        d = pd.read_csv(f, usecols=["event_id", "commence", "snapshot", "market", "player", "line",
                                    "draftkings_o", "draftkings_u", "fanduel_o", "fanduel_u"])
        d = d[pd.to_datetime(d.snapshot) < pd.to_datetime(d.commence)]
        d = d[d.snapshot == d.groupby("event_id").snapshot.transform("max")]
        d["date"] = pd.to_datetime(d.commence).dt.tz_convert("America/New_York").dt.tz_localize(None).dt.normalize()
        d["key"] = d.player.map(norm)
        d = d[d.market.isin(MKT)].copy()
        d["stat"] = d.market.map(MKT)
        d = d.dropna(subset=["draftkings_o", "draftkings_u", "fanduel_o", "fanduel_u"])
        d["bal"] = (amer_dec(d.draftkings_o) - amer_dec(d.draftkings_u)).__abs__()
        d = d.sort_values("bal").drop_duplicates(["event_id", "key", "stat"])
        rows.append(d.assign(season=season))
    return pd.concat(rows, ignore_index=True) if rows else pd.DataFrame()


def brier(g, main, s, k):
    """Candidate-minus-board Brier at the main lines, plus the books' Brier, on matched rows."""
    mm = main[main.stat == s].merge(g[["key", "date", "game_id", f"a_{s}", f"p_{s}", f"c_{s}"]], on=["key", "date"])
    mm = mm[~np.isclose(mm.line, np.round(mm.line)) | (mm[f"a_{s}"] != mm.line)]          # pushes out
    if mm.empty:
        return {"n": 0}, mm
    mm["over"] = (mm[f"a_{s}"] > mm.line).astype(float)
    po_b, pu_b, _ = propprob.chances(mm[f"p_{s}"].to_numpy(), mm.line.to_numpy(), k[s])
    po_c, pu_c, _ = propprob.chances(mm[f"c_{s}"].to_numpy(), mm.line.to_numpy(), k[s])
    nv = [power_novig(1 / amer_dec(mm[f"{b}_o"]), 1 / amer_dec(mm[f"{b}_u"])) for b in ("draftkings", "fanduel")]
    book = (nv[0] + nv[1]) / 2
    pb, pc = po_b / (po_b + pu_b), po_c / (po_c + pu_c)
    bb, bc, bk = (pb - mm.over) ** 2, (pc - mm.over) ** 2, (book - mm.over) ** 2
    m, se, n = clustered((bc - bb).to_numpy(), mm.event_id.to_numpy())
    mur = {}
    try:
        from nbamodel.scoring import murphy_pair
        mur = murphy_pair(pb.to_numpy(), pc.to_numpy(), mm.over.to_numpy())
    except Exception as exc:                                              # descriptive only
        mur = {"error": repr(exc)}
    mm = mm.assign(pb=pb.to_numpy(), pc=pc.to_numpy())
    return {"with_minus_without": round(m, 6), "se": round(se, 6), "n": n,
            "brier_board": round(float(bb.mean()), 6), "brier_candidate": round(float(bc.mean()), 6),
            "brier_books": round(float(bk.mean()), 6), "murphy": mur}, mm


# ---- one league ----------------------------------------------------------------------------------

def mae_block(h, s, col="c"):
    diff = (h[f"a_{s}"] - h[f"{col}_{s}"]).abs() - (h[f"a_{s}"] - h[f"p_{s}"]).abs()
    m, se, n = clustered(diff.to_numpy(), h.game_id.to_numpy())
    return {"with_minus_without": round(m, 5), "se": round(se, 5), "n": n,
            "mae_board": round(float((h[f"a_{s}"] - h[f"p_{s}"]).abs().mean()), 4)}


def league(lg, lg_key, schedule, alias, hist_dir, prop_prefix, judge_props):
    res = {"league": lg_key}
    params = P.load_params(lg)
    x = P.walk(list(range(2020, 2028)), lg=lg)
    walk_rows = x.groupby("season").size().to_dict()
    x = x[x.season.isin(TUNE + HOLD + LIVE)].copy()
    x["game_id"] = x.game_id.astype(str)
    sp, acct = spreads(lg_key, TUNE + HOLD + LIVE, schedule, alias)
    x["spread_margin"] = x.game_id.map(sp)
    played = x.a_minutes.notna()
    res["sample_accounting"] = {
        int(s): {"walk_rows": int(walk_rows.get(s, 0)), "played_rows": int((played & (x.season == s)).sum()),
                 "played_rows_with_spread": int((played & (x.season == s) & x.spread_margin.notna()).sum()),
                 "games": int(x[x.season == s].game_id.nunique()),
                 "games_with_spread": int(x[(x.season == s) & x.spread_margin.notna()].game_id.nunique()),
                 **{f"odds_{k}": v for k, v in acct.get(s, {}).items()}}
        for s in TUNE + HOLD + LIVE}
    for s, a in res["sample_accounting"].items():
        a["share_games_with_spread"] = round(a["games_with_spread"] / a["games"], 3) if a["games"] else None
        a["flag_under_95pct"] = bool(a["games"] and a["share_games_with_spread"] < 0.95)

    base = P.project(x, params, lg)
    X0 = P.min_features(x)
    raw0 = np.clip(sum(X0[k] * v for k, v in params["minutes"].items()), 0.0, lg.max_min)
    # college margin sd, tuning games only (team points from the box, home minus away by the odds' convention)
    if lg_key == "nba":
        sd = NBA_SD
    else:
        t = x[x.season.isin(TUNE) & played & x.spread_margin.notna()]
        pts = t.groupby(["game_id", "team_id"]).a_points.sum().unstack()
        sch = pd.concat([schedule(s) for s in TUNE], ignore_index=True)
        sch["game_id"] = pd.to_numeric(sch.game_id, errors="coerce").astype("Int64").astype(str)
        hm = sch.set_index("game_id").home_id if "home_id" in sch else None
        diffs = []
        for gid, r in pts.iterrows():
            r = r.dropna()
            if len(r) != 2 or hm is None or gid not in hm.index:
                continue
            h = int(hm.loc[gid]) if not isinstance(hm.loc[gid], pd.Series) else int(hm.loc[gid].iloc[0])
            if h not in r.index:
                continue
            a = [i for i in r.index if i != h][0]
            diffs.append((r[h] - r[a]) - sp.get(gid, np.nan))
        sd = float(np.nanstd(diffs)) if diffs else 11.0
    res["margin_sd"] = round(sd, 3)

    tune_mask = x.season.isin(TUNE) & played
    resid = (x.a_minutes - raw0).to_numpy(float)
    versions = {}
    for v in ("A", "B"):
        F = features(x, v, sd)
        fm = tune_mask.to_numpy() & x.spread_margin.notna().to_numpy()
        b = np.linalg.lstsq(F[fm], resid[fm], rcond=None)[0]
        delta = F @ b
        c = project_delta(x, params, lg, delta)
        t = tune_mask.to_numpy()
        mae_c = float(np.abs(x.a_minutes.to_numpy()[t] - c.p_minutes.to_numpy()[t]).mean())
        mae_b = float(np.abs(x.a_minutes.to_numpy()[t] - base.p_minutes.to_numpy()[t]).mean())
        versions[v] = {"coef": [round(float(q), 4) for q in b], "tuning_minutes_mae": round(mae_c, 4),
                       "board_tuning_minutes_mae": round(mae_b, 4), "proj": c}
    res["versions"] = {k: {kk: vv for kk, vv in v.items() if kk != "proj"} for k, v in versions.items()}
    ok = [v for v in versions if versions[v]["tuning_minutes_mae"] < versions[v]["board_tuning_minutes_mae"]]
    if not ok:
        res["chosen"] = None
        res["verdict"] = "not kept: neither version beats the board on tuning minutes MAE; holdout not read"
        return res
    ch = min(ok, key=lambda v: versions[v]["tuning_minutes_mae"])
    res["chosen"] = ch
    c = versions[ch]["proj"]

    g = x[played].copy()
    for s in STATS:
        g[f"p_{s}"] = base.loc[g.index, f"p_{s}"]
        g[f"c_{s}"] = c.loc[g.index, f"p_{s}"]
    g["p_minutes_board"] = base.loc[g.index, "p_minutes"]
    g["p_minutes_c"] = c.loc[g.index, "p_minutes"]
    big = g.spread_margin.abs() >= 10

    res["mae"] = {s: {"tuning": mae_block(g[g.season.isin(TUNE)], s), "holdout": mae_block(g[g.season.isin(HOLD)], s)}
                  for s in STATS}
    res["reported"] = {
        "minutes_mae": {p: {"all": round(float((h.a_minutes - h.p_minutes_c).abs().mean() - (h.a_minutes - h.p_minutes_board).abs().mean()), 4),
                            "s_ge_10": round(float((h[big.loc[h.index]].a_minutes - h[big.loc[h.index]].p_minutes_c).abs().mean()
                                                   - (h[big.loc[h.index]].a_minutes - h[big.loc[h.index]].p_minutes_board).abs().mean()), 4)}
                        for p, h in (("tuning", g[g.season.isin(TUNE)]), ("holdout", g[g.season.isin(HOLD)]),
                                     ("2026_27_to_date", g[g.season.isin(LIVE)]))},
        "mae_s_ge_10": {s: {"tuning": mae_block(g[g.season.isin(TUNE) & big], s),
                            "holdout": mae_block(g[g.season.isin(HOLD) & big], s)} for s in STATS},
        "mae_2026_27_to_date": {s: mae_block(g[g.season.isin(LIVE)], s) for s in STATS if (g.season.isin(LIVE)).any()},
    }

    # props
    main = load_main(hist_dir, prop_prefix, HOLD)
    g["key"] = g.name.map(norm)
    g["date"] = pd.to_datetime(g.date).dt.normalize()
    k = propprob.load()
    res["brier"], res["props_reported"] = {}, {}
    res["prop_accounting"] = {"main_line_rows": int(len(main))}
    for s in STATS:
        b, mm = brier(g[g.season.isin(HOLD)], main, s, k) if len(main) else ({"n": 0}, pd.DataFrame())
        res["brier"][s] = b
        if len(mm):
            dis = mm[(mm.pc > 0.5) != (mm.pb > 0.5)]
            side_o = dis.pc > 0.5
            win = np.where(side_o, dis.over, 1 - dis.over)
            dec = np.where(side_o, np.maximum(amer_dec(dis.draftkings_o), amer_dec(dis.fanduel_o)),
                           np.maximum(amer_dec(dis.draftkings_u), amer_dec(dis.fanduel_u)))
            ret = win * (dec - 1) - (1 - win)
            res["props_reported"][s] = {"sides_disagree": int(len(dis)),
                                        "candidate_side_record": {"win": round(float(win.mean()), 3) if len(dis) else None,
                                                                  "return": round(float(ret.mean()), 4) if len(dis) else None,
                                                                  "return_se": round(float(ret.std() / np.sqrt(len(dis))), 4) if len(dis) > 1 else None}}
    res["prop_accounting"]["main_lines_matched"] = {s: res["brier"][s].get("n", 0) for s in STATS}

    checks = {}
    for s in STATS:
        mt, mh = res["mae"][s]["tuning"], res["mae"][s]["holdout"]
        checks[f"{s}_mae_tuning_better"] = mt["with_minus_without"] < 0
        checks[f"{s}_mae_holdout_1se"] = mh["with_minus_without"] < -mh["se"]
        if judge_props:
            b = res["brier"][s]
            checks[f"{s}_brier_holdout_1se"] = bool(b.get("n")) and b["with_minus_without"] < -b["se"]
    res["checks"] = checks
    res["measures_passed"] = f"{sum(checks.values())} of {len(checks)}"
    res["kept"] = all(checks.values())
    res["verdict"] = "kept (provisional)" if res["kept"] else ("trade-off" if any(checks.values()) else "not kept")
    return res


def run(hist_dir):
    from nbamodel import data as nd
    from cbbmodel import data as cd
    from cbbmodel.players import CBB
    out = {"rule": "claude/plan-nba-blowout-minutes-test-2026-12-01.md"}
    out["nba"] = league(P.NBA, "nba", nd.schedule, NBA_ALIAS, hist_dir, "NBA", judge_props=True)
    print(json.dumps({k: v for k, v in out["nba"].items() if k in ("chosen", "verdict", "measures_passed")}), flush=True)
    out["cbb"] = league(CBB, "cbb", cd.schedule, None, hist_dir, "NCAAB", judge_props=False)
    print(json.dumps({k: v for k, v in out["cbb"].items() if k in ("chosen", "verdict", "measures_passed")}), flush=True)
    OUT.write_text(json.dumps(out, indent=1, default=str))


if __name__ == "__main__":
    run(sys.argv[1])
