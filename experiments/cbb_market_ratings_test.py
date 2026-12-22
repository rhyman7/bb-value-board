"""I21 (Dec 22, 2026): market-implied team ratings in the college basketball model.

Rule written before the first run: CFB/NFL Model Project doc
`claude/plan-i21-cbb-market-ratings-test-2026-12-22.md` (approved by Ryan Dec 22, 2026). In short:

Input: for each game day, every earlier HOME-COURT line (neutral-court lines are never used) is fitted as
home court + home team - away team, recency weighted, as nbamodel/market.py does. Line = ESPN's, else the
11 AM consensus (median across books, data/odds/). Each earlier line is adjusted by K_MISS = 0.62 points
per unit of missing-player value (what the college model learned on 2016-17). Used only when both teams
have 5+ earlier lined home-court games this season; otherwise the game keeps the current model's number.

  current  the board's model
  A        the NBA's settings (30-day half-life, last season's lines at 0.5), fed to all three formulas
  B        half-life (15, 30, 60, 120) and last season's weight (0.25, 0.5, 1.0) chosen on tuning by the
           lowest average miss of the market rating alone; fed to all three formulas
  C        B's settings, fed to the ratings formula only

Seasons (year they end): tuning 2018-19; holdout 1 = 2020-23; holdout 2 = 2024-26. 2027 to date is reported only.
Measures, candidate minus current, all Division I games (neutral included): (1) average miss, (2) squared
miss, (3) Brier of the win chance 1/(1+exp(-margin/6.5)), (4) average miss in November and December.
Standard errors paired, clustered by date.
Rule: a version must beat current on all 4 tuning measures; the lowest average miss wins, on a tie A. If none
passes, the holdouts are not read. Kept only if the winner is better on all 4 measures on both holdouts, each
by at least 1 standard error. Anything else is a trade-off or not kept, and does not go live.

    python -m experiments.cbb_market_ratings_test --check     # current model = the board's backtest; no version scored
    python -m experiments.cbb_market_ratings_test             # writes experiments/out/cbb_market_ratings/results.json

Research only: nothing on the board changes, no Odds API credits.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from cbbmodel import availability, backtest, blend, data, lineup, ratings, roster, spots
from nbamodel.ratings import rating_projection
from nbamodel.scoring import murphy_pair

OUT = Path(__file__).resolve().parent / "out" / "cbb_market_ratings"
LAST = 2027
TUNE, HOLD1, HOLD2 = [2018, 2019], [2020, 2021, 2022, 2023], [2024, 2025, 2026]
K_MISS, MIN_LINED, RIDGE, HCA_RIDGE = 0.62, 5, 3.0, 0.01
GRID = [(h, p) for h in (15.0, 30.0, 60.0, 120.0) for p in (0.25, 0.5, 1.0)]
NBA_SET = (30.0, 0.5)
WIN_SCALE = 6.5
MEASURES = ["mae", "mse", "brier", "mae_novdec"]


def saved_files_only():
    real = data._get
    data._get = lambda rel, dest, refresh: real(rel, dest, False)      # never a re-download mid-test


def odds_lines():
    """game_id -> the 11 AM consensus home margin (+ = home favoured), 2020-21 to 2025-26."""
    from experiments import backfill_5m_tests as B
    from experiments.opening_lines import match
    out = {}
    for s in range(2021, 2027):
        c = B.consensus(B.read(f"cbb_{s}.csv.gz")).dropna(subset=["spread"]).sort_values(["snap", "event_id"])
        c = c.groupby("event_id").last().reset_index()
        c["date"] = c.tip.dt.tz_convert("America/New_York").dt.tz_localize(None).dt.normalize()
        m = match(c, data.schedule(s)).dropna(subset=["game_id"]).drop_duplicates("game_id")
        out.update(zip(m.game_id.astype(str), -m.spread.astype(float)))
    return out


def features():
    """cbbmodel.backtest.run's per-game frame, before any fit."""
    g = data.all_games(LAST, refresh_current=False)
    seasons = list(range(backtest.FIRST_RATED, LAST + 1))
    shifts = roster.prior_shift(seasons)
    r = rating_projection(ratings.walk_forward(g, backtest.SETTINGS, seasons=seasons, shifts=shifts))
    r = r.merge(availability.missing_value(g, seasons)[["game_id", "miss_h", "miss_a"]], on="game_id", how="left")
    r = r.merge(lineup.history(g, seasons, current=LAST)[["game_id", "lineup_diff"]], on="game_id", how="left")
    r = backtest.add_features(r)
    r = r.merge(spots.spots(g, r), on="game_id", how="left")
    r["far_road_diff"] = r.far_road_diff.fillna(0.0)
    r = r.drop(columns=[c for c in ("mk_margin", "mk_total", "has_mk") if c in r])
    r["game_id"] = r.game_id.astype(str)
    g["game_id"] = g.game_id.astype(str)
    miss = r.set_index("game_id")[["miss_h", "miss_a"]]
    g = g.join(miss, on="game_id")
    odds = odds_lines()
    g["line"] = g.close_spread.where(g.close_spread.notna(), g.game_id.map(odds))
    g["line_src"] = np.where(g.close_spread.notna(), "espn", np.where(g.line.notna(), "odds_11am", "none"))
    return g, r


