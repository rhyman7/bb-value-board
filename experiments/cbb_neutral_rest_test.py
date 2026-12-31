"""N4 part 3: nearby crowd and short rest on neutral courts, college basketball. Pre-set test.

Rule (edge-model-archive claude/plan-n4-college-basketball-march-2026-12-30.md, part 3 and its amendments,
saved before the run):
- N: +1 if only the listed home team's usual home state is the venue's, -1 if only the other's, else 0.
- R1: away team on a back-to-back minus home team on one.  R2: away team's games in the 3 days before minus
  the home team's.  NR: N plus the rest form chosen on tuning (lower average miss; a tie takes R1).
- All are 0 at home courts, and go into all three formulas the board averages. Fitted on earlier seasons only.
- Tuning 2018-2020, holdout 2021-2026, neutral games. Measures: average miss, squared miss, Brier of
  1/(1+exp(-margin/6.5)). Pass: better on all 3 on tuning, or the holdout is not read for that version; then
  better on all 3 on the holdout, each by at least 1 standard error, paired and clustered by date.
- If more than one passes: NR; if NR fails and one part passes, that part; if both parts pass without NR, a trade-off.
Nothing here changes a board.

    python -m experiments.cbb_neutral_rest_test --stage tune
    python -m experiments.cbb_neutral_rest_test --stage holdout     # only versions that passed tuning
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from cbbmodel import availability, backtest as B, blend, data, lineup, ratings, roster, spots
from nbamodel.ratings import rating_projection
from nbamodel.scoring import murphy_pair

LAST = 2026
TUNE, HOLD = [2018, 2019, 2020], [2021, 2022, 2023, 2024, 2025, 2026]
OUT = Path(__file__).resolve().parent.parent / "docs" / "cbb" / "neutral_rest_test.json"
TERMS = {"N": ["t_near"], "R1": ["t_b2b"], "R2": ["t_g3"]}


def terms(g):
    """The three candidate terms, one row per game, 0 at home courts."""
    home = g[~g.neutral & g.venue_address_state.notna()]
    state = home.groupby(["season", "home_id"]).venue_address_state.agg(lambda v: v.mode().iloc[0]).to_dict()
    sh = pd.Series([state.get(k) for k in zip(g.season, g.home_id)], index=g.index)
    sa = pd.Series([state.get(k) for k in zip(g.season, g.away_id)], index=g.index)
    v = g.venue_address_state
    known = v.notna() & sh.notna() & sa.notna()
    near = ((sh == v).astype(float) - (sa == v).astype(float)).where(known, 0.0)
    b2b = (g.rest_a == 0).astype(float) - (g.rest_h == 0).astype(float)
    days = {}
    for r in g.itertuples():
        for t in (r.home_id, r.away_id):
            days.setdefault((r.season, t), []).append(r.date)
    n3 = lambda s, t, d: sum(pd.Timedelta(0) < d - x <= pd.Timedelta(days=3) for x in days[(s, t)])
    g3 = pd.Series([float(n3(r.season, r.away_id, r.date) - n3(r.season, r.home_id, r.date)) if r.neutral else 0.0 for r in g.itertuples()], index=g.index)
    on = g.neutral.astype(float)
    return pd.DataFrame({"game_id": g.game_id, "t_near": near * on, "t_b2b": b2b * on, "t_g3": g3, "state_known": known})


def rated_games():
    """backtest.run's inputs, to the last finished season, plus the candidate terms."""
    g = data.all_games(LAST, refresh_current=False)
    seasons = list(range(B.FIRST_RATED, LAST + 1))
    r = rating_projection(ratings.walk_forward(g, B.SETTINGS, seasons=seasons, shifts=roster.prior_shift(seasons)))
    r = r.merge(availability.missing_value(g, seasons)[["game_id", "miss_h", "miss_a"]], on="game_id", how="left")
    r = r.merge(lineup.history(g, seasons, current=LAST)[["game_id", "lineup_diff"]], on="game_id", how="left")
    r = B.add_features(r)
    r = r.merge(spots.spots(g, r), on="game_id", how="left")
    r["far_road_diff"] = r.far_road_diff.fillna(0.0)
    return r.merge(terms(g), on="game_id", how="left")


def forecast(rated, extra, upto):
    """The board's number for each season to `upto`, with the extra terms in all three formulas."""
    keep, B.FEATURES = B.FEATURES, B.FEATURES + extra
    try:
        coefs, parts = {}, []
        for s in range(B.FIRST_RATED + 2, upto + 1):
            coefs[s] = B.fit(rated[rated.season < s])
            parts.append(B.predict(rated[rated.season == s], coefs[s]))
        h, _ = blend.history(pd.concat(parts, ignore_index=True), B.FIRST_RATED, upto)
        cols = blend.COLS + extra
        out = [blend.predict(h[h.season == s], blend.fit(h[h.season < s], cols), cols) if s > B.FIRST_RATED + 2
               else h[h.season == s].assign(m_ratings=lambda d: d.m_margin) for s in range(B.FIRST_RATED + 2, upto + 1)]
    finally:
        B.FEATURES = keep
    return pd.concat(out, ignore_index=True), {s: {e: round(float(c[e]), 3) for e in extra} for s, c in coefs.items()}


