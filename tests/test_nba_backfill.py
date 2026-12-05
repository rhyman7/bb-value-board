"""Fix C8: NBA early-season closes backfilled from the Odds API, read by the live market ratings."""
from datetime import datetime, timezone

import pandas as pd

from nbamodel import lines as line_log
from oddsapi import nba_backfill as nb


def _book(home_pt, total, home="Boston Celtics"):
    return {"key": "x", "markets": [
        {"key": "spreads", "outcomes": [{"name": home, "point": home_pt}, {"name": "Other", "point": -home_pt}]},
        {"key": "totals", "outcomes": [{"name": "Over", "point": total}, {"name": "Under", "point": total}]}]}


def test_consensus_median_and_sign():
    tip = pd.Timestamp("2026-10-22T23:30:00Z")
    snap = {"data": [{"home_team": "Boston Celtics", "away_team": "New York Knicks", "commence_time": "2026-10-22T23:40:00Z",
                      "bookmakers": [_book(-5.5, 220.5), _book(-6.0, 221.5), _book(-5.0, 221.0), {"key": "y", "markets": []}]}]}
    sp, tot, n = nb.consensus(snap, "Boston Celtics", "New York Knicks", tip)
    assert sp == 5.5 and tot == 221.0 and n == 3        # + = home favored, books without both left out


def test_consensus_no_match():
    tip = pd.Timestamp("2026-10-22T23:30:00Z")
    snap = {"data": [{"home_team": "Boston Celtics", "away_team": "New York Knicks", "commence_time": "2026-10-24T23:30:00Z",
                      "bookmakers": [_book(-5.5, 220.5)]}]}
    assert nb.consensus(snap, "Boston Celtics", "New York Knicks", tip) is None     # wrong day
    assert nb.consensus(snap, "Miami Heat", "New York Knicks", tip) is None


def test_todo_skips_logged_done_and_future():
    sched = pd.DataFrame({
        "game_id": [1, 2, 3, 4, 5], "season_type": [2, 2, 2, 2, 3],
        "date": ["2026-10-21T23:00Z", "2026-10-21T23:00Z", "2026-10-22T00:00Z", "2026-12-30T00:00Z", "2026-10-21T23:00Z"],
        "home_display_name": ["LA Clippers", "Boston Celtics", "Miami Heat", "Miami Heat", "Miami Heat"],
        "away_display_name": ["Utah Jazz", "Utah Jazz", "Utah Jazz", "Utah Jazz", "Utah Jazz"]})
    t = nb.todo(sched, {"2"}, {"3"}, datetime(2026, 12, 5, tzinfo=timezone.utc))
    assert list(t.game_id) == ["1"]
    assert t.home_name.iloc[0] == "Los Angeles Clippers"


def test_backfill_lines_reads_file(tmp_path, monkeypatch):
    f = tmp_path / "bf.csv"
    pd.DataFrame([{"game_id": "9", "close_spread": 3.5, "close_total": 220.0},
                  {"game_id": "10", "close_spread": None, "close_total": None}]).to_csv(f, index=False)
    monkeypatch.setitem(line_log.BACKFILL, "nba", f)
    b = line_log.backfill_lines("nba")
    assert list(b.game_id) == ["9"]
    monkeypatch.setitem(line_log.BACKFILL, "nba", tmp_path / "none.csv")
    assert line_log.backfill_lines("nba").empty


def test_live_market_counts_backfill(monkeypatch):
    """The backfilled closes count toward market.MIN_THIS_SEASON like hoopR's closes and the log."""
    from nbamodel import availability, data, market, pipeline
    teams = list(range(1, 11))
    rows = []
    for i in range(160):
        h, a = teams[i % 10], teams[(i * 3 + 1) % 10]
        if h == a:
            a = teams[(i + 5) % 10]
        rows.append({"game_id": str(i), "season": 2027, "date": pd.Timestamp("2026-10-21") + pd.Timedelta(days=i // 8),
                     "home_id": h, "away_id": a, "neutral": False})
    g = pd.DataFrame(rows)
    empty = pd.DataFrame(columns=["game_id", "close_spread", "close_total"])
    monkeypatch.setattr(data, "closing_lines", lambda: empty.assign(n_books=None))
    monkeypatch.setattr(line_log, "last_lines", lambda lg: empty)
    monkeypatch.setattr(availability, "missing_value", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("offline")))
    bf = pd.DataFrame({"game_id": [str(i) for i in range(155)], "close_spread": 2.0, "close_total": 222.0})
    monkeypatch.setattr(line_log, "backfill_lines", lambda lg: bf)
    day = pd.Timestamp("2026-12-05")
    assert pipeline.live_market(g, 2027, day) is not None
    assert pipeline.MARKET_GAMES == 155
    monkeypatch.setattr(line_log, "backfill_lines", lambda lg: bf.head(100))
    assert pipeline.live_market(g, 2027, day) is None
    assert pipeline.MARKET_GAMES == 100 < market.MIN_THIS_SEASON


def test_live_market_reads_logged_totals(monkeypatch):
    """Regression (C8): a logged total must be read as a number, not as DataFrame.lt."""
    from nbamodel import availability, data, pipeline
    rows = [{"game_id": str(i), "season": 2027, "date": pd.Timestamp("2026-10-21") + pd.Timedelta(days=i // 8),
             "home_id": 1 + i % 10, "away_id": 1 + (i + 1 + i // 10) % 10, "neutral": False} for i in range(200)]
    g = pd.DataFrame(rows)
    g = g[g.home_id != g.away_id]
    empty = pd.DataFrame(columns=["game_id", "close_spread", "close_total"])
    monkeypatch.setattr(data, "closing_lines", lambda: empty.assign(n_books=None))
    logged = pd.DataFrame({"game_id": g.game_id, "close_spread": 1.5, "close_total": 224.0})
    logged.loc[logged.index[:5], "close_total"] = None      # a spread logged with no total
    monkeypatch.setattr(line_log, "last_lines", lambda lg: logged)
    monkeypatch.setattr(line_log, "backfill_lines", lambda lg: empty)
    monkeypatch.setattr(availability, "missing_value", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("offline")))
    R, hca, mu, T = pipeline.live_market(g, 2027, pd.Timestamp("2026-12-05"))
    assert abs(mu - 224.0) < 1e-6
    assert pipeline.MARKET_GAMES == len(g) - 5
