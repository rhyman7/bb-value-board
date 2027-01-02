"""L23 (review finding BB-02): a later day's card counts the games still to be played before it."""
from datetime import date

import pandas as pd

from nbamodel.pipeline import games_last_7


def _played(*days):
    return pd.DataFrame({"home_id": [1] * len(days), "away_id": [9] * len(days), "date": pd.to_datetime(list(days))})


def _sched(*rows):
    return pd.DataFrame([{"home_id": h, "away_id": a, "day": d} for h, a, d in rows], columns=["home_id", "away_id", "day"])


def test_scheduled_games_in_between_count():
    played = _played("2026-12-28", "2026-12-30")
    sched = _sched((1, 2, date(2027, 1, 1)), (3, 1, date(2027, 1, 2)), (1, 4, date(2027, 1, 3)))
    assert games_last_7(played, sched, 1, date(2027, 1, 1)) == 2      # tonight: the games played, not itself
    assert games_last_7(played, sched, 1, date(2027, 1, 2)) == 3      # tomorrow: plus tonight's
    assert games_last_7(played, sched, 1, date(2027, 1, 3)) == 4
    assert games_last_7(played, sched, 2, date(2027, 1, 3)) == 1


def test_window_is_six_days_back_and_a_day_counts_once():
    played = _played("2026-12-26", "2026-12-27", "2027-01-01")
    sched = _sched((1, 2, date(2027, 1, 1)), (1, 4, date(2027, 1, 2)))  # a game in both lists
    assert games_last_7(played, sched, 1, date(2027, 1, 2)) == 2


def test_matches_the_count_the_model_is_trained_on():
    from nbamodel.data import add_rest
    g = pd.DataFrame({"game_id": list("abcde"), "season": 2027, "home_id": [1, 1, 2, 1, 3], "away_id": [2, 3, 1, 4, 1],
                      "date": pd.to_datetime(["2026-12-26", "2026-12-28", "2026-12-30", "2027-01-01", "2027-01-03"])})
    last = add_rest(g).set_index("game_id").loc["e"]
    sched = _sched((1, 4, date(2027, 1, 1)), (3, 1, date(2027, 1, 3)))
    assert games_last_7(g.iloc[:3], sched, 1, date(2027, 1, 3)) == last.g7_a
