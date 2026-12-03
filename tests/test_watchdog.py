"""The Watchdog (late board builds), the props backstop and the tip-time rule for reading props."""
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import props_backstop as B  # noqa: E402
import watchdog as W  # noqa: E402

from oddsapi import props  # noqa: E402

UTC = timezone.utc
ET = ZoneInfo("America/New_York")


def u(h, m=0, d=2):
    return datetime(2026, 12, d, h, m, tzinfo=UTC)


def run(h, m=0, d=2, status="completed"):
    return {"created_at": u(h, m, d).isoformat().replace("+00:00", "Z"), "status": status}


def test_slot_opens_twenty_minutes_in_and_closes_after_four_hours():
    assert W.open_slot(u(22, 20)) is None                    # past the morning slot's 20:07 close, before 22:27
    assert W.open_slot(u(22, 27)) == u(22, 7)
    assert W.open_slot(u(1, 30, d=3)) == u(22, 7)            # still open after midnight UTC
    assert W.open_slot(u(2, 10, d=3)) is None
    assert W.open_slot(u(16, 30)) == u(16, 7)
    assert W.open_slot(datetime(2026, 8, 2, 22, 30, tzinfo=UTC)) is None   # out of season


def test_the_three_december_days_would_have_started_a_build():
    # Dec 2, 2026: GitHub's runs were created at 13:47 and 17:25 UTC; nothing after the 22:07 slot
    start, why = W.decide([run(13, 47), run(17, 25)], u(22, 7))
    assert start and "no run" in why


def test_no_second_build_when_github_was_on_time_or_one_is_running():
    assert W.decide([run(22, 38)], u(22, 7))[0] is False
    assert W.decide([run(21, 30)], u(22, 7))[0] is False      # up to an hour early counts
    assert W.decide([run(13, 0), run(22, 30, status="in_progress")], u(22, 7))[0] is False
    assert W.decide([run(20, 59)], u(22, 7))[0] is True


def test_sleep_is_bounded_and_reaches_the_next_slot():
    assert W.next_sleep(u(22, 40)) == 30 * 60                 # slot open: look again in half an hour
    s = W.next_sleep(u(20, 30))                               # between slots: until 22:27, plus a minute
    assert s == (117 + 1) * 60
    assert W.MIN_SLEEP <= W.next_sleep(u(3, 0)) <= W.MAX_SLEEP


def test_props_are_due_by_time_to_tip_not_by_the_clock():
    tip = datetime(2026, 12, 2, 19, 0, tzinfo=ET)
    at = lambda h, m=0: datetime(2026, 12, 2, h, m, tzinfo=ET)
    assert props.due({"g": tip}, at(12, 32)) == set()         # 6.5 hours out: too early
    assert props.due({"g": tip}, at(13, 0)) == {"g"}
    assert props.due({"g": tip}, at(17, 27)) == {"g"}
    assert props.due({"g": tip}, at(19, 0)) == set()          # tipped
    assert props.due({"g": datetime(2026, 12, 2, 13, 0, tzinfo=ET)}, at(11, 10)) == {"g"}   # afternoon game, morning build
    assert props.due({"g": None}, at(15, 0)) == set() and props.due({"g": None}, at(16, 5)) == {"g"}   # no tip time: old rule


def test_backstop_finds_games_near_tip_with_no_lines():
    now = u(23, 30)                                           # 6:30 PM ET
    games = [{"id": 1, "tip": "2026-12-02T19:00:00-05:00"}, {"id": 2, "tip": "2026-12-02T22:30:00-05:00"},
             {"id": 3, "tip": "2026-12-02T18:00:00-05:00"}, {"id": 4, "tip": None}]
    assert B.missing(games, set(), now) == ["1"]              # 2 is over 3 hours out, 3 has tipped, 4 has no time
    assert B.missing(games, {"1"}, now) == []


def test_backstop_reads_lines_from_the_log(tmp_path):
    p = tmp_path / "log.csv"
    p.write_text("date,game_id,name,line_points,line_rebounds,line_assists,line_threes\n"
                 "2026-12-02,1,A,22.5,,,\n2026-12-02,2,B,,,,\n2026-12-01,3,C,10.5,,,\n")
    assert B.logged_games(p, "2026-12-02") == {"1"}


def test_backstop_waits_after_a_recent_build():
    now = u(23, 30)
    assert B.decide([run(22, 30)], now)[0] is False           # an hour ago
    assert B.decide([run(17, 25)], now)[0] is True
    assert B.decide([run(17, 25), run(23, 0, status="queued")], now)[0] is False
