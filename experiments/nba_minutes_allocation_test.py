"""Pre-set test: NBA projected minutes when teammates are out (minutes allocation test).

Rule written before this run: CFB/NFL Model Project doc `claude/plan-nba-minutes-allocation-test-2026-12-16.md`
(Dec 16, 2026; Master tracker M1, audit item U6; Ryan's go-ahead Dec 17, 2026). This script was committed
before its first run. What it does, exactly as the plan fixes it:

- Baseline: the board's player projections (`nbamodel.players.walk` / `project`, the board's saved params).
  Today the missing teammates' minutes reach the others only through `teammates_out` = e * miss_ratio
  (one straight-line coefficient); every fitted u_s is 0, so minutes carry the whole hand-off.
- Versions add ONE term to the raw minutes (before the 42-minute clip and before the stats are built).
  Each term is zero when miss_ratio = 0, so those player-games are unchanged by every version.
    A, curve:          e * miss_ratio**2
    B, hinge at 0.20:  e * max(0, miss_ratio - 0.20)      (0.20 fixed in the plan, not tuned)
    C, flat share:     miss_ratio                          (no e)
  e = the player's slowest-decay recent-minutes average (ewm30). The board's minutes coefficients and its
  calibration are held fixed; the new term's coefficient is fitted by least squares on (actual minutes -
  the board's projected minutes before calibration), players who played, tuning seasons only. Rates,
  opponent factors, u_s and the stat calibration are untouched, so all four stats move through minutes.
- Choice on tuning alone: of the versions whose tuning minutes MAE on absence player-games beats the
  board, the lowest. If none does, stop: the holdout is not read and the test closes as not kept.
- Seasons (end year): tuning 2021-2023, holdout 2024-2026. 2027 (2026-27 to date) reported only.
- One piece: NBA. College basketball is not in this test.
- Measures (12), candidate minus board, SE paired and clustered by game, scored on absence player-games
  (pool players who played, in a game with miss_ratio > 0):
    1-4  MAE of points, rebounds, assists, threes, tuning
    5-8  the same four, holdout
    9-12 Brier of the over chance at the DraftKings/FanDuel main line (`nbamodel.propprob`), holdout
- Kept only if better on all 12, each holdout measure (5-12) by at least 1 SE. Anything mixed or under
  1 SE is a trade-off (never goes live). Because the Dec 2 check that found the lead read the holdout
  seasons at team-sum level, even a keep is recorded as WAITING (switch off, shadow column) until the full
  2026-27 regular season passes the keep rule (recheck about Apr 13, 2027).
- Reported, not judged: minutes MAE and bias by miss_ratio band; the Dec 2 team-sum table rebuilt; the
  12 measures on the 0.35+ subset; floor rungs (alternate rungs the books read at 65-95%); the main line's
  own over rate by band; Murphy decomposition beside each Brier; the fitted terms; 2026-27 to date.

    python -m experiments.nba_minutes_allocation_test /path/to/prop-ladder/data/history

Writes docs/nba/minutes_allocation_test.json. Research only: nothing on the board changes. No Odds API
credits (saved prop-ladder history only).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from nbamodel import players as P, propprob
from experiments.matchup_grade_test import amer_dec, clustered, norm, power_novig, MKT

STATS = P.STATS
TUNE, HOLD, LIVE = [2021, 2022, 2023], [2024, 2025, 2026], [2027]
OUT = Path(__file__).resolve().parent.parent / "docs" / "nba" / "minutes_allocation_test.json"
HINGE = 0.20
BANDS = [("none", None, None), ("up to 0.10", 0.0, 0.10), ("0.10-0.20", 0.10, 0.20),
         ("0.20-0.35", 0.20, 0.35), ("0.35+", 0.35, np.inf)]
FLOOR = (0.65, 0.95)


def band_of(m):
    m = np.asarray(m, float)
    out = np.full(len(m), "none", dtype=object)
    for name, lo, hi in BANDS[1:]:
        out[(m > lo) & (m <= hi)] = name
    return out


# ---- versions ------------------------------------------------------------------------------------

def term(x, version):
    e = x[f"ewm{int(P.ALPHAS[-1] * 100)}"].to_numpy(float)
    m = x["miss_ratio"].to_numpy(float)
    if version == "A":
        return e * m ** 2
    if version == "B":
        return e * np.maximum(0.0, m - HINGE)
    if version == "C":
        return m
    raise ValueError(version)


def project_delta(df, params, lg, delta):
    """`players.project`, with `delta` added to the raw minutes before the clip (as the blowout test)."""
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


# ---- props ---------------------------------------------------------------------------------------

def load_history(hist_dir, seasons):
    """Last pre-tip snapshot per event: main lines (DK and FD both sides) and alternate rungs."""
    mains, alts, seen = [], [], []
    for season in seasons:
        f = Path(hist_dir) / f"NBA_{season}.csv.gz"
        if not f.exists():
            continue
        d = pd.read_csv(f, usecols=["event_id", "commence", "snapshot", "market", "player", "line",
                                    "draftkings_o", "draftkings_u", "fanduel_o", "fanduel_u"])
        d = d[pd.to_datetime(d.snapshot) < pd.to_datetime(d.commence)]
        d = d[d.snapshot == d.groupby("event_id").snapshot.transform("max")]
        d["date"] = pd.to_datetime(d.commence).dt.tz_convert("America/New_York").dt.tz_localize(None).dt.normalize()
        d["key"] = d.player.map(norm)
        seen.append(d[["key", "date"]].drop_duplicates().assign(season=season))
        m = d[d.market.isin(MKT)].copy()
        m["stat"] = m.market.map(MKT)
        m = m.dropna(subset=["draftkings_o", "draftkings_u", "fanduel_o", "fanduel_u"])
        m["bal"] = (amer_dec(m.draftkings_o) - amer_dec(m.draftkings_u)).__abs__()
        m = m.sort_values("bal").drop_duplicates(["event_id", "key", "stat"])
        mains.append(m.assign(season=season))
        a = d[d.market.isin([k + "_alternate" for k in MKT])].copy()
        a["stat"] = a.market.str.replace("_alternate", "").map(MKT)
        alts.append(a.assign(season=season))
    cat = lambda z: pd.concat(z, ignore_index=True) if z else pd.DataFrame()
    return cat(mains), cat(alts), cat(seen)


def books_main(mm):
    nv = [power_novig(1 / amer_dec(mm[f"{b}_o"]), 1 / amer_dec(mm[f"{b}_u"])) for b in ("draftkings", "fanduel")]
    return (nv[0] + nv[1]) / 2


def murphy(pb, pc, y):
    try:
        from nbamodel.scoring import murphy_pair
        return murphy_pair(np.asarray(pb), np.asarray(pc), np.asarray(y))
    except Exception as exc:                                              # descriptive only
        return {"error": repr(exc)}


def brier_main(g, main, s, k):
    """Candidate-minus-board Brier at the DK/FD main lines; the books' Brier beside it."""
    mm = main[main.stat == s].merge(g[["key", "date", "game_id", f"a_{s}", f"p_{s}", f"c_{s}"]], on=["key", "date"])
    mm = mm[~np.isclose(mm.line, np.round(mm.line)) | (mm[f"a_{s}"] != mm.line)]          # pushes out
    if mm.empty:
        return {"n": 0}
    mm["over"] = (mm[f"a_{s}"] > mm.line).astype(float)
    po_b, pu_b, _ = propprob.chances(mm[f"p_{s}"].to_numpy(), mm.line.to_numpy(), k[s])
    po_c, pu_c, _ = propprob.chances(mm[f"c_{s}"].to_numpy(), mm.line.to_numpy(), k[s])
    pb, pc = po_b / (po_b + pu_b), po_c / (po_c + pu_c)
    book = books_main(mm)
    y = mm.over.to_numpy()
    bb, bc, bk = (pb - y) ** 2, (pc - y) ** 2, (book - y) ** 2
    m, se, n = clustered(bc - bb, mm.event_id.to_numpy())
    return {"with_minus_without": round(m, 6), "se": round(se, 6), "n": n,
            "brier_board": round(float(bb.mean()), 6), "brier_candidate": round(float(bc.mean()), 6),
            "brier_books": round(float(np.mean(bk)), 6), "murphy": murphy(pb, pc, y)}


