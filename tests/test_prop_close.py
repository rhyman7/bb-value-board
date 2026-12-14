"""Closing prices for the NBA prop picks (nbamodel/prop_close.py, fix B6)."""
from datetime import datetime, timedelta, timezone

import pandas as pd

from nbamodel import prop_close as C
from nbamodel import proppicks


def _ev():
    """Two books and Pinnacle quoting one player's points; one book has moved its line."""
    def mk(key, line, o, u):
        return {"key": key, "markets": [{"key": "player_points", "outcomes": [
            {"name": "Over", "description": "Michael Porter Jr.", "point": line, "price": o},
            {"name": "Under", "description": "Michael Porter Jr.", "point": line, "price": u}]}]}
    return {"bookmakers": [mk("draftkings", 18.5, -125, -105), mk("betmgm", 19.5, -110, -110),
                           mk("fanduel", 18.5, -120, -110), mk("pinnacle", 18.5, -118, -102)]}


PICK = {"date": "2026-12-05", "game_id": "401", "athlete_id": "9", "name": "Michael Porter Jr", "stat": "points",
        "side": "over", "line": 18.5, "price": -105, "book": "BetMGM", "my_price": -110, "my_book": "DraftKings"}


def test_parse_matches_names_and_books():
    q = C.parse(_ev())
    assert set(q[("michaelporter", "points")]) == {"draftkings", "betmgm", "fanduel", "pinnacle"}
    assert q[("michaelporter", "points")]["pinnacle"][18.5] == {"over": -118, "under": -102}


def test_close_row():
    q = C.parse(_ev())[("michaelporter", "points")]
    r = C.close_row(PICK, q, "2026-12-06T00:05:00+00:00", 25)
    # the pick's book moved to 19.5: no price at 18.5, its line recorded
    assert r["close_book_line"] == 19.5 and r["close_price"] is None and r["price_move"] is None
    assert r["close_my_line"] == 18.5 and r["close_my_price"] == -125
    nv = proppicks.no_vig_power(-118, -102)
    assert r["pin_line"] == 18.5 and abs(r["pin_novig"] - round(nv, 4)) < 1e-9
    assert abs(r["clv_pin"] - round(nv - 1 / proppicks._dec(-105), 4)) < 1e-4 and r["clv_pin"] > 0
    assert r["books_n"] == 2 and r["books_line"] == 18.5          # DK and FD at 18.5; the median of 18.5, 18.5, 19.5
    assert r["clv_books"] is not None and r["clv_pin_my"] is not None


def test_under_side_and_missing_pinnacle():
    q = C.parse(_ev())[("michaelporter", "points")]
    q.pop("pinnacle")
    r = C.close_row({**PICK, "side": "under", "price": 100, "book": "DraftKings", "my_price": None, "my_book": None},
                    q, "t", 20)
    assert r["pin_novig"] is None and r["clv_pin"] is None
    assert r["close_price"] == -105                                # DraftKings' under at 18.5
    assert r["price_move"] > 0                                     # +100 closed at -105: the price shortened
    assert r["books_novig"] < 0.5 and r["clv_pin_my"] is None


def test_books_for_names_pinnacle_and_pick_books_within_ten():
    p = pd.DataFrame([{"book": "Hard Rock", "my_book": "Kalshi"}, {"book": "circasports", "my_book": None}])
    b = C.books_for(p)
    assert b[0] == "pinnacle" and "hardrockbet" in b and "circasports" in b and "kalshi" not in b
    assert len(b) == 10 and len(set(b)) == 10


def test_open_picks_and_coverage(tmp_path, monkeypatch):
    log, closes = tmp_path / "picks.csv", tmp_path / "closes.csv"
    pd.DataFrame([PICK, {**PICK, "stat": "rebounds", "line": 7.5}], columns=proppicks.COLS).to_csv(log, index=False)
    monkeypatch.setattr(proppicks, "LOG", log)
    monkeypatch.setattr(C, "CLOSES", closes)
    assert len(C.open_picks("2026-12-05", ["401"], C.closed_keys(closes))) == 2
    q = C.parse(_ev())[("michaelporter", "points")]
    C.append([C.close_row(PICK, q, "2026-12-06T00:05:00+00:00", 25)], closes)
    assert len(C.open_picks("2026-12-05", ["401"], C.closed_keys(closes))) == 1
    cv = C.coverage("2026-12-05")
    assert int(cv.picks.iloc[0]) == 2 and int(cv.closed.iloc[0]) == 1


