"""experiments/nba_assists_unders_test.py (open item A14): the pre-set rule, on made-up data only.
The script is not run on the judging window (Nov 30, 2026 to the end of the 2026-27 season)."""
from datetime import date

import numpy as np
import pandas as pd
import pytest

from experiments import nba_assists_unders_test as T


def test_version_is_last_before_6pm_et():
    rows = [("a", "2026-12-10T15:00:00Z"),      # 10 AM ET
            ("b", "2026-12-10T22:59:00Z"),      # 5:59 PM ET: the one used
            ("c", "2026-12-10T23:30:00Z"),      # 6:30 PM ET: after the cut
            ("d", "2026-12-11T01:00:00Z"),      # 8 PM ET Dec 10: after the cut
            ("e", "2026-11-29T15:00:00Z")]      # before the window
    assert T.pick_versions(rows, date(2026, 11, 30), date(2026, 12, 31)) == {date(2026, 12, 10): "b"}


def test_window_end_is_respected():
    rows = [("a", "2027-04-13T15:00:00Z")]
    assert T.pick_versions(rows, date(2026, 11, 30), date(2027, 4, 12)) == {}


def test_grades_only_from_that_days_page():
    d = {"date": "2026-12-10", "players": [{"id": "7", "name": "X", "stats": {"assists": {"sd": -1.2, "evidence": "Good"}}}]}
    assert T.grades_from(d, date(2026, 12, 10)) == [dict(date="2026-12-10", athlete_id=7, name="X", sd=-1.2, ev="Good")]
    assert T.grades_from(d, date(2026, 12, 11)) == []


def _m():
    # four bets in two games, plus rows the rule leaves out
    return pd.DataFrame([
        # date, game, player, sd, evidence, line, over, under, assists
        ("2026-12-05", "g1", 1, -1.0, "Good", 5.5, -110, -110, 4),   # bet, wins at -110
        ("2026-12-05", "g1", 2, -1.5, "Fair", 6.5, -110, +120, 8),   # bet, loses
        ("2026-12-10", "g2", 3, -2.0, "Good", 4.5, -110, -120, 3),   # bet, wins at -120
        ("2026-12-10", "g2", 4, -1.1, "Good", 3.5, -110, -110, 5),   # bet, loses
        ("2026-12-10", "g2", 5, -1.3, "Thin", 3.5, -110, -110, 1),   # Thin: out of the bet
        ("2026-12-10", "g2", 6, -0.99, "Good", 3.5, -110, -110, 1),  # above -1.0: out of the bet
        ("2026-12-10", "g2", 7, 1.2, "Good", 2.5, +100, -130, 4),    # an over row (reported)
    ], columns=["date", "game_id", "athlete_id", "sd", "ev", "line_assists", "over_assists", "under_assists", "ast"])


def test_the_bet_selects_and_grades_as_the_rule_says():
    r = T.report(_m())["THE BET (under, sd <= -1, not Thin)"]
    rets = np.array([100 / 110, -1, 100 / 120, -1])
    assert r["n"] == 4 and r["won"] == 2
    assert r["return"] == round(rets.mean(), 3)
    assert r["profit_10"] == round(rets.sum() * 10, 2)


def test_se_is_clustered_by_game():
    rets = np.array([100 / 110, -1, 100 / 120, -1])
    mu = rets.mean()
    g1, g2 = rets[:2].sum() - 2 * mu, rets[2:].sum() - 2 * mu
    assert T.report(_m())["THE BET (under, sd <= -1, not Thin)"]["se"] == round(np.sqrt(g1 ** 2 + g2 ** 2) / 4, 3)


def test_reported_cells_and_interim_split():
    rep = T.report(_m())["reported, not judged"]
    assert rep["every assists under"]["n"] == 7
    assert rep["under, sd <= -0.4 (Tough), not Thin"]["n"] == 5
    assert rep["over, sd >= +1, not Thin"] == {"n": 1, "won": 1, "return": 1.0, "se": 0.0, "profit_10": 10.0}
    assert rep["the bet, interim stretch (Nov 30 - Dec 8)"]["n"] == 2
    assert rep["the bet, after the interim (Dec 9 on)"]["n"] == 2
    assert "the bet at Ryan's books' price" not in rep


def test_pushes_and_did_not_play_are_out():
    g = pd.DataFrame([dict(date="2026-12-10", athlete_id=1, name="A", sd=-1.5, ev="Good"),
                      dict(date="2026-12-10", athlete_id=2, name="B", sd=-1.5, ev="Good")])
    log = pd.DataFrame([dict(date="2026-12-10", game_id=9, athlete_id=1, line_assists=5.0, over_assists=-110, under_assists=-110),
                        dict(date="2026-12-10", game_id=9, athlete_id=2, line_assists=4.5, over_assists=-110, under_assists=-110)])
    box = pd.DataFrame([dict(game_id="9", athlete_id=1, ast=5.0)])     # player 2 didn't play; player 1 pushes
    assert len(T.join(g, log, box)) == 0


@pytest.mark.parametrize("ret,se,want", [(0.05, 0.02, "PROVEN"), (0.03, 0.02, "PROVISIONAL"),
                                         (0.01, 0.02, "CLOSED"), (-0.1, 0.05, "CLOSED")])
def test_bar(ret, se, want):
    assert T.verdict({"n": 100, "return": ret, "se": se}).startswith(want)
