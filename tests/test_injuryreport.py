"""Injury list: ESPN first, the NBA's official report as the fallback (nbamodel/injuryreport.py)."""
from datetime import date, datetime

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
    monkeypatch.setattr(IR, "official", lambda season: {7: "out"})
    monkeypatch.setattr(IR, "espn", lambda: {1: "out"})
    assert IR.read(2027) == ({1: "out"}, "espn")
    monkeypatch.setattr(IR, "espn", lambda: None)
    assert IR.read(2027) == ({7: "out"}, "nba official report")
    assert IR.read() == (None, None)                                           # no season given: no fallback, as before
    monkeypatch.setattr(IR, "espn", lambda: {})
    assert IR.read(2027) == ({7: "out"}, "nba official report")               # an empty ESPN list in season is a failed read
    monkeypatch.setattr(IR, "official", lambda season: None)
    assert IR.read(2027) == (None, None)                                       # an empty list with no fallback is not a read (Dec 9, 2026; it stood as "espn" before)
    monkeypatch.setattr(IR, "espn", lambda: None)
    assert IR.read(2027) == (None, None)
    capsys.readouterr()
    assert IR.for_build(2027, datetime(2026, 12, 10, 17, 7, tzinfo=IR.ET), tmp_path / "last.json") == (None, None, None)
    assert "NO INJURY LIST READ" in capsys.readouterr().out                    # the build says so in capitals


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


# ---- who counts as out for each game (Dec 3, 2026): return dates for later days, starting lineups tonight

def _espn_item(aid, status, back=None):
    it = {"status": status, "athlete": {"links": [{"href": f"https://www.espn.com/nba/player/_/id/{aid}/x"}]}, "details": {}}
    if back:
        it["details"]["returnDate"] = back
    return it


def test_return_dates_are_read_for_out_and_doubtful_players_only():
    js = {"injuries": [{"injuries": [_espn_item(1, "Out", "2026-12-19"), _espn_item(2, "Day-To-Day", "2026-12-04"),
                                     _espn_item(3, "Doubtful"), _espn_item(4, "Out", "not a date")]}]}
    assert IR.parse_espn(js) == {1: "out", 3: "doubtful", 4: "out"}
    assert IR.parse_espn_returns(js) == {1: date(2026, 12, 19)}
    IR.espn(fetch=lambda url: js)
    assert IR.LAST_RETURNS == {1: date(2026, 12, 19)}


def test_later_day_games_leave_off_players_expected_back():
    inj = {1: "out", 2: "out", 3: "doubtful"}
    back = {1: date(2026, 12, 19), 2: date(2026, 12, 4)}          # 3 has no date: he stays out
    today = date(2026, 12, 3)
    assert IR.out_for_day(inj, back, today, today) == inj                          # tonight: the whole list
    assert set(IR.out_for_day(inj, back, date(2026, 12, 4), today)) == {1, 3}      # back that day: counted as playing
    assert set(IR.out_for_day(inj, back, date(2026, 12, 5), today)) == {1, 3}
    assert set(IR.out_for_day(inj, {}, date(2026, 12, 5), today)) == {1, 2, 3}     # no dates (official report): all stay out
    assert IR.out_for_day(None, back, today, today) is None


def _summary(home, away):
    team = lambda ids, n: {"statistics": [{"athletes": [{"starter": i < n, "athlete": {"id": str(a)}} for i, a in enumerate(ids)]}]}
    return {"boxscore": {"players": [team(*away), team(*home)]}}


def test_starting_lineup_counts_only_when_both_fives_are_posted():
    full = _summary((range(10, 18), 5), (range(20, 28), 5))
    assert IR.parse_starters(full) == set(range(10, 15)) | set(range(20, 25))
    assert IR.parse_starters(_summary((range(10, 18), 5), (range(20, 28), 0))) == set()      # one side not posted
    assert IR.parse_starters({}) == set() and IR.parse_starters({"boxscore": {}}) == set()
    assert IR.starters("g", fetch=lambda url: full) == IR.parse_starters(full)
    def boom(url):
        raise OSError("down")
    assert IR.starters("g", fetch=boom) == set()                                            # unreadable: the list stands