def win(m):
    return 1 / (1 + np.exp(-np.asarray(m, float) / 6.5))


def paired(cur, new, date):
    """Mean of new minus current, and its standard error clustered by date."""
    d = pd.Series(np.asarray(new, float) - np.asarray(cur, float))
    s = (d - d.mean()).groupby(np.asarray(date)).sum()
    k = len(s)
    return float(d.mean()), float(np.sqrt(k / (k - 1) * (s ** 2).sum()) / len(d))


def losses(m, margin):
    y = (margin > 0).astype(float)
    return {"miss": (margin - m).abs(), "squared": (margin - m) ** 2, "brier": (win(m) - y) ** 2}


def compare(cur, new):
    """Every measure, new minus current (negative = better), on the same games."""
    new = new.set_index("game_id").loc[cur.game_id].reset_index()
    a, b = losses(cur.m_margin, cur.margin), losses(new.m_margin, new.margin)
    out = {"games": int(len(cur)), "moved_0.1": int((np.abs(new.m_margin.to_numpy() - cur.m_margin.to_numpy()) >= 0.1).sum()), "measures": {}}
    for k in a:
        d, se = paired(a[k], b[k], cur.date)
        out["measures"][k] = {"current": round(float(a[k].mean()), 5), "new": round(float(b[k].mean()), 5), "diff": round(d, 6), "se": round(se, 6),
                              "se_better": round(-d / se, 2) if se else 0.0}
    mp = murphy_pair(win(cur.m_margin), win(new.m_margin), (cur.margin > 0).astype(float))
    out["murphy"] = json.loads(json.dumps(mp, default=float))
    return out


def better(c, bar=0.0):
    return {k: bool(v["diff"] < 0 and v["se_better"] >= bar) for k, v in c["measures"].items()}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", choices=["tune", "holdout"], required=True)
    a = ap.parse_args()
    rated = rated_games()
    if a.stage == "tune":
        upto, seasons = TUNE[-1], TUNE
        rated = rated[rated.season <= upto]
        res = {"rule": __doc__.split("\n\n")[1], "tuning": {}}
        names = dict(TERMS)
    else:
        upto, seasons = HOLD[-1], HOLD
        res = json.loads(OUT.read_text())
        names = {k: v for k, v in res["versions"].items() if k in res["to_holdout"]}
        res["holdout"], res["reported"] = {}, {}
        if not names:
            raise SystemExit("no version passed tuning: the holdout is not read")
    base, _ = forecast(rated, [], upto)
    pick = lambda d, neutral=True: d[d.season.isin(seasons) & (d.neutral == neutral)]
    if a.stage == "tune":
        for k, ex in names.items():
            f, co = forecast(rated, ex, upto)
            res["tuning"][k] = {**compare(pick(base), pick(f)), "coefficients": co}
        miss = {k: res["tuning"][k]["measures"]["miss"]["new"] for k in ("R1", "R2")}
        rest = "R2" if miss["R2"] < miss["R1"] else "R1"
        names["NR"] = TERMS["N"] + TERMS[rest]
        f, co = forecast(rated, names["NR"], upto)
        res["tuning"]["NR"] = {**compare(pick(base), pick(f)), "coefficients": co}
        ok = {k: all(better(v).values()) for k, v in res["tuning"].items()}
        res.update({"rest_form": rest, "versions": names, "passed_tuning": ok, "to_holdout": [k for k in ("N", rest, "NR") if ok[k]]})
        n = pick(rated)
        res["accounting_tuning"] = account(n)
    else:
        n = pick(rated)
        res["accounting_holdout"] = account(n)
        line = B.with_book_line(pick(base))
        has = line.dropna(subset=["close_spread"])
        y = (has.margin > 0).astype(float)
        res["reported"]["books"] = {"games": int(len(has)), "miss": round(float((has.margin - has.close_spread).abs().mean()), 3),
                                    "brier": round(float(((win(has.close_spread) - y) ** 2).mean()), 5),
                                    "current_miss": round(float((has.margin - has.m_margin).abs().mean()), 3),
                                    "current_brier": round(float(((win(has.m_margin) - y) ** 2).mean()), 5), "current_record": B.record(has)}
        for k, ex in names.items():
            f, co = forecast(rated, ex, upto)
            c = compare(pick(base), pick(f))
            res["holdout"][k] = {**c, "coefficients": co, "passes": better(c, 1.0)}
            late = lambda d: d[d.date.dt.month.isin([3, 4])]
            fl = B.with_book_line(pick(f)).dropna(subset=["close_spread"])
            res["reported"][k] = {"march_april": compare(late(pick(base)), late(pick(f))), "home_court": compare(pick(base, False), pick(f, False)),
                                  "record_vs_books": B.record(fl)}
        res["kept"] = {k: all(v["passes"].values()) for k, v in res["holdout"].items()}
    OUT.write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1))


def account(n):
    return {int(s): {"neutral": int(len(x)), "venue_state": int(x.venue_address_state.notna().sum()), "all_states_known": int(x.state_known.sum()),
                     **{k: int((x[c[0]] != 0).sum()) for k, c in TERMS.items()}} for s, x in n.groupby("season")}


if __name__ == "__main__":
    main()
