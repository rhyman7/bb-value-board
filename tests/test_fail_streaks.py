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


def test_the_prop_ladder_refresh_streak_reaches_the_alerts(monkeypatch):
    """F18: two red refreshes push even while the prices are fresh; a read error is not an alert."""
    import io
    import json
    import watchdog as W
    now, runs = at(3.5), [run(0, "success"), run(1), run(3)]
    monkeypatch.setattr(W, "_api", lambda *a, **k: {"workflow_runs": []})
    monkeypatch.setattr(W, "LADDER_MONTHS", {now.month})
    monkeypatch.setenv("GH_TOKEN", "x")
    answers = {"refresh": lambda: {"workflow_runs": runs}}

    def opened(req, timeout=0):
        body = answers["refresh"]() if "refresh.yml" in req.full_url else {"pulledAt": now.isoformat()}
        return io.BytesIO(json.dumps(body).encode())
    monkeypatch.setattr(W.urllib.request, "urlopen", opened)
    call = lambda: W.failing_alerts(*([[]] if "failed" in W.failing_alerts.__code__.co_varnames[:1] else []), at(2), now)
    assert [a[:46] for a in call()] == ["Prop Ladder refresh: the last 2 runs failed, t"]

    def refused():
        raise OSError("HTTP 500")
    answers["refresh"] = refused
    assert call() == []


def test_the_other_watchdog_stopping_is_raised_once():
    """Second review F17: Dec 23, 2026, basketball's chain died at 20:31 UTC and nothing said so for 4 hours."""
    dead = [run(0, "success"), run(0.5)]
    assert FS.stopped_alert("W", dead, at(1), at(1.9)) is None                  # 1.4 h
    a = FS.stopped_alert("W", dead, at(1.9), at(2.1))
    assert a and "W has stopped" in a
    assert FS.stopped_alert("W", dead, at(2.1), at(3)) is None                  # already raised
    assert FS.stopped_alert("W", dead, at(25.9), at(26.1)) is not None          # a day on
    assert FS.stopped_alert("W", dead + [dict(run(1), status="in_progress")], at(1.9), at(2.1)) is None
    assert FS.stopped_alert("W", dead, at(500), at(501)) is None                # the off-season
    assert FS.stopped_alert("W", [], at(1.9), at(2.1)) is None


def test_a_live_page_behind_main():
    """F31: raised an hour after the first build the page is missing, however many follow it."""
    iso = lambda h: at(h).isoformat()
    utc = f"{at(0):%Y-%m-%d %H:%M} UTC"                                         # football's stamp
    own, missing, later = iso(.1), iso(5), iso(5.9)
    ask = lambda since, now, live=utc, repo=iso(5.8), cs=(own, missing, later): FS.live_alert("NFL board", live, repo, list(cs), at(since), at(now))
    assert ask(5.5, 5.95) is None                                               # still publishing
    assert "live page is behind" in ask(5.9, 6.1)
    assert ask(6.1, 7) is None                                                  # already raised
    assert ask(29.9, 30.1) is not None
    assert ask(5.9, 6.1, live=iso(5.8)) is None                                 # published
    assert ask(5.9, 6.1, live=iso(5.9)) is None                                 # the live page is newer than this checkout


def test_a_log_that_stopped():
    assert FS.log_alert("L", at(0), at(23), at(23.9), 24) is None
    assert "nothing new since" in FS.log_alert("L", at(0), at(23.9), at(24.5), 24)
    assert FS.log_alert("L", at(0).isoformat(), at(24.5), at(25), 24) is None
    assert FS.log_alert("L", at(0), at(400), at(401), 24) is None


def test_a_dead_watchdog_is_started_again(monkeypatch):
    """F17: scripts/watchdog_alive.py, run by the builds."""
    import watchdog_alive as A
    fb, bb = "rhyman7/fb-value-board", "rhyman7/bb-value-board"
    done, busy = run(1), dict(run(2), status="in_progress")
    assert A.needed([done], 12, fb)[0] and A.needed([], 12, bb)[0]
    assert not A.needed([done, busy], 12, fb)[0]
    assert not A.needed([done], 12, fb, "off")[0]
    assert not A.needed([done], 5, fb)[0] and A.needed([done], 5, bb)[0]
    sent, fails = [], [2]

    def api(path, method="GET", body=None):
        if method == "POST":
            if fails[0]:
                fails[0] -= 1
                raise OSError("HTTP 500")                                       # what ended the chain on Dec 23
            sent.append(body)
            return None
        return {"workflow_runs": [done]}
    monkeypatch.setattr(A, "_api", api)
    monkeypatch.setattr(A.time, "sleep", lambda s: None)
    monkeypatch.setattr(A, "SEASON", {})
    monkeypatch.setenv("GITHUB_REPOSITORY", fb)
    assert A.main() == 0 and sent == [{"ref": "main"}]
    fails[0] = 99
    assert A.main() == 0 and len(sent) == 1                                     # never fails the build that calls it


def test_the_chain_retries_and_the_builds_restart_it():
    """F17: the workflows carry the retry and the restart step."""
    wf = Path(__file__).resolve().parents[1] / ".github" / "workflows"
    assert "for try in 1 2 3 4 5 6" in (wf / "watchdog.yml").read_text()
    names = ("update.yml", "update-cfb.yml", "market.yml") if (wf / "update.yml").exists() else ("update-nba.yml", "pretip.yml")
    for n in names:
        s = (wf / n).read_text()
        assert "watchdog_alive.py" in s and "actions: write" in s and "vars.WATCHDOG_CHAIN" in s, n