def market(g, half_life, prev_weight, seasons):
    """game_id -> market-implied margin before the game (only games past the 5-line gate)."""
    ln = g[g.line.notna() & ~g.neutral].sort_values(["date", "game_id"])
    out = {}
    for s in seasons:
        pool = ln[ln.season.isin([s - 1, s])]
        teams = sorted(set(pool.home_id) | set(pool.away_id))
        idx = {t: i for i, t in enumerate(teams)}
        n = len(teams)
        hi, ai = pool.home_id.map(idx).to_numpy(), pool.away_id.map(idx).to_numpy()
        y = (pool.line + K_MISS * (pool.miss_h.fillna(0) - pool.miss_a.fillna(0))).to_numpy(float)
        dt, cur = pool.date.to_numpy(), (pool.season == s).to_numpy()
        for day, todays in g[g.season == s].groupby("date"):
            m = dt < np.datetime64(day)
            mc = m & cur
            cnt = np.bincount(hi[mc], minlength=n) + np.bincount(ai[mc], minlength=n)
            if cnt.max(initial=0) < MIN_LINED:
                continue
            h, a = hi[m], ai[m]
            w = 0.5 ** ((np.datetime64(day) - dt[m]) / np.timedelta64(1, "D") / half_life) * np.where(cur[m], 1.0, prev_weight)
            A = np.zeros((n + 1, n + 1))
            b = np.zeros(n + 1)
            hc = np.full(len(h), n)
            cols = [(h, 1.0), (a, -1.0), (hc, 1.0)]
            for ci, si in cols:
                np.add.at(b, ci, w * si * y[m])
                for cj, sj in cols:
                    np.add.at(A, (ci, cj), w * si * sj)
            pen = np.full(n + 1, RIDGE)
            pen[n] = HCA_RIDGE
            A[np.diag_indices(n + 1)] += pen
            R = np.linalg.solve(A, b)
            for x in todays.itertuples():
                i, j = idx.get(x.home_id), idx.get(x.away_id)
                if i is not None and j is not None and cnt[i] >= MIN_LINED and cnt[j] >= MIN_LINED:
                    out[x.game_id] = float(R[i] - R[j] + (0.0 if x.neutral else R[n]))
    return out


def ridge_fit(t, feats):
    X = t[feats].to_numpy(float)
    return np.linalg.solve(X.T @ X + np.eye(len(feats)), X.T @ t.margin.to_numpy(float))


