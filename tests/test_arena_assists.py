"""The arena assists number is waiting (What's live row nba-arena-assists): off, it adds nothing."""
import json

from nbamodel import arena


def test_off_by_default_returns_nothing():
    assert arena.ARENA_ASSISTS is False
    assert arena.number("DEN") is None


def test_on_reads_the_fixed_file(monkeypatch):
    monkeypatch.setattr(arena, "ARENA_ASSISTS", True)
    d = json.loads(arena.FILE.read_text())
    assert len(d["arenas"]) == 30 and d["season"] == arena.SEASON
    assert arena.number("DEN") == d["arenas"]["DEN"]
    assert arena.number("TBD") is None
