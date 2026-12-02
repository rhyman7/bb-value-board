"""Injury list: ESPN first, the NBA's official report as the fallback (nbamodel/injuryreport.py)."""
from datetime import datetime

from nbamodel import injuryreport as IR

ROWS = [
    {"Game Date": "12/02/2026", "Team": "Philadelphia 76ers", "Player Name": "James, LeBron", "Current Status": "Out", "Reason": "Injury/Illness - Low Back"},
    {"Team": "Dallas Mavericks", "Player Name": "Dončić, Luka", "Current Status": "Doubtful", "Reason": "Injury/Illness - Calf"},
    {"Team": "Utah Jazz", "Player Name": "Jackson Jr., Jaren", "Current Status": "Out", "Reason": "Injury/Illness - Knee"},
    {"Team": "Denver Nuggets", "Player Name": "Hopkins, Bryce", "Current Status": "Out", "Reason": "G League - Two-Way"},
    {"Team": "Denver Nuggets", "Player Name": "Braun, Christian", "Current Status": "Questionable", "Reason": "Injury/Illness - Illness"},
    {"Team": "Boston Celtics", "Player Name": "Nobody, Known", "Current Status": "Out", "Reason": "Injury/Illness - Ankle"},
    {"Team": "Chicago Bulls", "Player Name": None, "Current Status": None, "Reason": "NOT YET SUBMITTED"},
]
NAMES = {"lebron james": 1966, "luka doncic": 3945274, "jaren jackson": 4277961, "bryce hopkins": 5, "christian braun": 6}


def test_names_are_matched_whatever_the_order_accents_or_suffix():
    assert IR.norm("Dončić, Luka") == IR.norm("Luka Doncic") == "luka doncic"
    assert IR.norm("Jackson Jr., Jaren") == IR.norm("Jaren Jackson Jr.") == "jaren jackson"
    assert IR.norm("Gilgeous-Alexander, Shai") == "shai gilgeous alexander"


def test_official_rows_give_out_and_doubtful_injuries_only():
    out, n = IR.from_official(ROWS, NAMES)
    assert out == {1966: "out", 3945274: "doubtful", 4277961: "out"}            # no G League row, no Questionable
    assert n["listed"] == 4 and n["matched"] == 3 and n["g_league"] == 1 and n["unmatched"] == ["Nobody, Known"]


def test_espn_is_tried_three_times_then_gives_up(capsys):
    calls, waits = [], []

    def fetch(url):
        calls.append(url)
        raise OSError("HTTP Error 503")
    assert IR.espn(fetch=fetch, sleep=waits.append) is None
    assert len(calls) == 3 and waits == [IR.ESPN_WAIT, IR.ESPN_WAIT]
    assert "try 3 of 3" in capsys.readouterr().out


def test_read_falls_back_only_when_espn_fails_or_is_empty(monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(IR, "LAST", tmp_path / "none.json")                    # no saved list in this test
    monkeypatch.setattr(IR, "save", lambda *a, **k: None)
    monkeypatch.setattr(IR, "official", lambda season: {7: "out"})
    monkeypatch.setattr(IR, "espn", lambda: {1: "out"})
    assert IR.read(2027) == ({1: "out"}, "espn")
    monkeypatch.setattr(IR, "espn", lambda: None)
    assert IR.read(2027) == ({7: "out"}, "nba official report")
    assert IR.read() == (None, None)                                           # no season given: no official report
    monkeypatch.setattr(IR, "espn", lambda: {})
    assert IR.read(2027) == ({7: "out"}, "nba official report")               # an empty ESPN list in season is a failed read
    monkeypatch.setattr(IR, "official", lambda season: None)
    assert IR.read(2027) == ({}, "espn")                                       # nothing better: ESPN's empty list stands
    monkeypatch.setattr(IR, "espn", lambda: None)
    assert IR.read(2027) == (None, None) and "full rosters assumed" in capsys.readouterr().out and IR.AS_OF is None


def test_last_good_list_is_used_when_neither_source_can_be_read(monkeypatch, capsys, tmp_path):
    from datetime import timedelta, timezone
    monkeypatch.setattr(IR, "LAST", tmp_path / "nba" / "injuries_last.json")
    monkeypatch.setattr(IR, "official", lambda season: None)
    monkeypatch.setattr(IR, "espn", lambda: {9: "out"})
    IR.read(2027, keep=False)
    assert not IR.LAST.exists()                                                # the pre-tip loop does not save
    monkeypatch.setattr(IR, "espn", lambda: {1: "out", 2: "doubtful"})
    assert IR.read(2027) == ({1: "out", 2: "doubtful"}, "espn")                # a board build's good read is saved
    first = IR.LAST.read_text()
    for failed in (None, {}):                                                  # not read, or read empty
        monkeypatch.setattr(IR, "espn", lambda failed=failed: failed)
        assert IR.read(2027) == ({1: "out", 2: "doubtful"}, IR.SAVED)
        assert "using the last list read" in capsys.readouterr().out and IR.AS_OF in first
    assert IR.LAST.read_text() == first                                        # a reused list is not saved again as new
    now = datetime.now(timezone.utc)
    assert IR.saved(now + timedelta(hours=23)) is not None
    assert IR.saved(now + timedelta(hours=25)) is None                         # over a day old: not used
    monkeypatch.setattr(IR, "espn", lambda: {3: "out"})
    IR.read(2027)
    assert '"3": "out"' in IR.LAST.read_text()                                 # the next good read replaces it


def test_report_times_start_at_the_latest_quarter_hour():
    ts = IR.report_times(datetime(2026, 12, 2, 13, 52, tzinfo=IR.ET))
    assert ts[0] == datetime(2026, 12, 2, 13, 45) and ts[1] == datetime(2026, 12, 2, 13, 30) and len(ts) == len(set(ts))


def test_real_report_from_the_probe_matches_by_name():
    import csv
    import json
    from pathlib import Path
    d = Path(__file__).resolve().parents[1] / "experiments" / "out" / "nba_injury_source_probe"
    rows = list(csv.DictReader(open(d / "official_report.csv")))
    names = {IR.norm(p["name"]): i for i, p in enumerate(json.loads((d / "espn_players.json").read_text()))}    # the probe kept names, not ids
    out, n = IR.from_official(rows, names)
    assert n["listed"] == 58 and n["matched"] == 58 and n["g_league"] == 21 and not n["unmatched"]
