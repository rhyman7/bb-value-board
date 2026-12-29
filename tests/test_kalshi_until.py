"""Second review F19 (Dec 29, 2026): the Kalshi end date, oddsapi.books.KALSHI_UNTIL.

Empty (None), nothing changes: Kalshi is one of Ryan's books. Set, Kalshi is a price he sees from that
US Eastern day on, and log rows keep the book list of their own day."""
import pandas as pd
import pytest

from nbamodel import proppicks as P, sharp as S
from oddsapi import books as B, props as OP


@pytest.fixture
def closed(monkeypatch):
    monkeypatch.setattr(B, "KALSHI_UNTIL", "2026-12-20")


AT = [(24.5, -110, -112, "draftkings"), (24.5, -115, -108, "fanduel"), (24.5, 100, -125, "betmgm")]
RUNGS = {24.5: {"over": 130, "under": 105}}


def test_switched_off_is_todays_behaviour():
    assert B.KALSHI_UNTIL is None                       # merged switched off: only Ryan's dated decision sets it
    assert B.my_books() == OP.MY_BOOKS == ("draftkings", "fanduel", "kalshi")
    assert B.my_names() == P.MY_BOOKS == S.MY_BOOKS == ("DraftKings", "FanDuel", "Kalshi")
    assert "DraftKings, FanDuel or Kalshi's price" in P.RELEASE_RULE and "DraftKings, FanDuel or Kalshi's price" in P.STOP_RULE
    e = OP.with_kalshi({"line": 24.5, **OP._best(AT)}, RUNGS)
    assert (e["best_over_book"], e["mine_over_book"], e["mine_under_book"]) == ("kalshi", "kalshi", "kalshi")
    book = pd.Series(["Kalshi", "DraftKings", "BetMGM", "FanDuel"])
    assert list(B.mine_mask(book, pd.Series(["2031-01-01"] * 4))) == list(book.isin(("DraftKings", "FanDuel", "Kalshi")))


def test_from_the_end_date_kalshi_is_shown_but_never_his_price(closed):
    assert B.my_books() == ("draftkings", "fanduel") and B.my_names() == ("DraftKings", "FanDuel")
    assert B.books_text() == "DraftKings or FanDuel"
    e = OP.with_kalshi({"line": 24.5, **OP._best(AT)}, RUNGS)
    assert (e["kalshi_over"], e["best_over"], e["best_over_book"]) == (130, 130, "kalshi")     # still the best price shown
    assert (e["mine_over"], e["mine_over_book"], e["mine_under"], e["mine_under_book"]) == (-110, "draftkings", -108, "fanduel")
    only_kalshi = OP.with_kalshi({"line": 24.5, **OP._best([(24.5, 100, -125, "betmgm")])}, RUNGS)
    assert "mine_over" not in only_kalshi and only_kalshi["best_over_book"] == "kalshi"     # no price at his books


def test_sharp_flags_at_kalshi_are_not_his_from_the_end_date(closed):
    q = lambda book, ev: {"game_id": "g", "side": "home", "book": book, "ev": ev, "spread": 4.0, "price": -105}
    out = S.best([q("Kalshi", 0.05), q("FanDuel", 0.03)])
    assert out[0]["book"] == "Kalshi" and out[0]["mine"] is False and out[0]["my_book"] == "FanDuel"


def test_logs_keep_the_books_of_each_rows_own_day(closed):
    book = pd.Series(["Kalshi", "Kalshi", "DraftKings", "BetMGM"])
    assert list(B.mine_mask(book, pd.Series(["2026-12-19", "2026-12-20", "2026-12-27", "2026-12-01"]))) == [True, False, True, False]
    # the sharp log's time is UTC: 03:30 UTC on Dec 20 is still Dec 19 in the East
    when = pd.Series(["2026-12-20T03:30:00+00:00", "2026-12-20T15:00:00+00:00", "2026-12-27T15:00:00+00:00", "bad"])
    assert list(B.mine_mask(book, when)) == [True, False, True, False]
    assert B.kalshi_mine("2026-12-19") and not B.kalshi_mine("2026-12-20")