def test_run_reads_only_games_inside_the_window(monkeypatch):
    """No key: nothing read. With a key, a game 50 minutes out is left for the next run."""
    now = datetime(2026, 12, 5, 18, 40, tzinfo=timezone.utc)
    soon = pd.DataFrame([{"game_id": "401", "et": now + timedelta(minutes=50), "home_display_name": "A", "away_display_name": "B"}])
    monkeypatch.delenv("ODDS_API_KEY", raising=False)
    assert C.run(now, soon) == 0
    monkeypatch.setenv("ODDS_API_KEY", "x")
    calls = []
    import oddsapi.client as client
    monkeypatch.setattr(client, "get", lambda *a, **k: calls.append(a) or ({}, {}))
    assert C.run(now, soon) == 0 and not calls


def test_summary():
    m = pd.DataFrame({"clv_pin": [0.02, -0.01, 0.03], "clv_books": [0.01, None, 0.0], "price_move": [None] * 3,
                      "clv_pin_my": [None] * 3, "clv_books_my": [None] * 3})
    s = C.summary(m)
    assert s["vs_pinnacle"]["n"] == 3 and s["vs_pinnacle"]["mean_pts"] == 1.33 and s["vs_pinnacle"]["beat_pct"] == 66.7
    assert s["vs_books"]["n"] == 2 and s["same_book_move"] == {"n": 0}


def test_grade_writes_the_clv_block(tmp_path, monkeypatch):
    log, closes, out = tmp_path / "picks.csv", tmp_path / "closes.csv", tmp_path / "pp.json"
    pd.DataFrame([PICK, {**PICK, "stat": "rebounds", "line": 7.5}], columns=proppicks.COLS).to_csv(log, index=False)
    monkeypatch.setattr(proppicks, "LOG", log)
    monkeypatch.setattr(proppicks, "OUT", out)
    monkeypatch.setattr(C, "CLOSES", closes)
    monkeypatch.setattr(proppicks.NBA, "box", lambda *a, **k: pd.DataFrame(
        columns=["game_id", "athlete_id", *proppicks.STATS]))
    C.append([C.close_row(PICK, C.parse(_ev())[("michaelporter", "points")], "t", 25)])
    import datetime as dt
    d = proppicks.grade(2027, dt.date(2026, 12, 5), [])
    assert d["clv"]["picks"] == 2 and d["clv"]["with_close"] == 1 and d["clv"]["vs_pinnacle"]["n"] == 1


# ---- fix H20 (Dec 14, 2026): no re-pick once a game is inside its close window or closed ----------

def test_frozen_games_inside_the_window_tipped_or_closed(tmp_path):
    from datetime import datetime, timedelta, timezone
    from nbamodel import prop_close
    now = datetime(2026, 12, 6, 2, 31, tzinfo=timezone.utc)
    tips = {"near": now + timedelta(minutes=22), "edge": now + timedelta(minutes=35),
            "later": now + timedelta(minutes=90), "gone": now - timedelta(minutes=5), "closed": now + timedelta(hours=2)}
    closes = tmp_path / "closes.csv"
    closes.write_text("closed_at,date,game_id\n2026-12-06T01:00:00+00:00,2026-12-05,closed\n2026-12-05T01:00:00+00:00,2026-12-04,later\n")
    assert prop_close.frozen_games("2026-12-05", tips, now, closes) == {"near", "edge", "gone", "closed"}


def test_log_keeps_the_picks_of_frozen_games(tmp_path, monkeypatch):
    from datetime import date
    import pandas as pd
    from nbamodel import proppicks
    monkeypatch.setattr(proppicks, "LOG", tmp_path / "picks.csv")
    day = date(2026, 12, 5)
    row = lambda g, name, line: {"date": day.isoformat(), "game_id": g, "athlete_id": 1, "name": name, "team": "POR",
                                 "opp": "MEM", "stat": "points", "side": "under", "line": line, "price": -110,
                                 "book": "DraftKings", "chance": 0.55, "edge": 0.04}
    proppicks.log(day, [row("g1", "Scoot Henderson", 15.5), row("g2", "Ja Morant", 22.5)], {"g1", "g2"})
    # a later build re-picks both games; g1 is inside its close window
    proppicks.log(day, [row("g1", "Scoot Henderson", 16.5), row("g2", "Ja Morant", 23.5)], {"g1", "g2"}, frozen={"g1"})
    lp = pd.read_csv(proppicks.LOG, dtype={"game_id": str})
    assert set(zip(lp.game_id, lp.line)) == {("g1", 15.5), ("g2", 23.5)}
