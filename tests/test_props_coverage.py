"""NBA prop coverage rules (scripts/props_coverage.py, fix C3)."""
import importlib.util
from datetime import datetime, timedelta, timezone
from pathlib import Path

spec = importlib.util.spec_from_file_location("props_coverage", Path(__file__).resolve().parent.parent / "scripts" / "props_coverage.py")
P = importlib.util.module_from_spec(spec)
spec.loader.exec_module(P)


def test_lines_ok_pending_missing():
    tip = datetime(2026, 12, 5, 0, 0, tzinfo=timezone.utc)
    g = {"tip": "2026-12-05T00:00:00Z", "players_with_lines": 0}
    assert P.judge(g, tip - timedelta(hours=3))["lines"] == "pending"
    assert P.judge(g, tip - timedelta(minutes=80))["lines"] == "missing"
    assert P.judge({**g, "players_with_lines": 12}, tip)["lines"] == "ok"
    assert P.judge(g, tip)["close"] == "no_picks"


def test_close_states():
    """Fix B6: a game's prop picks with a closing price."""
    tip = datetime(2026, 12, 5, 0, 0, tzinfo=timezone.utc)
    g = {"tip": "2026-12-05T00:00:00Z", "players_with_lines": 9, "picks": 4}
    assert P.judge({**g, "picks_closed": 0}, tip - timedelta(minutes=40))["close"] == "pending"
    assert P.judge({**g, "picks_closed": 0}, tip + timedelta(minutes=5))["close"] == "missed"
    assert P.judge({**g, "picks_closed": 2}, tip)["close"] == "partial"
    assert P.judge({**g, "picks_closed": 4}, tip)["close"] == "ok"


def test_build_reads_the_repo_files():
    d = P.build()
    assert "games" in d and d["close"] == "kept"
    assert all("picks" in g and "picks_closed" in g for g in d["games"])
