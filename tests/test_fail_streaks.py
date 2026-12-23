"""The alerts for something that keeps failing (scripts/fail_streaks.py; the same file in both board repos)."""
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import fail_streaks as FS  # noqa: E402

T0 = datetime(2026, 12, 16, 21, 0, tzinfo=timezone.utc)
at = lambda h: T0 + timedelta(hours=h)


def run(h, end="failure", **kw):
    s = at(h).isoformat().replace("+00:00", "Z")
    return {"id": h, "created_at": s, "updated_at": s, "status": "completed", "conclusion": end, "html_url": f"https://x/{h}", **kw}


def test_two_failures_in_a_row_are_raised_once_then_daily():
    runs = [run(0, "success"), run(1), run(3)]
    assert FS.streak_alert("B", runs[:2], at(0), at(2)) is None                 # one failure
    a = FS.streak_alert("B", runs, at(2), at(3.5))
    assert a and "last 2 runs failed" in a and a.endswith("https://x/3")
    assert FS.streak_alert("B", runs, at(3.5), at(4.5)) is None                 # already raised
    assert FS.streak_alert("B", runs + [run(5)], at(4.5), at(5.5)) is None      # a third failure: same streak
    assert FS.streak_alert("B", runs, at(26.5), at(27.5)) is not None           # a day on
    assert FS.streak_alert("B", runs, at(27.5), at(28.5)) is None


def test_a_good_run_ends_it_and_cancelled_or_unfinished_runs_say_nothing():
    assert FS.streak_alert("B", [run(1), run(3), run(3.2, "success")], at(2), at(3.5)) is None
    assert FS.streak_alert("B", [run(1), run(2, "cancelled"), run(3)], at(2), at(3.5)) is not None
    live = dict(run(3.2), status="in_progress", conclusion=None)
    assert FS.streak_alert("B", [run(1), run(3), live], at(2), at(3.5)) is not None
    assert FS.streak_alert("B", [run(1), run(2, "success"), run(3)], at(2), at(3.5)) is None


def test_runs_that_did_nothing_are_left_out():
    runs = [run(1), run(2, "success", event="schedule"), run(3)]
    assert FS.streak_alert("B", runs, at(2), at(3.5), noop=lambda r: r.get("event") == "schedule") is not None


def test_prop_ladder_prices():
    now = at(10)
    iso = lambda h: at(h).isoformat()
    fresh = {"pulledAt": iso(9.5), "sportOk": {"NFL": iso(9.5), "NBA": iso(9.5)}}
    assert FS.prices_alert(fresh, at(9), now) is None
    one = dict(fresh, sportOk={"NFL": iso(9.5), "NBA": iso(6.5)})
    a = FS.prices_alert(one, at(9), now)                                        # 3 h passed at 9.5
    assert a and "NBA prices" in a
    assert FS.prices_alert(one, at(9.8), now) is None
    old = {"pulledAt": iso(6.5)}                                                # a file from before sportOk
    assert FS.prices_alert(old, at(9), now) and "Prop Ladder: prices" in FS.prices_alert(old, at(9), now)
    assert FS.prices_alert(old, at(33), at(34)) is not None                     # a day on