def current_model(r):
    """The board's walk-forward number. Returns the frame from 2018 on, with the blend's inputs."""
    parts = []
    for s in range(backtest.FIRST_RATED + 2, LAST + 1):
        coef = backtest.fit(r[(r.season < s) & (r.season < LAST)])
        parts.append(backtest.predict(r[r.season == s], coef))
    bt = pd.concat(parts, ignore_index=True)
    hist, _ = blend.history(bt, backtest.FIRST_RATED, LAST)
    out = []
    for s in sorted(hist.season.unique()):
        t = hist[hist.season == s]
        out.append(blend.predict(t, blend.fit(hist[(hist.season < s) & (hist.season < LAST)])) if s > backtest.FIRST_RATED + 2
                   else t.assign(m_ratings=t.m_margin))
    return hist, pd.concat(out, ignore_index=True)


def version(r, hist, cur, mk, in_blend, seasons):
    """The candidate's number for `seasons`; games before the gate keep the current number."""
    feats = backtest.FEATURES + ["mk_margin"]
    r = r.assign(mk_raw=r.game_id.map(mk))
    r["mk_margin"] = r.mk_raw.fillna(r.r_margin)
    h = hist.assign(mk_raw=hist.game_id.map(mk))
    h["mk_margin"] = h.mk_raw.fillna(h.r_margin)
    base = cur.set_index("game_id").m_margin
    cols, out = list(blend.COLS), []
    try:
        for s in seasons:
            tr = r[(r.season < s) & (r.season < LAST) & r.mk_raw.notna()]
            b = ridge_fit(tr, feats)
            te = h[h.season == s].copy()
            te["m_margin"] = te[feats].to_numpy(float) @ b
            if s > backtest.FIRST_RATED + 2:
                blend.COLS = cols + (["mk_margin"] if in_blend else [])
                te = blend.predict(te, blend.fit(h[(h.season < s) & (h.season < LAST)]))
            te["mk_coef"] = b[-1]
            te["m_margin"] = np.where(te.mk_raw.notna(), te.m_margin, te.game_id.map(base))
            out.append(te)
    finally:
        blend.COLS = cols
    return pd.concat(out, ignore_index=True)


def cluster(d, key):
    d = pd.DataFrame({"d": np.asarray(d, float), "k": np.asarray(key)})
    g = d.groupby("k").d.agg(["sum", "count"])
    n, m = len(d), len(g)
    r = g["sum"] - d.d.mean() * g["count"]
    return float(d.d.mean()), float(np.sqrt((r ** 2).sum() * m / (m - 1)) / n)


def win(m):
    return 1 / (1 + np.exp(-np.asarray(m, float) / WIN_SCALE))


def compare(cur, new, seasons):
    x = cur[cur.season.isin(seasons)][["game_id", "date", "season", "margin", "m_margin", "neutral"]]
    y = x.merge(new[["game_id", "m_margin"]].rename(columns={"m_margin": "new"}), on="game_id", validate="1:1")
    assert len(x) == len(y)
    won = (y.margin > 0).astype(float)
    e0, e1 = y.margin - y.m_margin, y.margin - y.new
    per = {"mae": e1.abs() - e0.abs(), "mse": e1 ** 2 - e0 ** 2, "brier": (win(y.new) - won) ** 2 - (win(y.m_margin) - won) ** 2}
    res = {"games": int(len(y))}
    for k, d in per.items():
        m, se = cluster(d, y.date)
        res[k] = {"diff": round(m, 5), "se": round(se, 5)}
    nd = y.date.dt.month.isin([11, 12])
    m, se = cluster(per["mae"][nd], y.date[nd])
    res["mae_novdec"] = {"diff": round(m, 5), "se": round(se, 5), "games": int(nd.sum())}
    res["levels"] = {"mae": [round(float(e0.abs().mean()), 3), round(float(e1.abs().mean()), 3)],
                     "rms": [round(float((e0 ** 2).mean() ** 0.5), 3), round(float((e1 ** 2).mean() ** 0.5), 3)],
                     "mae_novdec": [round(float(e0[nd].abs().mean()), 3), round(float(e1[nd].abs().mean()), 3)]}
    mp = murphy_pair(win(y.m_margin), win(y.new), won)
    res["murphy"] = {a: {k: v for k, v in mp[a].items() if k != "bins"} for a in mp}
    res["better_on"] = sum(res[k]["diff"] < 0 for k in MEASURES)
    res["better_by_1se"] = sum(res[k]["diff"] < 0 and -res[k]["diff"] >= res[k]["se"] for k in MEASURES)
    return res