def test_out_list_is_settled_per_game():
    """pipeline.game_outs: a listed player in tonight's posted starting five is taken off for that
    game only; later-day games use return dates and are never lineup-checked."""
    import pandas as pd
    from datetime import datetime, timedelta
    from nbamodel import pipeline as P
    now = datetime(2026, 12, 3, 18, 30, tzinfo=P.ET)
    sched = pd.DataFrame({"game_id": ["soon", "late", "fri"],
                          "et": [now + timedelta(minutes=30), now + timedelta(hours=4), now + timedelta(days=1)]})
    sched["day"] = sched.et.dt.date
    inj, back = {1: "out", 2: "doubtful", 3: "out"}, {3: date(2026, 12, 4)}
    asked = []
    def starters(gid):
        asked.append(gid)
        return {2, 50, 51, 52, 53, 60, 61, 62, 63, 64}
    o = P.game_outs(sched, inj, back, now, starters=starters)
    assert asked == ["soon"]                                                    # only a game about to tip is checked
    assert set(o["soon"]["out"]) == {1, 3} and o["soon"]["started"] == [2] and not o["soon"]["later"]
    assert set(o["late"]["out"]) == {1, 2, 3} and o["late"]["started"] == []
    assert set(o["fri"]["out"]) == {1, 2} and o["fri"]["later"]
    none = P.game_outs(sched, None, {}, now, starters=starters)
    assert all(v["out"] is None for v in none.values())


# ---- no list can be read: carry the last one (Dec 9, 2026; Ryan's option C) ----
from datetime import date, datetime, timedelta


def _now():
    return datetime(2026, 12, 10, 17, 7, tzinfo=IR.ET)


def test_a_list_read_now_is_saved_and_used_as_it_is(tmp_path, monkeypatch):
    f = tmp_path / "last.json"
    monkeypatch.setattr(IR, "LAST_RETURNS", {7: date(2026, 12, 12)})
    inj, source, as_of = IR.for_build(2027, _now(), f, reader=lambda s: ({7: "out", 9: "doubtful"}, "espn"))
    assert (inj, source) == ({7: "out", 9: "doubtful"}, "espn") and as_of == _now().isoformat(timespec="seconds")
    saved = IR.last_list(_now() + timedelta(hours=1), f)
    assert saved == ({7: "out", 9: "doubtful"}, {7: date(2026, 12, 12)}, as_of)


def test_no_list_read_carries_a_saved_list_under_18_hours_old(tmp_path, monkeypatch):
    f = tmp_path / "last.json"
    monkeypatch.setattr(IR, "LAST_RETURNS", {7: date(2026, 12, 12)})
    _, _, read_at = IR.for_build(2027, _now(), f, reader=lambda s: ({7: "out"}, "espn"))
    monkeypatch.setattr(IR, "LAST_RETURNS", {})
    later = _now() + timedelta(hours=6)
    inj, source, as_of = IR.for_build(2027, later, f, reader=lambda s: (None, None))
    assert (inj, source, as_of) == ({7: "out"}, "carried", read_at)
    assert IR.LAST_RETURNS == {7: date(2026, 12, 12)}                     # his return date comes with the list
    assert IR.last_list(later, f)[2] == read_at                          # a carried list is not re-stamped
    assert [m["kind"] for m in IR._load(f)["misses"]] == ["carried"]


def test_a_saved_list_18_hours_old_or_more_is_not_carried(tmp_path):
    f = tmp_path / "last.json"
    IR.for_build(2027, _now(), f, reader=lambda s: ({7: "out"}, "espn"))
    old = _now() + timedelta(hours=IR.CARRY_HOURS)
    assert IR.for_build(2027, old, f, reader=lambda s: (None, None)) == (None, None, None)
    assert IR.for_build(2027, _now(), tmp_path / "none.json", reader=lambda s: (None, None)) == (None, None, None)   # nothing saved at all
    assert [m["kind"] for m in IR._load(f)["misses"]] == ["none"]
    IR.for_build(2027, old, f, reader=lambda s: ({8: "out"}, "espn"))    # the next good read keeps the count
    assert len(IR._load(f)["misses"]) == 1 and IR.last_list(old, f)[0] == {8: "out"}


def test_an_empty_espn_list_with_no_official_report_is_not_a_read(monkeypatch):
    monkeypatch.setattr(IR, "espn", lambda: {})
    monkeypatch.setattr(IR, "official", lambda season: None)
    assert IR.read(2027) == (None, None)
    monkeypatch.setattr(IR, "official", lambda season: {5: "out"})
    assert IR.read(2027) == ({5: "out"}, "nba official report")
    assert IR.read() == ({}, "espn")                                     # no season: no fallback asked for, ESPN's answer as it is


def test_prop_picks_are_logged_only_by_a_build_that_read_a_list(monkeypatch):
    from nbamodel import pipeline
    for source, ok in (("espn", True), ("nba official report", True), ("carried", False), (None, False)):
        monkeypatch.setattr(pipeline, "INJURY_SOURCE", source)
        assert pipeline.picks_allowed() is ok


def test_build_injuries_records_where_and_when_the_list_was_read(monkeypatch):
    from nbamodel import pipeline
    monkeypatch.setattr(IR, "for_build", lambda season, now: ({7: "out"}, "carried", "2026-12-10T11:07:00-05:00"))
    assert pipeline.build_injuries(2027, _now()) == {7: "out"}
    assert (pipeline.INJURY_SOURCE, pipeline.INJURY_AS_OF) == ("carried", "2026-12-10T11:07:00-05:00")
