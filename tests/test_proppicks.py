from datetime import date

import numpy as np

from nbamodel import propprob, proppicks
from oddsapi.props import _best


def test_chances_sum_to_one_and_push_on_whole_lines():
    po, pu, pp = propprob.chances(np.array([2.0, 2.0, 25.0]), np.array([1.5, 2.0, 24.5]), 0.05)
    assert np.allclose(po + pu + pp, 1)
    assert pp[0] == 0 and pp[1] > 0 and pp[2] == 0


def test_best_price_skips_offshore_books():
    b = _best([(24.5, -110, -110, "draftkings"), (24.5, -105, -115, "fanduel"), (24.5, 120, 120, "bovada")])
    assert {k: b[k] for k in ("best_over", "best_over_book", "best_under", "best_under_book")} == \
        {"best_over": -105, "best_over_book": "fanduel", "best_under": -110, "best_under_book": "draftkings"}


def test_best_price_also_names_the_best_at_draftkings_or_fanduel():
    """oddsapi.props._best: the best price anywhere legal, and beside it the best where Ryan bets."""
    b = _best([(24.5, -110, -110, "draftkings"), (24.5, -112, -108, "fanduel"), (24.5, 100, -125, "betmgm")])
    assert (b["best_over"], b["best_over_book"]) == (100, "betmgm")
    assert (b["mine_over"], b["mine_over_book"], b["mine_under"], b["mine_under_book"]) == (-110, "draftkings", -108, "fanduel")
    assert "mine_over" not in _best([(24.5, 100, -125, "betmgm")])                 # neither book quotes it


def test_picks_need_edge_at_best_price():
    row = {"id": 1, "name": "A", "team": "NY", "opp": "BOS", "points": 20.5, "rebounds": 5.0, "assists": 3.0, "threes": 2.6,
           "props": {"threes": {"line": 2.5, "over": -140, "under": 110, "books": 7, "best_over": -130,
                                "best_over_book": "betmgm", "best_under": 120, "best_under_book": "williamhill_us"},
                     "points": {"line": 20.5, "over": -110, "under": -110, "books": 7, "best_over": -110,
                                "best_over_book": "fanduel", "best_under": -110, "best_under_book": "fanduel"}}}
    out = proppicks.picks(date(2026, 11, 19), {"1": {"home": [row], "away": []}})
    assert [(p["stat"], p["side"], p["book"]) for p in out] == [("threes", "under", "Caesars")]
    assert all(p["edge"] >= 0.03 for p in out)


def test_pick_at_another_book_carries_the_price_at_ryans_books():
    """A pick keeps its best price wherever that is, and says what DraftKings or FanDuel offer for
    the same bet (my_price, my_book, my_edge), so the page can mark it and filter to his books."""
    row = {"id": 1, "name": "A", "team": "NY", "opp": "BOS", "points": 20.5, "rebounds": 5.0, "assists": 3.0, "threes": 2.6,
           "props": {"threes": {"line": 2.5, "over": -140, "under": 110, "books": 7, "best_over": -130, "best_over_book": "betmgm",
                                "best_under": 120, "best_under_book": "circasports",
                                "mine_over": -145, "mine_over_book": "fanduel", "mine_under": 112, "mine_under_book": "draftkings"}}}
    out = proppicks.picks(date(2026, 11, 19), {"1": {"home": [row], "away": []}})
    assert len(out) == 1
    p = out[0]
    assert (p["book"], p["price"], p["my_book"], p["my_price"]) == ("Circa", 120, "DraftKings", 112)
    assert 0 < p["my_edge"] < p["edge"]
    assert set(proppicks.COLS) >= {"my_price", "my_book", "my_edge"}
    assert "2%+" in proppicks.BACKTEST_NOTE and "0.6871" in proppicks.BACKTEST_NOTE


def test_tonights_picks_survive_the_csv_round_trip(tmp_path, monkeypatch):
    """A pick with no price at DraftKings or FanDuel is blank in the log; read back it is NaN, which
    the strict JSON write would refuse. grade() must still write the file."""
    import json
    import pandas as pd
    row = {c: None for c in proppicks.COLS}
    row.update({"date": "2026-12-03", "game_id": "1", "athlete_id": 1, "name": "A", "team": "NY", "opp": "BOS", "stat": "points",
                "side": "over", "line": 20.5, "price": 120, "book": "BetMGM", "chance": 0.5, "model_chance": 0.6, "market_chance": 0.45,
                "edge": 0.1, "projection": 22.0})
    monkeypatch.setattr(proppicks, "LOG", tmp_path / "none.csv")
    monkeypatch.setattr(proppicks, "OUT", tmp_path / "out.json")
    pd.DataFrame([row], columns=proppicks.COLS).to_csv(tmp_path / "log.csv", index=False)
    tonight = pd.read_csv(tmp_path / "log.csv").to_dict("records")
    proppicks.grade(2027, date(2026, 12, 3), tonight)
    out = json.loads((tmp_path / "out.json").read_text())
    assert out["tonight"][0]["my_price"] is None and out["tonight"][0]["price"] == 120
    assert out["my_books"] == ["DraftKings", "FanDuel", "Kalshi"] and out["min_edge"] > 0


