"""Sharp-price flags: Pinnacle's no-vig price sets the fair chance; US books that beat it are flagged."""
import json

import pandas as pd

from nbamodel import sharp


def _event(books):
    return {"home_team": "Boston Celtics", "away_team": "New York Knicks", "bookmakers": [
        {"key": k, "markets": [{"key": "spreads", "outcomes": [
            {"name": "Boston Celtics", "point": hp, "price": hpr}, {"name": "New York Knicks", "point": -hp, "price": apr}]}]}
        for k, hp, hpr, apr in books]}


GAMES = {("Boston Celtics", "New York Knicks"): ("g1", 60)}


def test_no_flag_when_books_match_pinnacle():
    js = [_event([("pinnacle", -5.5, -105, -105), ("draftkings", -5.5, -110, -110)])]
    assert sharp.flags(js, GAMES, "t") == []


def test_extra_points_flagged_on_right_side():
    # Pinnacle: Boston -5.5 at a fair 50/50. DraftKings has Knicks +8.5 at -110: about 59% to cover.
    js = [_event([("pinnacle", -5.5, -105, -105), ("draftkings", -8.5, -110, -110)])]
    rows = sharp.flags(js, GAMES, "t")
    assert len(rows) == 1
    r = rows[0]
    assert r["side"] == "away" and r["team"] == "New York Knicks" and r["spread"] == 8.5
    assert 0.58 < r["fair"] < 0.61 and r["ev"] > 0.1


def test_game_without_pinnacle_or_not_tonight_skipped():
    js = [_event([("draftkings", -8.5, -110, -110)])]
    assert sharp.flags(js, GAMES, "t") == []
    js = [_event([("pinnacle", -5.5, -105, -105), ("draftkings", -8.5, -110, -110)])]
    assert sharp.flags(js, {}, "t") == []


def test_consensus_sign_and_count():
    js = [_event([("pinnacle", -5.5, -105, -105), ("draftkings", -6.5, -110, -110), ("fanduel", -6.0, -110, -110)])]
    assert sharp.consensus(js) == {("Boston Celtics", "New York Knicks"): (6.0, 3)}


def test_grade_record_and_clv(tmp_path, monkeypatch):
    monkeypatch.setattr(sharp, "LOG", tmp_path / "s.csv")
    monkeypatch.setattr(sharp, "OUT", tmp_path / "s.json")
    base = {"home": "H", "away": "A", "minutes_to_tip": 60, "book": "DraftKings", "pin_spread": -5.5,
            "pin_home_price": -105, "pin_away_price": -105, "fair": 0.59}
    rows = [dict(base, fetched_at="2026-11-20T23:00:00+00:00", game_id="g1", side="away", team="A", spread=8.5, price=-110, ev=0.12),
            dict(base, fetched_at="2026-11-20T23:30:00+00:00", game_id="g1", side="away", team="A", spread=7.5, price=-110, ev=0.05),
            dict(base, fetched_at="2026-11-20T23:00:00+00:00", game_id="g2", side="home", team="H", spread=3.0, price=100, ev=0.04)]
    sharp.log(rows)
    sharp.update_tonight(rows[1:], "2026-11-20T23:30:00+00:00")
    from nbamodel import data
    # g1: home won by 8, away +8.5 covers. g2: home lost by 4, home +3 loses.
    monkeypatch.setattr(data, "games", lambda s: pd.DataFrame({"game_id": ["g1", "g2"], "margin": [8, -4]}))
    pre = pd.DataFrame({"game_id": ["g1", "g2"], "fetched_at": ["x", "x"], "line": [6.0, -1.0]})   # + = home favored
    out = sharp.grade(2027, pre)
    rc = out["record"]
    assert (rc["w"], rc["l"], rc["p"]) == (1, 1, 0)
    assert abs(rc["units"] - (100 / 110 - 1)) < 0.01
    # g1 away +8.5 vs closing away +6: +2.5. g2 home +3 vs closing home +1: +2.
    assert rc["avg_clv_pts"] == 2.25 and rc["beat_close_pct"] == 100.0
    assert [r["game_id"] for r in json.loads((tmp_path / "s.json").read_text())["tonight"]] == ["g1", "g2"]


# fix H22 (review finding bb F-07, Dec 14, 2026)
def test_backtest_text_reads_the_row_for_the_bar(tmp_path):
    t = {"ev 0%+": {"n": 145, "win": 0.5586, "roi": 0.0936, "roi_se": 0.0793, "beat_close_pct": 53.8},
         "ev 2%+": {"n": 39, "win": 0.5385, "roi": 0.0249, "roi_se": 0.154, "beat_close_pct": 59.0}}
    p = tmp_path / "t.json"
    p.write_text(json.dumps(t))
    txt = sharp.backtest_text(p, 0.02)
    assert "39 bets" in txt and "+2.5% ± 15.4%" in txt and "59%" in txt and "145" not in txt
    assert "too few bets to tell from zero" in txt
    assert "no backtest row" in sharp.backtest_text(p, 0.07)


def test_live_quote_matches_min_ev_row():
    t = json.loads(sharp.TEST.read_text())[f"ev {round(100 * sharp.MIN_EV)}%+"]
    assert f"{t['n']} bets" in sharp.backtest_text()


def test_best_marks_not_your_book_with_my_alternative():
    base = {"game_id": "g1", "side": "home", "team": "H", "spread": 4.5}
    rows = [dict(base, book="Bally Bet", price=-108, ev=0.046), dict(base, book="DraftKings", price=-113, ev=0.024),
            dict(base, game_id="g2", book="BetRivers", price=-113, ev=0.067),
            dict(base, game_id="g3", book="FanDuel", price=-105, ev=0.03)]
    out = {r["game_id"]: r for r in sharp.best(rows)}
    assert out["g1"]["mine"] is False and out["g1"]["my_book"] == "DraftKings" and out["g1"]["my_price"] == -113
    assert out["g2"]["mine"] is False and "my_book" not in out["g2"]
    assert out["g3"]["mine"] is True


def test_grade_splits_record_by_where_you_bet(tmp_path, monkeypatch):
    monkeypatch.setattr(sharp, "LOG", tmp_path / "s.csv")
    monkeypatch.setattr(sharp, "OUT", tmp_path / "s.json")
    base = {"home": "H", "away": "A", "minutes_to_tip": 60, "pin_spread": -5.5, "pin_home_price": -105,
            "pin_away_price": -105, "fair": 0.59, "side": "away", "team": "A", "spread": 8.5, "price": -110}
    rows = [dict(base, fetched_at="2026-11-20T23:00:00+00:00", game_id="g1", book="Caesars", ev=0.12),
            dict(base, fetched_at="2026-11-20T23:30:00+00:00", game_id="g1", book="DraftKings", ev=0.03),
            dict(base, fetched_at="2026-11-20T23:00:00+00:00", game_id="g2", book="Bally Bet", ev=0.04)]
    sharp.log(rows)
    from nbamodel import data
    monkeypatch.setattr(data, "games", lambda s: pd.DataFrame({"game_id": ["g1", "g2"], "margin": [8, 10]}))
    rc = sharp.grade(2027, None)["record"]
    assert rc["bets"] == 2 and (rc["w"], rc["l"]) == (1, 1)
    assert rc["by_books"]["mine"]["bets"] == 1 and rc["by_books"]["mine"]["w"] == 1      # g1 at DraftKings
    assert rc["by_books"]["other"]["bets"] == 1 and rc["by_books"]["other"]["l"] == 1    # g2, never at his books