def floor_rungs(g, alt, s, k):
    """Alternate rungs the books read at 65-95% (no-vig where both sides are posted, else the over price
    with its vig, flagged). Reported only."""
    aa = alt[alt.stat == s].merge(g[["key", "date", "game_id", f"a_{s}", f"p_{s}", f"c_{s}"]], on=["key", "date"])
    if aa.empty:
        return {"n": 0}
    both = []
    for b in ("draftkings", "fanduel"):
        o, u = aa[f"{b}_o"], aa[f"{b}_u"]
        nv = np.where(o.notna() & u.notna(), power_novig(1 / amer_dec(o.fillna(-110)), 1 / amer_dec(u.fillna(-110))), np.nan)
        ov = np.where(o.notna(), 1 / amer_dec(o.fillna(-110)), np.nan)
        both.append((nv, ov))
    nv = np.nanmean(np.column_stack([both[0][0], both[1][0]]), axis=1)
    ov = np.nanmean(np.column_stack([both[0][1], both[1][1]]), axis=1)
    aa["book"] = np.where(~np.isnan(nv), nv, ov)
    aa["book_has_vig"] = np.isnan(nv)
    aa = aa[(aa.book >= FLOOR[0]) & (aa.book <= FLOOR[1])]
    aa = aa[~np.isclose(aa.line, np.round(aa.line)) | (aa[f"a_{s}"] != aa.line)]
    aa = aa.drop_duplicates(["event_id", "key", "line"])
    if aa.empty:
        return {"n": 0}
    y = (aa[f"a_{s}"] > aa.line).astype(float).to_numpy()
    po_b, pu_b, _ = propprob.chances(aa[f"p_{s}"].to_numpy(), aa.line.to_numpy(), k[s])
    po_c, pu_c, _ = propprob.chances(aa[f"c_{s}"].to_numpy(), aa.line.to_numpy(), k[s])
    pb, pc = po_b / (po_b + pu_b), po_c / (po_c + pu_c)
    bb, bc, bk = (pb - y) ** 2, (pc - y) ** 2, (aa.book.to_numpy() - y) ** 2
    m, se, n = clustered(bc - bb, aa.event_id.to_numpy())
    return {"n": n, "share_book_with_vig": round(float(aa.book_has_vig.mean()), 3),
            "hit_rate": round(float(y.mean()), 4), "book_mean": round(float(aa.book.mean()), 4),
            "board_mean": round(float(pb.mean()), 4), "candidate_mean": round(float(pc.mean()), 4),
            "brier_board": round(float(bb.mean()), 6), "brier_candidate": round(float(bc.mean()), 6),
            "brier_books": round(float(bk.mean()), 6),
            "candidate_minus_board": round(m, 6), "se": round(se, 6), "murphy": murphy(pb, pc, y)}


