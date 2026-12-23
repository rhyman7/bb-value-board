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
    assert W.next_sleep(u(20, 30)) == 3600                    # between slots: at least hourly (Dec 22, 2026)
    s = W.next_sleep(u(21, 40))                               # until 22:27, plus a minute
    assert s == (47 + 1) * 60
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


# ---- fix C5 (Dec 4, 2026): the build schedule follows tip times ----

def et(h, m=0, d=29, mo=11):
    return datetime(2026, mo, d, h, m, tzinfo=ET).astimezone(UTC)


def covered(tips, now):
    slots = [s.at for s in W.all_slots(now, tips)]
    return all(any(W._covers(a, t) for a in slots) for t in tips)


def test_weekend_slate_gets_a_build_before_every_tip():
    # a Sunday like Nov 29: college at noon, NBA at 1, 3:30, 6, 7, 9 and 10:30 PM ET
    tips = [et(12), et(13), et(15, 30), et(18), et(19), et(21), et(22, 30)]
    now = et(7)
    extra = [a.astimezone(ET).strftime("%H:%M") for a in W.tip_slots(tips, now)]
    assert extra == ["10:00", "16:00"]        # noon game: 10 AM; 6 PM game (11:07 is 6h53 out, 5:07 only 53 min): 4 PM
    assert covered(tips, now)


def test_weekday_evening_slate_adds_nothing():
    tips = [et(19, d=1, mo=12), et(19, 30, d=1, mo=12), et(22, d=1, mo=12), et(22, 30, d=1, mo=12)]
    assert W.tip_slots(tips, et(7, d=1, mo=12)) == []
    assert covered(tips, et(7, d=1, mo=12))


def test_holiday_tournament_morning_and_hawaii_late_games():
    tips = [et(10, d=24), et(11, d=24), et(12, 30, d=24), et(23, 59, d=24)]
    extra = [a.astimezone(ET).strftime("%H:%M") for a in W.tip_slots(tips, et(6, d=24))]
    assert extra == ["08:00", "21:59"]        # 8 AM covers 10, 11 and 12:30; 5:07 PM is 6h52 before 11:59 PM
    assert covered(tips, et(6, d=24))


def test_no_slot_before_seven_am():
    assert W.tip_slots([et(7, 15)], et(5)) == []                       # too early to be of use
    assert [a.astimezone(ET).strftime("%H:%M") for a in W.tip_slots([et(8, 45)], et(5))] == ["07:00"]


def test_plan_does_not_shift_as_games_tip():
    tips = [et(12), et(13), et(15, 30), et(18), et(19), et(21), et(22, 30)]
    assert W.tip_slots(tips, et(7)) == W.tip_slots(tips, et(17))


def test_watchdog_opens_tip_slot_at_its_time_and_sleeps_until_then():
    tips = [et(12), et(18)]
    assert W.open_slot(et(10), tips) == et(10)                 # tip slots have no 20-minute grace
    assert W.open_slot(et(11, 35), tips) == et(11, 7)                 # then the 11:07 anchor
    assert W.next_sleep(et(8), tips) == (30 + 1) * 60         # wake at 8:30 (the noon game enters the loop's window), plus a minute
    assert W.next_sleep(et(9), tips) == 30 * 60               # a game within 3.5 h: every 30 minutes (H20)
    assert W.open_slot(et(16, 5), tips) == et(16)


def test_tip_slot_build_does_not_stand_in_for_the_next_anchor():
    tips = [et(12)]
    anchor = et(11, 7)                                         # 16:07 UTC
    since = W.counts_from(anchor, et(11, 30), tips)
    assert since == et(10, 30)
    own = et(10, 3).isoformat().replace("+00:00", "Z")         # the 10:00 tip slot's own build
    assert W.decide([{"created_at": own, "status": "completed"}], anchor, since)[0] is True
    later = et(10, 45).isoformat().replace("+00:00", "Z")      # a build started later does count
    assert W.decide([{"created_at": later, "status": "completed"}], anchor, since)[0] is False


def test_cron_gate_skips_late_crons_at_odd_hours():
    tips = [et(19, d=1, mo=12)]
    assert W.open_slot(et(1, 45, d=1, mo=12), tips, early=True) is None    # Dec 1 1:45 AM ET: skip
    assert W.open_slot(et(5, 51, d=1, mo=12), tips, early=True) is None    # 5:51 AM ET: skip
    assert W.open_slot(et(11, 7, d=1, mo=12), tips, early=True) == et(11, 7, d=1, mo=12)   # on time: build
    assert W.open_slot(et(16, 30, d=3, mo=12), tips, early=True) == et(17, 7, d=3, mo=12)  # Dec 3 late cron counts for 5:07


