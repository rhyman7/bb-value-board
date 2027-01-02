"""Stored NBA grades (nbamodel/gradelog.py) and the rules that hold them (scripts/records_rules.py), F34."""
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import records_check as K  # noqa: E402
import records_rules as R  # noqa: E402
from nbamodel import gradelog as G  # noqa: E402

NOW = datetime(2027, 1, 3, 11, tzinfo=timezone.utc)
PICK = {"date": "2027-01-02", "game_id": "1", "athlete_id": 7, "stat": "points", "side": "over", "line": 20.5, "price": 120, "book": "FanDuel"}


def graded(actual):
    won = actual > 20.5
    return pd.DataFrame([dict(PICK, actual=float(actual), res=1.0 if won else -1.0, profit=1.2 if won else -1.0)])


def test_a_grade_is_stored_once_and_a_changed_one_is_added(tmp_path):
    assert [G.props(graded(y), tmp_path) for y in (25, 25, 20, 20)] == [1, 0, 1, 0]
    d = pd.read_csv(tmp_path / G.PROPS)
    assert list(d.columns) == G.PROP_COLS and list(d.result) == ["W", "L"] and list(d.units) == [1.2, -1.0]
    assert G.props(graded(25), tmp_path) == 1                 # corrected back: the newest row is the grade again


def test_sharp_flags_are_kept_for_both_records(tmp_path):
    x = pd.DataFrame([{"game_id": "1", "fetched_at": "t", "side": "home", "team": "H", "spread": 3.0, "price": 100, "book": "Caesars",
                       "margin": -2, "res": 1.0, "profit": 1.0, "clv_pin": float("nan")}])
    assert G.sharp({"first": x, "mine": x.iloc[0:0]}, tmp_path) == 1 and G.sharp({"first": x}, tmp_path) == 0
    assert pd.read_csv(tmp_path / G.SHARP).clv_pin.isna().all()


def repo(tmp_path, results, closes="", picks=None):
    d = tmp_path / "docs" / "lines"
    d.mkdir(parents=True)
    (d / "nba_prop_picks.csv").write_text(picks or "date,game_id,athlete_id,stat,side,line,price\n2027-01-02,1,7,points,over,20.5,120\n")
    (d / "nba_prop_closes.csv").write_text("date,game_id,athlete_id,stat,side,line\n" + closes)
    (d / "nba_prop_results.csv").write_text(",".join(G.PROP_COLS) + "\n" + results)
    git = lambda *a: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=tmp_path, check=True, capture_output=True)
    git("init", "-q"), git("add", "-A"), git("commit", "-qm", "x")
    return K.Tree("HEAD", tmp_path)


ROW = "2027-01-03T10:00:00+00:00,2027-01-02,1,7,points,over,20.5,120,FanDuel,{},{},{}\n"


def test_a_good_grade_passes_and_wrong_ones_are_caught(tmp_path):
    assert R.prop_results(repo(tmp_path / "a", ROW.format(25, "W", 1.2))) == []
    assert "doesn't fit" in R.prop_results(repo(tmp_path / "b", ROW.format(20, "W", 1.2)))[0]
    assert "doesn't fit" in R.prop_results(repo(tmp_path / "c", ROW.format(25, "W", 1.0)))[0]
    assert "no such pick" in R.prop_results(repo(tmp_path / "d", ROW.format(25, "W", 1.2).replace(",7,", ",8,")))[0]
    assert "stored twice" in R.prop_results(repo(tmp_path / "e", ROW.format(25, "W", 1.2) * 2))[0]


def test_a_missing_close_is_flagged_once_and_never_stops_a_push(tmp_path):
    from types import SimpleNamespace
    t = repo(tmp_path / "a", ROW.format(25, "W", 1.2))
    rules = SimpleNamespace(RECORDS=[], CHECKS=[], FLAGS=[("NBA prop picks", R.props_no_close)])
    at = datetime(2027, 1, 3, 10, tzinfo=timezone.utc)
    hour = timedelta(hours=1)
    assert len(K.flags_between(rules, at - hour, at, t)) == 1
    assert K.flags_between(rules, at, at + hour, t) == []
    assert K.run("HEAD", "HEAD", rules, t.root) == ([], [])          # already on main: nothing new to say
    assert R.props_no_close(repo(tmp_path / "b", ROW.format(25, "W", 1.2), "2027-01-02,1,7,points,over,20.5\n")) == []