def test_kalshi_joins_only_at_its_rungs_and_after_its_fee():
    """oddsapi.props: Kalshi's alternate rungs, priced after the taker fee, become the best price
    (and the best at Ryan's books) only where the consensus line is one of them."""
    from oddsapi import props as OP
    assert OP.kalshi_net(-150) == -161 and OP.kalshi_net(100) == -107 and OP.kalshi_net(400) < 400
    ev = {"bookmakers": [
        {"key": "kalshi", "markets": [{"key": "player_assists_alternate", "outcomes": [
            {"name": "Over", "description": "Trae Young", "point": 7.5, "price": 130},
            {"name": "Under", "description": "Trae Young", "point": 7.5, "price": -150},
            {"name": "Over", "description": "Trae Young", "point": 9.5, "price": 300}]},
            {"key": "player_points", "outcomes": [{"name": "Over", "description": "Trae Young", "point": 24.5, "price": 100}]}]},
        {"key": "draftkings", "markets": [{"key": "player_assists_alternate", "outcomes": [
            {"name": "Over", "description": "Trae Young", "point": 7.5, "price": 500}]}]}]}
    k = OP.parse_kalshi(ev)
    assert set(k) == {("traeyoung", "assists")} and set(k[("traeyoung", "assists")]) == {7.5, 9.5}
    rungs = k[("traeyoung", "assists")]
    base = lambda line: {"line": line, "over": -110, "under": -110, "books": 5, "best_over": 105, "best_over_book": "betmgm",
                         "best_under": -105, "best_under_book": "fanduel", "mine_over": -112, "mine_over_book": "fanduel",
                         "mine_under": -105, "mine_under_book": "fanduel"}
    e = OP.with_kalshi(base(7.5), rungs)
    assert e["kalshi_over"] == OP.kalshi_net(130) and e["kalshi_under"] == OP.kalshi_net(-150)
    assert (e["best_over"], e["best_over_book"]) == (OP.kalshi_net(130), "kalshi")         # +118 after the fee beats +105
    assert (e["mine_over"], e["mine_over_book"]) == (OP.kalshi_net(130), "kalshi")
    assert (e["best_under"], e["best_under_book"], e["mine_under_book"]) == (-105, "fanduel", "fanduel")   # -161 does not beat -105
    assert OP.with_kalshi(base(8.5), rungs) == base(8.5)                                      # not one of Kalshi's rungs
    assert OP.with_kalshi(base(7.5), None) == base(7.5)
    no_mine = {k_: v for k_, v in base(7.5).items() if not k_.startswith("mine_")}
    assert OP.with_kalshi(no_mine, rungs)["mine_under_book"] == "kalshi"                      # the only one of his books with a price
    assert proppicks.BOOKS["kalshi"] == "Kalshi" and "Kalshi" in proppicks.MY_BOOKS


def test_prop_names_match_whatever_the_suffix_period_or_accent():
    """oddsapi.props._norm: ESPN's "Michael Porter Jr." and the feed's "Michael Porter Jr" are one
    player (they were not, and six regulars never got a prop line)."""
    from oddsapi.props import _norm
    for espn, feed in (("Michael Porter Jr.", "Michael Porter Jr"), ("Jabari Smith Jr.", "Jabari Smith Jr"), ("Wendell Carter Jr.", "Wendell Carter"),
                       ("Jaime Jaquez Jr.", "Jaime Jaquez Jr."), ("Walter Clayton Jr.", "WALTER CLAYTON JR"), ("Morez Johnson Jr.", "Morez Johnson, Jr."),
                       ("Trey Murphy III", "Trey Murphy"), ("Ron Holland II", "Ron Holland II"), ("Luka Dončić", "Luka Doncic"),
                       ("P.J. Washington", "PJ Washington"), ("Shai Gilgeous-Alexander", "Shai Gilgeous Alexander"), ("Kelly Oubre Jr.", "Kelly Oubre Sr")):
        assert _norm(espn) == _norm(feed), (espn, feed)
    assert _norm("Torii Hunter") == "toriihunter"             # "ii" inside a name stays
    assert _norm("Jaren Jackson Jr.") != _norm("Jaren Johnson Jr.") and _norm("V") == "v" and _norm(None) == ""


def test_the_earlier_of_two_listed_games_between_the_same_teams_is_tonights():
    from oddsapi.props import event_ids
    ev = [{"id": "fri", "home_team": "Miami Heat", "away_team": "Chicago Bulls", "commence_time": "2026-12-05T00:40:00Z"},
          {"id": "wed", "home_team": "Miami Heat", "away_team": "Chicago Bulls", "commence_time": "2026-12-03T00:40:00Z"},
          {"id": "x", "home_team": "Utah Jazz", "away_team": "Miami Heat", "commence_time": "2026-12-04T02:00:00Z"}]
    assert event_ids(ev) == {("Miami Heat", "Chicago Bulls"): "wed", ("Utah Jazz", "Miami Heat"): "x"}
    assert event_ids(list(reversed(ev)))[("Miami Heat", "Chicago Bulls")] == "wed" and event_ids([]) == {}