def test_loop_due_reads_tips_from_the_feeds(tmp_path, monkeypatch):
    import json, os
    d = tmp_path / "docs" / "feed"; d.mkdir(parents=True)
    (tmp_path / "scripts").mkdir()
    (d / "nba.json").write_text(json.dumps({"games": [{"tip": "2026-12-05T19:00:00-05:00"}]}))
    (d / "cbb.json").write_text(json.dumps({"games": [{"tip": "2026-12-05T12:00:00-05:00"}, {"tip": None}]}))
    monkeypatch.setattr(W.os.path, "abspath", lambda p: str(tmp_path / "scripts" / "watchdog.py"))
    at = lambda h: datetime(2026, 12, 5, h, tzinfo=ET)
    assert W.loop_due(at(9)) is True                           # noon college game within 3.5 h
    assert W.loop_due(at(13)) is False                         # 7 PM is 6 h away
    assert W.loop_due(at(13), until=at(17)) is True            # but within 3.5 h of the loop's end
    assert W.loop_due(at(20)) is False


def test_fetch_tips_reads_espn_scoreboards(monkeypatch):
    import io, json
    seen = []

    class R(io.BytesIO):
        def __enter__(self): return self
        def __exit__(self, *a): return False

    def fake(req, timeout=30):
        seen.append(req.full_url)
        evs = [{"date": "2026-11-29T17:00Z", "competitions": [{"timeValid": True}]},
               {"date": "2026-11-29T05:00Z", "competitions": [{"timeValid": False}]}]   # time TBD: left out
        return R(json.dumps({"events": evs}).encode())

    monkeypatch.setattr(W.urllib.request, "urlopen", fake)
    tips = W.fetch_tips(et(9))
    assert tips == [datetime(2026, 11, 29, 17, 0, tzinfo=UTC)]
    assert len(seen) == 4 and any("dates=20261130" in s for s in seen) and any("groups=50" in s for s in seen)


def test_coverage_alert_once_for_a_game_that_tipped_without_prop_lines():   # fix C3
    from datetime import datetime, timedelta, timezone
    tip = datetime(2026, 12, 5, 0, 0, tzinfo=timezone.utc)
    cov = {"games": [{"label": "PHI at ATL", "tip": "2026-12-05T00:00:00Z", "players_with_lines": 0},
                     {"label": "SA at DAL", "tip": "2026-12-05T00:00:00Z", "players_with_lines": 15}]}
    a = W.coverage_alerts(cov, tip - timedelta(minutes=30), tip + timedelta(minutes=5))
    assert len(a) == 1 and "PHI at ATL" in a[0]
    assert W.coverage_alerts(cov, tip + timedelta(minutes=5), tip + timedelta(minutes=40)) == []
    assert W.coverage_alerts(None, tip, tip) == []


# ---- the pre-tip loop (fix H20, Dec 14, 2026) -----------------------------------------------------

def lrun(status, started=None, d=14):
    r = {"status": status, "created_at": (started or u(0, d=d)).isoformat().replace("+00:00", "Z")}
    if started:
        r["run_started_at"] = r["created_at"]
    return r


def test_watchdog_starts_the_loop_when_a_game_is_near_and_none_runs():
    now = u(22, 40, d=14)                                      # Dec 14, 5:40 PM ET: 7 PM tips, no loop (as it was)
    tips = [u(0, 0, d=15), u(3, 0, d=15)]
    start, why = W.loop_decide([lrun("completed", u(14, 56, d=14))], tips, now)
    assert start and "no loop is running" in why
    assert W.loop_decide([], [u(5, 0, d=15)], now)[0] is False                 # nothing within 3.5 h
    assert W.loop_decide([lrun("queued")], tips, now)[0] is False


