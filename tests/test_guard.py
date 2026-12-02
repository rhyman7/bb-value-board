"""A game-model input that can't be loaded stops the build once the season is under way (nbamodel/guard.py)."""
import pytest

from nbamodel import guard as G


def boom():
    raise OSError("HTTP Error 500: Internal Server Error")


def test_a_working_step_is_returned_as_is():
    assert G.required(lambda: {"a": 1}, "impact ratings", True, {}) == {"a": 1}


def test_a_failure_stops_the_build_once_games_have_been_played():
    with pytest.raises(G.BuildStop) as err:
        G.required(boom, "lineup strength", True, {})
    assert "lineup strength failed" in str(err.value) and "HTTP Error 500" in str(err.value)
    assert "college basketball board was not rebuilt" in G.stop_message(err.value, "college basketball")


def test_before_the_first_games_the_step_falls_back_as_before(capsys):
    assert G.required(boom, "missing players", False, ({}, {}, set())) == ({}, {}, set())
    assert "missing players failed" in capsys.readouterr().out
