"""Second review F11 (Dec 29, 2026): the All-Star weekend games are dropped in one shared place.

hoopR marks them season_type 2 ("regular season"), played by teams that exist for that weekend only.
Until F11 only data.games dropped them, so an All-Star's last team in the player numbers became his
All-Star team: no projection, and his injury not counted, in his club's first game after the break."""
import pandas as pd
import pytest

from nbamodel import availability, data, impact, pipeline, players, playtypes  # noqa: F401  (imported: they must load)

STARS, WORLD = 132374, 111386


def _schedule():
    """Four clubs playing 12 games each, and one All-Star game between two weekend teams."""
    rows, gid = [], 100
    clubs = [1, 2, 3, 4]
    for rnd in range(4):
        for h, a in ((1, 2), (3, 4), (1, 3), (2, 4), (1, 4), (2, 3)):
            gid += 1
            rows.append({"game_id": gid, "season_type": 2, "home_id": h, "away_id": a})
    rows.append({"game_id": 999, "season_type": 2, "home_id": STARS, "away_id": WORLD})
    rows.append({"game_id": 2001, "season_type": 3, "home_id": 1, "away_id": 2})       # a playoff game: not this rule's business
    return pd.DataFrame(rows)


@pytest.fixture
def sched(monkeypatch):
    monkeypatch.setattr(data, "schedule", lambda season, refresh=False: _schedule())


def test_the_all_star_game_is_found_from_the_schedule(sched):
    assert data.exhibition_games(2026) == {"999"}


def test_rows_of_that_game_are_dropped_and_nothing_else(sched):
    box = pd.DataFrame({"game_id": ["101", "999", "999", "102"], "team_id": [1, STARS, WORLD, 3], "athlete_id": [7, 7, 8, 9]})
    out = data.drop_exhibition(box, 2026)
    assert list(out.game_id) == ["101", "102"]
    # the player who was in the All-Star game keeps his club as his last team
    assert dict(zip(out.athlete_id, out.team_id))[7] == 1
    assert data.drop_exhibition(pd.DataFrame({"game_id": [101, 999]}), 2026).game_id.tolist() == [101]    # ids as numbers too


def test_a_season_with_no_all_star_game_yet_is_unchanged(monkeypatch):
    s = _schedule()
    monkeypatch.setattr(data, "schedule", lambda season, refresh=False: s[s.game_id != 999])
    box = pd.DataFrame({"game_id": ["101", "102"], "team_id": [1, 3]})
    assert data.exhibition_games(2027) == set() and data.drop_exhibition(box, 2027) is box


def test_no_schedule_falls_back_to_the_tables_own_teams(monkeypatch, capsys):
    def boom(season, refresh=False):
        raise OSError("no file")
    monkeypatch.setattr(data, "schedule", boom)
    box = pd.DataFrame({"game_id": [str(100 + i) for i in range(1, 13)] * 2 + ["999", "999"],
                        "team_id": [1] * 12 + [2] * 12 + [STARS, WORLD]})
    out = data.drop_exhibition(box, 2026)
    assert "999" not in set(out.game_id) and len(out) == 24
    assert "schedule not read" in capsys.readouterr().out


def test_the_slate_never_lists_an_all_star_game(sched, monkeypatch):
    from datetime import date
    up = pd.DataFrame({"game_id": [101, 999], "season_type": [2, 2], "status_type_completed": [False, False],
                       "date": ["2027-02-14T23:00Z", "2027-02-15T01:00Z"], "home_abbreviation": ["BOS", "STARS"],
                       "home_id": [1, STARS], "away_id": [2, WORLD]})
    full = _schedule()
    monkeypatch.setattr(data, "schedule", lambda season, refresh=False: up if refresh else full)
    s = pipeline.upcoming(2027, date(2027, 2, 14))
    assert s.game_id.tolist() == [101]