def test_watchdog_queues_the_next_loop_before_the_running_one_hits_its_cap():
    # Dec 10: a loop that started 14:53 UTC stops at its cap, 20:23 (330 min since fix H25); games at 0:00-3:00 UTC still to come
    running = lrun("in_progress", u(14, 53, d=10))
    assert W.loop_end(running) == u(20, 23, d=10)
    tips = [u(19, 0, d=10), u(23, 45, d=10), u(3, 0, d=11)]   # 23:45 (was 0:00): inside the new 20:23 end + 3.5 h
    assert W.loop_decide([running], tips, u(18, 0, d=10))[0] is False          # 2.5 h left: nothing yet
    start, why = W.loop_decide([running], tips, u(19, 40, d=10))
    assert start and "queued the next" in why
    # an evening loop runs to 04:30 UTC (11:30 PM ET): nothing queued for games it covers
    eve = lrun("in_progress", u(23, 0, d=10))
    assert W.loop_end(eve) == u(4, 30, d=11)
    assert W.loop_decide([eve], [u(3, 0, d=11)], u(3, 45, d=11))[0] is False


def test_watchdog_wakes_every_half_hour_while_games_are_near():
    assert W.next_sleep(u(20, 10, d=14), [u(0, 0, d=15)]) == (20 + 1) * 60    # the game enters the window at 20:30
    assert W.next_sleep(u(20, 30, d=14), [u(23, 30, d=14)]) == 30 * 60        # within 3.5 h, no slot open


# fix H25 (review finding bb F-13): daylight saving starts Mar 14, 2027
def ny(y, mo, d, h, m=0):
    return datetime(y, mo, d, h, m, tzinfo=ET).astimezone(UTC)


def test_anchors_are_new_york_times_in_winter_and_summer():
    est = W.slots_near(ny(2026, 12, 14, 12))
    edt = W.slots_near(ny(2027, 3, 16, 12))
    assert ny(2026, 12, 14, 11, 7) in est and ny(2026, 12, 14, 17, 7) in est
    assert ny(2026, 12, 14, 17, 7) == u(22, 7, d=14)                              # unchanged in winter
    assert ny(2027, 3, 16, 11, 7) in edt and ny(2027, 3, 16, 17, 7) in edt
    assert datetime(2027, 3, 16, 22, 7, tzinfo=UTC) not in edt                    # no longer 6:07 PM EDT


def test_seven_pm_tip_adds_no_extra_evening_build_in_daylight_time():
    for day in ((2026, 12, 14), (2027, 3, 16)):
        tip = ny(*day, 19, 0)
        assert W.tip_slots([tip], ny(*day, 12)) == []


def test_loop_stop_is_eleven_thirty_new_york_time():
    assert W.loop_stop(ny(2026, 12, 14, 17)) == ny(2026, 12, 14, 23, 30) == u(4, 30, d=15)
    assert W.loop_stop(ny(2027, 3, 16, 17)) == ny(2027, 3, 16, 23, 30)            # 03:30 UTC in EDT
    # a build finishing 7:30 AM EDT: the loop runs (to its cap), not skipped as before
    start = ny(2027, 3, 16, 7, 30)
    end = W.loop_end({"run_started_at": start.isoformat()})
    assert end == start + W.LOOP_CAP and end > start
    # after midnight ET: the night just ended, nothing to do
    assert W.loop_stop(ny(2027, 3, 17, 1, 0)) < ny(2027, 3, 17, 1, 0)


def test_backstop_ignores_gated_no_op_runs(monkeypatch):
    now = u(22, 0)
    noop = {"id": 1, "event": "schedule", "status": "completed", "created_at": u(21, 0).isoformat()}
    built = {"id": 2, "event": "workflow_dispatch", "status": "completed", "created_at": u(21, 0).isoformat()}
    jobs = {1: [{"name": "gate", "conclusion": "success"}, {"name": "update", "conclusion": "skipped"}]}
    monkeypatch.setattr(W, "_api", lambda path, *a, **k: {"jobs": jobs[int(path.split("/")[2])]})
    assert B.gated_noop(noop) is True and B.gated_noop(built) is False
    assert B.decide([noop], now, B.gated_noop)[0] is True
    assert B.decide([built], now, B.gated_noop)[0] is False