# ---- blocks ----------------------------------------------------------------------------------------

def mae_block(h, s):
    diff = (h[f"a_{s}"] - h[f"c_{s}"]).abs() - (h[f"a_{s}"] - h[f"p_{s}"]).abs()
    m, se, n = clustered(diff.to_numpy(), h.game_id.to_numpy())
    return {"with_minus_without": round(m, 5), "se": round(se, 5), "n": n,
            "mae_board": round(float((h[f"a_{s}"] - h[f"p_{s}"]).abs().mean()), 4) if n else None}


def minutes_by_band(h):
    out = {}
    for name, *_ in BANDS:
        z = h[h.band == name]
        if z.empty:
            continue
        out[name] = {"n": int(len(z)),
                     "mae_board": round(float((z.a_minutes - z.p_minutes_board).abs().mean()), 3),
                     "mae_candidate": round(float((z.a_minutes - z.p_minutes_c).abs().mean()), 3),
                     "bias_board": round(float((z.p_minutes_board - z.a_minutes).mean()), 3),
                     "bias_candidate": round(float((z.p_minutes_c - z.a_minutes).mean()), 3)}
    return out


def team_sums(x, base, cand):
    """The Dec 2 table: available pool players summed per team-game, by miss_ratio band."""
    t = pd.DataFrame({"season": x.season, "game_id": x.game_id, "team_id": x.team_id, "miss_ratio": x.miss_ratio,
                      "pm_b": base.p_minutes, "pm_c": cand.p_minutes, "pp_b": base.p_points, "pp_c": cand.p_points,
                      "am": x.a_minutes.fillna(0.0), "ap": x.a_points.fillna(0.0)})
    tg = t.groupby(["season", "game_id", "team_id"]).agg(miss_ratio=("miss_ratio", "first"), pm_b=("pm_b", "sum"),
                                                          pm_c=("pm_c", "sum"), pp_b=("pp_b", "sum"),
                                                          pp_c=("pp_c", "sum"), am=("am", "sum"), ap=("ap", "sum")).reset_index()
    tg["band"] = band_of(tg.miss_ratio)

    def table(z):
        out = {}
        for name, *_ in BANDS:
            q = z[z.band == name]
            if q.empty:
                continue
            out[name] = {"team_games": int(len(q)),
                         "proj_min_board": round(float(q.pm_b.mean()), 1), "proj_min_candidate": round(float(q.pm_c.mean()), 1),
                         "actual_min": round(float(q.am.mean()), 1),
                         "gap_min_board": round(float((q.am - q.pm_b).mean()), 1),
                         "gap_min_candidate": round(float((q.am - q.pm_c).mean()), 1),
                         "proj_pts_board": round(float(q.pp_b.mean()), 1), "proj_pts_candidate": round(float(q.pp_c.mean()), 1),
                         "actual_pts": round(float(q.ap.mean()), 1),
                         "gap_pts_board": round(float((q.ap - q.pp_b).mean()), 1),
                         "gap_pts_candidate": round(float((q.ap - q.pp_c).mean()), 1)}
        return out
    return tg, table


