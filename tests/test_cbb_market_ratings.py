"""Market-implied team ratings for the college model (cbbmodel/market.py; review item I21): off by default,
solved only from earlier home-court lines, used only past the 5-line gate."""
import numpy as np
import pandas as pd

from cbbmodel import blend, market


def _games(n=60, neutral_every=0):
    """Round robin of 6 teams with true strengths 0, 2, 4...; the line is exact with a 3-point home court."""
    rows, day = [], pd.Timestamp("2025-11-05")
    for i in range(n):
        h, a = i % 6, (i + 1 + i // 6 % 5) % 6
        if h == a:
            a = (a + 1) % 6
        neu = bool(neutral_every and i % neutral_every == 0)
        rows.append({"game_id": str(i), "season": 2026, "date": day + pd.Timedelta(days=i // 3), "home_id": h, "away_id": a,
                     "neutral": neu, "close_spread": -99.0 if neu else 2.0 * (h - a) + 3.0})
    return pd.DataFrame(rows)


NO_MISS = pd.DataFrame({"game_id": [], "miss_h": [], "miss_a": []})


def test_switched_off():
    assert market.MARKET_RATINGS is False          # goes on only by Ryan's decision, with its whats_live row moved


def test_recovers_strengths_and_ignores_neutral_lines():
    g = _games(240, neutral_every=7)               # neutral lines are nonsense (-99) and must not matter
    st = market.solve(market.lines(g, NO_MISS), g.date.max() + pd.Timedelta(days=1), 2026)
    assert abs(market.margin(st, 5, 0, False) - 13.0) < 1.5
    assert abs(market.margin(st, 5, 0, False) - market.margin(st, 5, 0, True) - st[1]) < 1e-9


def test_uses_only_earlier_days():
    g = _games()
    day = g.date.iloc[45]
    later = g.copy()
    later.loc[later.date >= day, "close_spread"] = 50.0
    a = market.history(g[g.date <= day], market.lines(g, NO_MISS), [2026])
    b = market.history(later[later.date <= day], market.lines(later, NO_MISS), [2026])
    assert a and a == b


def test_gate_needs_five_lined_games_each():
    g = _games(12)
    st = market.solve(market.lines(g, NO_MISS), g.date.max() + pd.Timedelta(days=1), 2026)
    assert max(st[2].values()) < 5 and np.isnan(market.margin(st, 1, 0, False))
    assert np.isnan(market.margin(({}, 0.0, {}), 1, 0, False))        # no lines at all


def test_line_order_and_missing_players(monkeypatch, tmp_path):
    p = tmp_path / "s.csv.gz"
    pd.DataFrame({"game_id": ["0", "1", "2"], "spread": [1.0, 1.0, 1.0]}).to_csv(p, index=False)
    monkeypatch.setattr(market, "STORED", p)
    g = _games(3)
    g["close_spread"] = [7.0, np.nan, np.nan]                          # ESPN's, else logged, else stored
    logged = pd.DataFrame({"game_id": ["0", "1"], "close_spread": [4.0, 4.0]})
    miss = pd.DataFrame({"game_id": ["0"], "miss_h": [2.0], "miss_a": [1.0]})
    y = market.lines(g, miss, logged).set_index("game_id").y
    assert y["0"] == 7.0 + market.K_MISS and y["1"] == 4.0 and y["2"] == 1.0


def test_blend_columns_unchanged_by_default():
    assert "mk_margin" not in blend.COLS
