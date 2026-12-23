"""The records check (scripts/records_check.py, review item N9), on throwaway git repos: nothing here
reads the live records, so a bad row can never stop a board through pytest."""
import datetime as dt
import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import records_check as K  # noqa: E402
import records_rules as R  # noqa: E402

NOW = dt.datetime(2026, 12, 23, 18, tzinfo=dt.timezone.utc)

@pytest.fixture
def repo(tmp_path):
    def git(*a):
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=tmp_path, check=True, capture_output=True, text=True).stdout.strip()
    git("init", "-q")

    def commit(files):
        for p, t in files.items():
            f = tmp_path / p
            if t is None:
                f.unlink()
            else:
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_text(t)
        git("add", "-A")
        git("commit", "-q", "--allow-empty", "-m", "x")
        return git("rev-parse", "HEAD")
    return SimpleNamespace(root=tmp_path, commit=commit)


def _rules(checks=()):
    return SimpleNamespace(RECORDS=[("data/night.csv", "csv", R._night_over), ("data/*.csv", "csv", None),
                                    ("docs/archive/*/2*.json", "json", R._nights)], CHECKS=list(checks))


def _run(repo, a, b, checks=()):
    return K.run(a, b, _rules(checks), repo.root, NOW)


def test_adding_rows_or_a_column_is_fine(repo):
    a = repo.commit({"data/x.csv": "id,v\n1,99\n2,5\n"})
    b = repo.commit({"data/x.csv": "id,v,w\n1,99.0,\n2,5,\n3,7,1\n"})
    assert _run(repo, a, b) == ([], [])


@pytest.mark.parametrize("new", ["id,v\n1,98\n2,5\n3,1\n", "id,v\n2,5\n3,1\n", "id\n1\n2\n", None])
def test_a_changed_or_lost_row_fails(repo, new):
    a = repo.commit({"data/x.csv": "id,v\n1,99\n2,5\n"})
    b = repo.commit({"data/x.csv": new})
    bad, _ = _run(repo, a, b)
    assert len(bad) == 1 and "data/x.csv" in bad[0]


def test_one_of_two_identical_rows_lost_fails(repo):
    a = repo.commit({"data/x.csv": "id,v\n1,9\n1,9\n"})
    b = repo.commit({"data/x.csv": "id,v\n1,9\n2,9\n"})
    assert _run(repo, a, b)[0]


def test_a_correction_needs_its_own_new_marker(repo):
    a = repo.commit({"data/x.csv": "id,v\n1,9\n", "data/y.csv": "id,v\n1,9\n"})
    m = json.dumps({"files": ["data/x.csv"], "decision": "test"})
    b = repo.commit({"data/x.csv": "id,v\n1,8\n", "data/corrections/fix.json": m})
    bad, notes = _run(repo, a, b)
    assert not bad and "approved" in notes[0]
    c = repo.commit({"data/x.csv": "id,v\n1,7\n"})                          # the old marker covers nothing new
    assert _run(repo, b, c)[0]
    d = repo.commit({"data/y.csv": "id,v\n1,7\n", "data/corrections/fix2.json": m})   # names another file
    assert "data/y.csv" in _run(repo, c, d)[0][0]


def test_tonights_rows_may_be_replaced_until_the_day_is_over(repo):
    rows = "date,game_id,v\n2026-12-22,g1,{}\n2026-12-23,g2,{}\n"
    a = repo.commit({"data/night.csv": rows.format(1, 1)})
    b = repo.commit({"data/night.csv": rows.format(1, 2)})
    assert _run(repo, a, b) == ([], [])
    c = repo.commit({"data/night.csv": rows.format(2, 2)})
    assert _run(repo, b, c)[0]
    # a run that started before midnight New York time may push just after it
    late = dt.datetime(2026, 12, 23, 7, tzinfo=dt.timezone.utc)                   # 2 AM ET on the 23rd
    assert K.run(b, c, _rules(), repo.root, late) == ([], [])


GAME = {"tip": "2026-12-22T19:00:00-05:00", "margin": 4.0, "mkt_spread": 6.5}
GRADE = {"final": {"home": 110, "away": 100}, "su": "W", "ats": "L", "ou": None, "err": {}}
NIGHT = "docs/archive/nba/2026-12-22.json"


def _night(**g):
    return json.dumps({"date": "2026-12-22", "games": {"g1": {**GAME, **g}}})


def test_a_tipped_game_is_frozen_and_its_grade_is_final(repo):
    a = repo.commit({NIGHT: _night()})
    b = repo.commit({NIGHT: _night(**GRADE)})
    assert _run(repo, a, b, [("nights", R.nights)]) == ([], [])
    c = repo.commit({NIGHT: _night(**{**GRADE, "margin": 9.0, "ats": "W"})})
    bad, _ = _run(repo, b, c)
    assert "2 problem(s)" in bad[0]


def test_a_grade_that_does_not_fit_the_score_fails(repo):
    a = repo.commit({NIGHT: _night()})
    b = repo.commit({NIGHT: _night(**{**GRADE, "ats": "W"})})
    assert "doesn't fit" in _run(repo, a, b, [("nights", R.nights)])[0][0]


def test_a_close_needs_its_pick_and_old_problems_only_warn(repo):
    p = "date,game_id,athlete_id,stat,side\n2026-12-22,g1,7,points,over\n"
    chk = [("picks", R.prop_picks)]
    a = repo.commit({"docs/lines/nba_prop_picks.csv": p, "docs/lines/nba_prop_closes.csv": p})
    b = repo.commit({"docs/lines/nba_prop_closes.csv": p + "2026-12-22,g1,8,points,over\n"})
    assert "close with no pick" in _run(repo, a, b, chk)[0][0]
    c = repo.commit({"other.txt": "x"})
    bad, notes = _run(repo, b, c, chk)
    assert not bad and "already on main" in notes[0]


def test_both_actions_that_push_records_run_it():
    wf = ROOT / ".github" / "workflows"
    assert "python scripts/records_check.py || exit 1\n            git push && exit 0" in (wf / "update-nba.yml").read_text()
    t = (wf / "pretip.yml").read_text()
    assert t.count("git push -q && break") == t.count("safe || break; git push -q && break") == 2