# ---- run -------------------------------------------------------------------------------------------

def run(hist_dir):
    lg = P.NBA
    res = {"rule": "claude/plan-nba-minutes-allocation-test-2026-12-16.md", "league": "nba"}
    params = P.load_params(lg)
    x = P.walk(list(range(2020, 2028)), lg=lg)
    walk_rows = x.groupby("season").size().to_dict()
    x = x[x.season.isin(TUNE + HOLD + LIVE)].reset_index(drop=True)
    x["game_id"] = x.game_id.astype(str)
    played = x.a_minutes.notna()
    absent = played & (x.miss_ratio > 0)
    x["band"] = band_of(x.miss_ratio)

    base = P.project(x, params, lg)
    X0 = P.min_features(x)
    raw0 = np.clip(sum(X0[k] * v for k, v in params["minutes"].items()), 0.0, lg.max_min)
    resid = (x.a_minutes - raw0).to_numpy(float)

    # ---- stage 1: tuning only -----------------------------------------------------------------
    tmask = (x.season.isin(TUNE) & absent).to_numpy()
    a_min = x.a_minutes.to_numpy(float)
    mae_b = float(np.abs(a_min[tmask] - base.p_minutes.to_numpy()[tmask]).mean())
    versions, proj = {}, {}
    for v in ("A", "B", "C"):
        F = term(x, v)
        b = float(np.linalg.lstsq(F[tmask][:, None], resid[tmask], rcond=None)[0][0])
        c = project_delta(x, params, lg, F * b)
        mae_c = float(np.abs(a_min[tmask] - c.p_minutes.to_numpy()[tmask]).mean())
        d = np.abs(a_min - c.p_minutes.to_numpy()) - np.abs(a_min - base.p_minutes.to_numpy())
        m, se, n = clustered(d[tmask], x.game_id.to_numpy()[tmask])
        versions[v] = {"coef": round(b, 5), "tuning_minutes_mae": round(mae_c, 5),
                       "board_tuning_minutes_mae": round(mae_b, 5),
                       "minus_board": round(m, 5), "se": round(se, 5), "n": n}
        proj[v] = c
    res["versions"] = versions
    res["sample_accounting"] = {int(s): {"walk_rows": int(walk_rows.get(s, 0)),
                                         "played_rows": int((played & (x.season == s)).sum()),
                                         "absence_played_rows": int((absent & (x.season == s)).sum()),
                                         "games": int(x[x.season == s].game_id.nunique())}
                                for s in TUNE + HOLD + LIVE}
    ok = [v for v in versions if versions[v]["tuning_minutes_mae"] < versions[v]["board_tuning_minutes_mae"]]
    print(json.dumps({"versions": versions}), flush=True)
    if not ok:
        res["chosen"] = None
        res["verdict"] = "not kept: no version beats the board on tuning minutes MAE; holdout not read"
        # tuning-only reporting (no holdout rows are read)
        g = x[played & x.season.isin(TUNE)].copy()
        g["p_minutes_board"] = base.loc[g.index, "p_minutes"]
        res["reported_tuning_only"] = {}
        for v, c in proj.items():
            g["p_minutes_c"] = c.loc[g.index, "p_minutes"]
            res["reported_tuning_only"][v] = minutes_by_band(g)
        OUT.write_text(json.dumps(res, indent=1, default=str))
        print(res["verdict"], flush=True)
        return res

    ch = min(ok, key=lambda v: versions[v]["tuning_minutes_mae"])
    res["chosen"] = ch
    c = proj[ch]
    print(json.dumps({"chosen": ch}), flush=True)

    # ---- stage 2: the 12 measures ---------------------------------------------------------------
    g = x[played].copy()
    for s in STATS:
        g[f"p_{s}"] = base.loc[g.index, f"p_{s}"]
        g[f"c_{s}"] = c.loc[g.index, f"p_{s}"]
    g["p_minutes_board"] = base.loc[g.index, "p_minutes"]
    g["p_minutes_c"] = c.loc[g.index, "p_minutes"]
    ga = g[g.miss_ratio > 0]
    big = ga.miss_ratio > 0.35

    res["mae"] = {s: {"tuning": mae_block(ga[ga.season.isin(TUNE)], s),
                      "holdout": mae_block(ga[ga.season.isin(HOLD)], s)} for s in STATS}

    main, alt, seen = load_history(hist_dir, HOLD)
    ga = ga.assign(key=ga.name.map(norm), date=pd.to_datetime(ga.date).dt.normalize())
    gh = ga[ga.season.isin(HOLD)]
    k = propprob.load()
    res["brier"] = {s: brier_main(gh, main, s, k) for s in STATS}

    checks = {}
    for s in STATS:
        checks[f"{s}_mae_tuning_better"] = res["mae"][s]["tuning"]["with_minus_without"] < 0
    for s in STATS:
        mh = res["mae"][s]["holdout"]
        checks[f"{s}_mae_holdout_1se"] = mh["with_minus_without"] < -mh["se"]
    for s in STATS:
        b = res["brier"][s]
        checks[f"{s}_brier_holdout_1se"] = bool(b.get("n")) and b["with_minus_without"] < -b["se"]
    res["checks"] = checks
    res["measures_passed"] = f"{sum(checks.values())} of {len(checks)}"
    res["kept"] = all(checks.values())
    res["verdict"] = ("passes the keep rule: recorded as WAITING until the 2026-27 recheck" if res["kept"]
                      else ("trade-off (waiting, never live)" if any(checks.values()) else "not kept"))

    # ---- reported, not judged ------------------------------------------------------------------
    rep = {}
    rep["minutes_by_band"] = {p: minutes_by_band(g[g.season.isin(ss)])
                              for p, ss in (("tuning", TUNE), ("holdout", HOLD), ("2026_27_to_date", LIVE))}
    tg, table = team_sums(x, base, c)
    rep["team_sums"] = {"tuning": table(tg[tg.season.isin(TUNE)]), "holdout": table(tg[tg.season.isin(HOLD)]),
                        "dec2_window_2022_2026": table(tg[tg.season.isin([2022, 2023, 2024, 2025, 2026])]),
                        "2026_27_to_date": table(tg[tg.season.isin(LIVE)])}
    rep["subset_0_35_plus"] = {s: {"tuning": mae_block(ga[ga.season.isin(TUNE) & big], s),
                                   "holdout": mae_block(ga[ga.season.isin(HOLD) & big], s),
                                   "brier_holdout": brier_main(gh[gh.miss_ratio > 0.35], main, s, k)} for s in STATS}
    rep["floor_rungs_holdout"] = {s: floor_rungs(gh, alt, s, k) for s in STATS}
    # the main line's own over rate by band (all played holdout rows), board and books
    gp = g[g.season.isin(HOLD)].assign(key=lambda z: z.name.map(norm), date=lambda z: pd.to_datetime(z.date).dt.normalize())
    line_by_band = {}
    for s in STATS:
        mm = main[main.stat == s].merge(gp[["key", "date", "band", f"a_{s}"]], on=["key", "date"])
        mm = mm[~np.isclose(mm.line, np.round(mm.line)) | (mm[f"a_{s}"] != mm.line)]
        mm["over"] = (mm[f"a_{s}"] > mm.line).astype(float)
        mm["book"] = books_main(mm)
        line_by_band[s] = {nm: {"n": int(len(q)), "over_rate": round(float(q.over.mean()), 4),
                                "book_novig": round(float(q.book.mean()), 4),
                                "over_minus_book": round(float((q.over - q.book).mean()), 4),
                                "se": round(clustered((q.over - q.book).to_numpy(), q.event_id.to_numpy())[1], 4)}
                           for nm, q in mm.groupby("band")}
    rep["main_line_over_by_band_holdout"] = line_by_band
    gl = ga[ga.season.isin(LIVE)]
    rep["mae_2026_27_to_date"] = {s: mae_block(gl, s) for s in STATS} if len(gl) else {}
    res["reported"] = rep

    # ---- sample accounting (holdout, props) ----------------------------------------------------
    acc = {}
    for s_ in HOLD:
        z = gh[gh.season == s_]
        sn = seen[seen.season == s_] if len(seen) else pd.DataFrame(columns=["key", "date"])
        mz = z.merge(sn[["key", "date"]].drop_duplicates().assign(_h=1), on=["key", "date"], how="left")
        hit = mz._h.notna()
        row = {"absence_played_rows": int(len(z)), "matched_to_history": int(hit.sum()),
               "share_matched": round(float(hit.mean()), 3) if len(z) else None,
               "mean_proj_min_matched": round(float(mz[hit].p_minutes_board.mean()), 1) if hit.any() else None,
               "mean_proj_min_unmatched": round(float(mz[~hit].p_minutes_board.mean()), 1) if (~hit).any() else None}
        mn = main[main.season == s_]
        for s in STATS:
            q = z.merge(mn[mn.stat == s][["key", "date"]].drop_duplicates().assign(_m=1), on=["key", "date"], how="left")
            row[f"main_line_{s}"] = int(q._m.notna().sum())
            row[f"share_main_line_{s}"] = round(float(q._m.notna().mean()), 3) if len(q) else None
            al = alt[(alt.season == s_) & (alt.stat == s)][["key", "date"]].drop_duplicates().assign(_a=1)
            row[f"any_alt_rung_{s}"] = int(z.merge(al, on=["key", "date"], how="left")._a.notna().sum())
        row["flag_under_95pct_matched"] = bool(row["share_matched"] is not None and row["share_matched"] < 0.95)
        acc[int(s_)] = row
    res["prop_accounting"] = acc

    OUT.write_text(json.dumps(res, indent=1, default=str))
    print(json.dumps({k: res[k] for k in ("chosen", "verdict", "measures_passed")}), flush=True)
    return res


if __name__ == "__main__":
    run(sys.argv[1])
