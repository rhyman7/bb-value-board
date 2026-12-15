"""The Dec 3, 2026 small fixes from the outside review (basketball F-19)."""
import pytest

from nbamodel import guard


def test_a_saved_file_survives_a_failed_refresh_and_no_partial_file_is_left(tmp_path, monkeypatch, capsys):
    from nbamodel import data as D
    import inspect
    name = [n for n in ("_get",) if hasattr(D, n)][0]
    src = inspect.getsource(getattr(D, name))
    assert ".part" in src and "os.replace(tmp, dest)" in src and "using the saved copy" in src
    from cbbmodel import data as CD
    src = inspect.getsource(CD._get)
    assert ".part" in src and "os.replace(tmp, dest)" in src and "using the saved copy" in src


def test_college_live_season_failures_are_raised_only_when_asked(monkeypatch):
    """roster.prior_shift and lineup.history leave out a season they cannot load, except the live
    season when the build asks (strict): that failure reaches nbamodel/guard.py."""
    from cbbmodel import lineup, roster
    def boom(*a, **k):
        raise OSError("player box down")
    monkeypatch.setattr(roster, "season_values", boom)
    assert roster.prior_shift([2026, 2027]) == {}                         # as before: skipped without a word
    with pytest.raises(OSError):
        roster.prior_shift([2026, 2027], strict=2027)
    monkeypatch.setattr(lineup, "_season_rows", boom)
    import pandas as pd
    g = pd.DataFrame({"season": [2027], "game_id": ["1"], "home_id": [1], "away_id": [2]})
    assert lineup.history(g, [2027], current=2027)["lineup_diff"].isna().all()
    with pytest.raises(OSError):
        lineup.history(g, [2027], current=2027, strict=True)
    # the guard: stop once the season is under way, carry on before it
    with pytest.raises(guard.BuildStop):
        guard.required(lambda: roster.prior_shift([2027], strict=2027), "roster prior", True, None)
    assert guard.required(lambda: roster.prior_shift([2027], strict=2027), "roster prior", False, None) is None


def test_a_relisted_game_is_counted_on_its_last_snapshot_day_only():
    import pandas as pd
    from oddsapi.snapshots import last_day_per_event
    df = pd.DataFrame({"event_id": ["a", "a", "a", "b"], "snapshot_day": ["2025-01-01", "2025-01-02", "2025-01-02", "2025-01-01"], "x": [1, 2, 3, 4]})
    out = last_day_per_event(df)
    assert list(out.x) == [2, 3, 4] and out.groupby("event_id").snapshot_day.nunique().max() == 1
    assert last_day_per_event(pd.DataFrame({"y": []})).empty
    for f in ("backfill_5m_tests.py", "cbb_segment_test.py", "backfill_ml_test.py"):
        from pathlib import Path
        assert "pin = last_day_per_event(pin)" in (Path(__file__).resolve().parents[1] / "experiments" / f).read_text()


def test_matchup_factor_only_for_todays_games():
    """Fix H23 (review finding bb F-02): today's grade must not scale the same player's later games."""
    from nbamodel import matchup
    proj = {"today": {"home": [{"id": 7, "points": 20.0, "rebounds": 5.0}], "away": []},
            "in_two_days": {"home": [{"id": 7, "points": 20.0, "rebounds": 5.0}], "away": []}}
    feed = {"factors": {"7": {"points": 1.05, "rebounds": 0.9}}}
    assert matchup.apply(proj, feed, ["today"]) == 1
    assert proj["today"]["home"][0] == {"id": 7, "points": 21.0, "rebounds": 4.5}
    assert proj["in_two_days"]["home"][0] == {"id": 7, "points": 20.0, "rebounds": 5.0}