def against_line(cur, new, line, seasons):
    """Reported only: home-court games with a line."""
    x = cur[cur.season.isin(seasons) & ~cur.neutral.astype(bool)][["game_id", "season", "margin", "m_margin"]]
    x = x.merge(new[["game_id", "m_margin"]].rename(columns={"m_margin": "new"}), on="game_id")
    x["close_spread"] = x.game_id.map(line)
    x = x.dropna(subset=["close_spread"])
    out = {}
    for lab, z in [("all", x)] + [(str(s), z) for s, z in x.groupby("season")]:
        o = {"games": int(len(z)), "line_mae": round(float((z.margin - z.close_spread).abs().mean()), 3)}
        for n, c in (("current", "m_margin"), ("candidate", "new")):
            zz = z[["margin", "close_spread"]].assign(m_margin=z[c])
            w, se, _ = backtest.nba_model.market_weight(zz, "m_margin", "close_spread", "margin")
            o[n] = {"mae": round(float((z.margin - z[c]).abs().mean()), 3), "avg_gap_to_line": round(float((z[c] - z.close_spread).abs().mean()), 3),
                    "market_weight": round(w, 3), "market_weight_se": round(se, 3) if se else None,
                    "ats_3+": backtest.record(zz[(zz.m_margin - zz.close_spread).abs() >= 3]),
                    "ats_5+": backtest.record(zz[(zz.m_margin - zz.close_spread).abs() >= 5])}
        out[lab] = o
    return out


