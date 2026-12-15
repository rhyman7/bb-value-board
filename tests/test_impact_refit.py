"""Fix T5 (Dec 14, 2026): impact ratings are refitted before every game day, so the live board's
latest fit holds every game played so far (it used to stop at the last 14-day cut)."""
import numpy as np
import pandas as pd

from nbamodel import impact


def _row(gid, season, day, a, b, y):
    # one player-game row in season_rows' format: (game_id, season, date, ids, coef, home, y, minutes)
    return (gid, season, pd.Timestamp(day), [a, b], np.array([1.0, -1.0]), 0.5, y, 48.0)


def _walk(monkeypatch, rows):
    monkeypatch.setattr(impact, "season_rows", lambda s, refresh=False: rows.get(s, []))
    return impact.walk([2027], current=2027)


ROWS = {2027: [_row("g1", 2027, "2026-10-20", 1, 2, 10.0),
               _row("g2", 2027, "2026-10-25", 1, 2, 10.0),
               _row("g3", 2027, "2026-11-10", 1, 2, 10.0)]}


def test_last_fit_holds_every_game(monkeypatch):
    monkeypatch.setattr(impact, "REFIT_EVERY_DAY", True)
    fits, _ = _walk(monkeypatch, ROWS)
    assert fits[-1][0] == pd.Timestamp("2026-11-11")          # the day after the last game
    assert [f[0] for f in fits] == [pd.Timestamp(d) for d in ("2026-10-20", "2026-10-25", "2026-11-10", "2026-11-11")]


def test_game_day_fit_uses_games_before_it(monkeypatch):
    monkeypatch.setattr(impact, "REFIT_EVERY_DAY", True)
    fits, ix = _walk(monkeypatch, ROWS)
    on = {f[0]: f[1][ix[1]] for f in fits}
    assert on[pd.Timestamp("2026-10-20")] == 0.0                # nothing played yet
    assert 0 < on[pd.Timestamp("2026-10-25")] < on[pd.Timestamp("2026-11-10")]   # each day adds the games before it


def test_old_schedule_still_available(monkeypatch):
    monkeypatch.setattr(impact, "REFIT_EVERY_DAY", False)
    fits, _ = _walk(monkeypatch, ROWS)
    # 14-day cuts: Oct 20, Nov 3 (Nov 17 is past the last game + 1), so Nov 10's game is left out
    assert [f[0] for f in fits] == [pd.Timestamp("2026-10-20"), pd.Timestamp("2026-11-03")]
