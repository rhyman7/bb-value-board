"""Market-implied team ratings for the college model: each team's strength solved from earlier point spreads.

Switched OFF (`MARKET_RATINGS`) [whats_live: cbb-market-ratings]. It passed its pre-set test on Dec 22, 2026
(review item I21, 12 of 12 measures; experiments/cbb_market_ratings_test.py, README "College: market-implied
team ratings"). Ryan chose to log it in a shadow column first and decide after the Apr 19, 2027 rechecks,
because two reads in April score this season's live college model as it stands.

For each game day, every earlier home-court line (this season, plus last season at PREV_WEIGHT, recency
weighted) is fitted as

    line + K_MISS * (missing_home - missing_away) = home court + R_home - R_away

Neutral-court lines are never used: ESPN's file has some on the wrong team in past seasons. The rating is used only when
both teams have MIN_LINED earlier lined home-court games this season; other games keep the current number.
The settings are the test's version B; don't change them without a new pre-set test.

Lines: ESPN's from hoopR's play-by-play; for a game without one, the last line this board logged before tip
(docs/lines/cbb_lines.csv), then the 11 AM consensus in data/cbb_11am_lines.csv.gz (2020-21 to 2025-26, the
median across books in data/odds/, matched to ESPN's games by the test's own code).
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

MARKET_RATINGS = False       # True: the board uses them
HALF_LIFE = 120.0            # days
PREV_WEIGHT = 0.5            # last season's lines, before the recency decay
K_MISS = 0.62                # points per unit of missing-player value (the college model's own, 2016-17)
MIN_LINED = 5
RIDGE, HCA_RIDGE = 3.0, 0.01
STORED = Path(__file__).resolve().parent.parent / "data" / "cbb_11am_lines.csv.gz"


def lines(g: pd.DataFrame, miss: pd.DataFrame, logged: pd.DataFrame | None = None) -> pd.DataFrame:
    """The home-court lines the ratings are solved from: season, date, home_id, away_id, y (the line with the
    missing players added back). `miss` has game_id, miss_h, miss_a; `logged` is nbamodel.lines.last_lines."""
    x = g[["game_id", "season", "date", "home_id", "away_id", "neutral", "close_spread"]].copy()
    x["game_id"] = x.game_id.astype(str)
    line = x.close_spread.astype(float)
    if logged is not None and len(logged):
        line = line.fillna(x.game_id.map(dict(zip(logged.game_id.astype(str), logged.close_spread.astype(float)))))
    if STORED.exists():
        s = pd.read_csv(STORED, dtype={"game_id": str})
        line = line.fillna(x.game_id.map(dict(zip(s.game_id, s.spread))))
    m = miss.assign(game_id=miss.game_id.astype(str)).drop_duplicates("game_id").set_index("game_id")
    adj = x.game_id.map(m.miss_h).fillna(0.0) - x.game_id.map(m.miss_a).fillna(0.0)
    x["y"] = line + K_MISS * adj
    return x[x.y.notna() & ~x.neutral.astype(bool)].sort_values(["date", "game_id"])


def solve(ln: pd.DataFrame, day, season: int):
    """Ratings from the lines before `day`: ({team: R}, home court, {team: lined games this season})."""
    day = pd.Timestamp(day)
    h = ln[ln.season.isin([season - 1, season]) & (ln.date < day)]
    if h.empty:
        return {}, 0.0, {}
    teams = sorted(set(h.home_id) | set(h.away_id))
    idx = {t: i for i, t in enumerate(teams)}
    n = len(teams)
    hi, ai = h.home_id.map(idx).to_numpy(), h.away_id.map(idx).to_numpy()
    cur = (h.season == season).to_numpy()
    w = 0.5 ** ((day - h.date).dt.days.to_numpy(float) / HALF_LIFE) * np.where(cur, 1.0, PREV_WEIGHT)
    y = h.y.to_numpy(float)
    A, b = np.zeros((n + 1, n + 1)), np.zeros(n + 1)
    cols = [(hi, 1.0), (ai, -1.0), (np.full(len(h), n), 1.0)]
    for ci, si in cols:
        np.add.at(b, ci, w * si * y)
        for cj, sj in cols:
            np.add.at(A, (ci, cj), w * si * sj)
    pen = np.full(n + 1, RIDGE)
    pen[n] = HCA_RIDGE
    A[np.diag_indices(n + 1)] += pen
    r = np.linalg.solve(A, b)
    cnt = np.bincount(hi[cur], minlength=n) + np.bincount(ai[cur], minlength=n)
    return {t: float(r[i]) for t, i in idx.items()}, float(r[n]), {t: int(cnt[i]) for t, i in idx.items()}


def margin(state, home_id, away_id, neutral) -> float:
    """The market-implied margin, or NaN when either team is short of MIN_LINED lined games."""
    R, hca, cnt = state
    if cnt.get(home_id, 0) < MIN_LINED or cnt.get(away_id, 0) < MIN_LINED:
        return float("nan")
    return R[home_id] - R[away_id] + (0.0 if neutral else hca)


def history(g: pd.DataFrame, ln: pd.DataFrame, seasons) -> dict[str, float]:
    """{game_id: market-implied margin before the game}, for the games past the gate."""
    out = {}
    for s in seasons:
        for day, todays in g[g.season == s].groupby("date"):
            st = solve(ln, day, s)
            if max(st[2].values(), default=0) < MIN_LINED:
                continue
            for x in todays.itertuples():
                m = margin(st, x.home_id, x.away_id, bool(x.neutral))
                if m == m:
                    out[str(x.game_id)] = m
    return out


class Live:
    """The board's model with the market ratings in all three formulas, for games not yet played. Built only
    when MARKET_RATINGS is on. `g_done` are the games before `today`, `rated` and `hist` the pipeline's own
    frames (hist from blend.history); every formula is fitted on earlier seasons only."""

    def __init__(self, g_done, rated, hist, season, today, logged=None):
        from . import backtest, blend
        ln = lines(g_done, rated[["game_id", "miss_h", "miss_a"]], logged)
        mk = history(g_done, ln, sorted(int(s) for s in rated.season.unique() if s < season))
        self.feats, self.cols = backtest.FEATURES + ["mk_margin"], blend.COLS + ["mk_margin"]
        t = rated[rated.season < season].copy()
        t["mk_margin"] = t.game_id.astype(str).map(mk)
        t = t.dropna(subset=["mk_margin"])
        X = t[self.feats].to_numpy(float)
        self.coef = dict(zip(self.feats, np.linalg.solve(X.T @ X + np.eye(len(self.feats)), X.T @ t.margin.to_numpy(float))))
        h = hist[hist.season < season].copy()
        h["mk_margin"] = h.game_id.astype(str).map(mk).fillna(h.r_margin)
        self.models = blend.fit(h, self.cols)
        self.state = solve(ln, today, season)

    def predict(self, row: pd.DataFrame, home_id, away_id):
        """`row` is one game with the blend's inputs (blend.today). Returns the predicted row, or None when
        the game keeps the current number."""
        from . import backtest, blend
        m = margin(self.state, home_id, away_id, bool(row.neutral.iloc[0]))
        if m != m:
            return None
        row = row.assign(mk_margin=m)
        return blend.predict(backtest.predict(row, self.coef), self.models, self.cols)