def accounting(g, r, mk):
    rows = {}
    for s, x in g[g.season >= 2016].groupby("season"):
        gate = x.game_id.isin(mk)
        nd = x.date.dt.month.isin([11, 12])
        rows[int(s)] = {"games": int(len(x)), "rated": int(x.game_id.isin(r.game_id).sum()),
                        "espn_line": int((x.line_src == "espn").sum()), "odds_11am_line": int((x.line_src == "odds_11am").sum()),
                        "no_line": int((x.line_src == "none").sum()), "with_line_pct": round(100 * float((x.line_src != "none").mean()), 1),
                        "with_line_pct_novdec": round(100 * float((x.line_src != "none")[nd].mean()), 1),
                        "with_line_pct_nonconf": round(100 * float((x.line_src != "none")[~x.conf_game].mean()), 1),
                        "neutral_lines_left_out": int((x.neutral & x.line.notna()).sum()),
                        "market_rating_used": int(gate.sum()), "keeps_current_number": int((~gate).sum()),
                        "keeps_current_number_novdec": int((~gate & nd).sum())}
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--cache", help="pickle of the slow ratings step: read if it exists, else written")
    a = ap.parse_args()
    saved_files_only()
    if a.cache and Path(a.cache).exists():
        g, r = pd.read_pickle(a.cache)
    else:
        g, r = features()
        if a.cache:
            pd.to_pickle((g, r), a.cache)
    hist, cur = current_model(r)
    if a.check:
        real = data.all_games
        data.all_games = lambda *x, **k: real(LAST, refresh_current=False)
        bt = backtest.run(LAST, verbose=False)["games"]
        z = cur.set_index("game_id").m_margin
        q = bt.assign(game_id=bt.game_id.astype(str)).set_index("game_id").m_margin
        print("games", len(z), len(q), "largest difference from the board's backtest", float((z - q.reindex(z.index)).abs().max()))
        mk = market(g, *NBA_SET, [2018])
        x = g[g.game_id.isin(mk) & g.line.notna() & ~g.neutral]
        print("2018 market rating against that day's line (no results): correlation", round(float(x.line.corr(x.game_id.map(mk))), 3),
              "average gap", round(float((x.line - x.game_id.map(mk)).abs().mean()), 2), "on", len(x))
        return
    seasons = list(range(2016, LAST + 1))
    act = g.set_index("game_id").margin
    # settings for B and C: tuning seasons, the market rating alone
    grid, common = [], None
    for h, p in GRID:
        mk = market(g, h, p, TUNE)
        k = pd.Series(mk)
        grid.append({"half_life": h, "prev_weight": p, "games": int(len(k)), "mae": round(float((act.reindex(k.index) - k).abs().mean()), 5)})
        assert common is None or common == set(mk)
        common = set(mk)
    best = min(grid, key=lambda x: x["mae"])
    b_set = (best["half_life"], best["prev_weight"])
    mka = market(g, *NBA_SET, seasons)
    mkb = mka if b_set == NBA_SET else market(g, *b_set, seasons)
    specs = {"A": (mka, True), "B": (mkb, True), "C": (mkb, False)}
    res = {"grid": grid, "B_settings": {"half_life": b_set[0], "prev_weight": b_set[1]}, "tuning": {}}
    line = g.set_index("game_id").line
    tuned = {}
    for v, (mk, ib) in specs.items():
        tuned[v] = version(r, hist, cur, mk, ib, TUNE)
        res["tuning"][v] = compare(cur, tuned[v], TUNE)
        res["tuning"][v]["mk_coef"] = {int(s): round(float(x.mk_coef.iloc[0]), 3) for s, x in tuned[v].groupby("season")}
        res["tuning"][v]["against_line"] = against_line(cur, tuned[v], line, TUNE)
    passed = [v for v in specs if res["tuning"][v]["better_on"] == 4]
    res["passed_tuning"] = passed
    res["sample"] = accounting(g, r, specs[passed[0]][0] if passed else mkb)
    if not passed:
        res["verdict"] = "not kept: no version beat the current model on all 4 tuning measures; holdouts not read"
    else:
        v = min(passed, key=lambda x: (res["tuning"][x]["mae"]["diff"], x))
        mk, ib = specs[v]
        res["sample"] = accounting(g, r, mk)
        new = version(r, hist, cur, mk, ib, HOLD1 + HOLD2 + [LAST])
        res["chosen"] = v
        res["holdout_2020_23"], res["holdout_2024_26"] = compare(cur, new, HOLD1), compare(cur, new, HOLD2)
        full = 4 + res["holdout_2020_23"]["better_by_1se"] + res["holdout_2024_26"]["better_by_1se"]
        res["measures_passed"] = f"{full} of 12"
        res["verdict"] = "kept (provisional)" if full == 12 else f"trade-off or not kept: {full} of 12"
        res["reported"] = {"2026_27_to_date": compare(cur, new, [LAST]),
                           "by_season": {s: {k: x[k] for k in MEASURES + ["games"]} for s in HOLD1 + HOLD2 for x in [compare(cur, new, [s])]},
                           "mk_coef": {int(s): round(float(x.mk_coef.iloc[0]), 3) for s, x in new.groupby("season")},
                           "against_line": {n: against_line(cur, new, line, ss) for n, ss in
                                            (("2020_23", HOLD1), ("2024_26", HOLD2), ("2026_27_to_date", [LAST]))}}
        alone = {}
        for n, ss in (("tuning", TUNE), ("2020_23", HOLD1), ("2024_26", HOLD2)):
            x = r[r.season.isin(ss) & r.game_id.isin(mk)]
            alone[n] = {"games": int(len(x)), "market_rating_mae": round(float((x.margin - x.game_id.map(mk)).abs().mean()), 3),
                        "box_score_rating_mae": round(float((x.margin - x.r_margin).abs().mean()), 3)}
        res["reported"]["alone"] = alone
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "results.json").write_text(json.dumps(res, indent=1, default=str))
    print(json.dumps(res, indent=1, default=str))


if __name__ == "__main__":
    main()