def test_watchdog_slot_ignores_gated_no_op_runs(monkeypatch):
    """Fix H25b: a late cron whose gate built nothing doesn't stand in for a slot's build."""
    noop = {"id": 1, "event": "schedule", "status": "completed", "created_at": u(21, 40).isoformat()}
    real = {"id": 2, "event": "schedule", "status": "completed", "created_at": u(21, 40).isoformat()}
    jobs = {1: [{"name": "update", "conclusion": "skipped"}], 2: [{"name": "update", "conclusion": "success"}]}
    monkeypatch.setattr(W, "_api", lambda path, *a, **k: {"jobs": jobs[int(path.split("/")[2])]})
    assert W.decide([noop], u(22, 7), noop=W.gated_noop)[0] is True
    assert W.decide([real], u(22, 7), noop=W.gated_noop)[0] is False
    assert W.decide([noop], u(22, 7))[0] is False                     # without the filter it counted


def _feeds(tmp_path, monkeypatch, nba=(), cbb=()):
    import json
    d = tmp_path / "docs" / "feed"; d.mkdir(parents=True)
    (tmp_path / "scripts").mkdir()
    (d / "nba.json").write_text(json.dumps({"games": [{"tip": t} for t in nba]}))
    (d / "cbb.json").write_text(json.dumps({"games": [{"tip": t} for t in cbb] + [{"tip": None}]}))
    monkeypatch.setattr(W.os.path, "abspath", lambda p: str(tmp_path / "scripts" / "watchdog.py"))


def test_feed_tips_reads_both_board_feeds_in_utc(tmp_path, monkeypatch):
    _feeds(tmp_path, monkeypatch, nba=["2026-12-15T20:00:00-05:00"], cbb=["2026-12-15T17:00:00-05:00"])
    assert W.feed_tips() == [u(22, 0, d=15), u(1, 0, d=16)]


def test_watchdog_starts_no_loop_for_a_game_that_is_not_on_a_board(tmp_path, monkeypatch):
    """Fix H25, Dec 15, 2026: an 11 AM ET college game on ESPN but not on the board started loops at
    7:31 and 8:01 AM ET; the second idled until 1:32 PM. The loop decision now reads the board feeds."""
    _feeds(tmp_path, monkeypatch, nba=["2026-12-15T20:00:00-05:00"], cbb=["2026-12-15T17:00:00-05:00"])
    espn = [u(16, 0, d=15), u(22, 0, d=15), u(1, 0, d=16)]
    now = u(13, 1, d=15)                                                       # 8:01 AM ET
    assert W.loop_decide([], espn, now)[0] is True                             # what happened
    assert W.loop_decide([], W.feed_tips(), now)[0] is False                   # what happens now
    start, why = W.loop_decide([], W.feed_tips(), u(18, 45, d=15))             # 1:45 PM ET: 5 PM game within 3.5 h
    assert start and "22:00 UTC" in why
    # hand-off: an off-board game after a running loop's end doesn't queue the next one
    running = lrun("in_progress", u(13, 1, d=15))
    end = W.loop_end(running)
    assert W.loop_decide([running], [end + timedelta(hours=1)], end - timedelta(minutes=30))[0] is True
    assert W.loop_decide([running], [], end - timedelta(minutes=30))[0] is False


def test_watchdog_main_passes_the_board_games_to_the_loop_decision(monkeypatch):
    now = datetime.now(UTC)
    seen = {}
    monkeypatch.setattr(W, "_tips", lambda n: [now + timedelta(hours=1)])          # ESPN: an off-board game soon
    monkeypatch.setattr(W, "feed_tips", lambda: [now + timedelta(hours=8)])         # board: nothing near
    monkeypatch.setattr(W, "open_slot", lambda *a, **k: None)
    monkeypatch.setattr(W, "previous_check", lambda n: n)
    def api(path, method="GET", body=None):
        if method == "POST":
            seen["dispatch"] = path
        return {"workflow_runs": []}
    monkeypatch.setattr(W, "_api", api)
    monkeypatch.setattr(sys, "argv", ["watchdog.py"])
    assert W.main() == 0
    assert "dispatch" not in seen


def test_a_failed_build_is_tried_once_more_then_left_alone():   # Dec 22, 2026
    bad = lambda h, m: dict(run(h, m), conclusion="failure")
    start, why = W.decide([bad(22, 10)], u(22, 7))
    assert start is True and "ended failure" in why
    assert W.decide([bad(22, 10), bad(22, 40)], u(22, 7)) == (False, "gave up: 2 runs failed since 21:07 UTC")
    assert W.decide([bad(22, 10), dict(run(22, 40), conclusion="success")], u(22, 7))[0] is False
    assert W.decide([bad(22, 10), run(22, 40, status="in_progress")], u(22, 7))[0] is False
