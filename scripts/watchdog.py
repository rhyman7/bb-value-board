"""Start the NBA and college board update when GitHub's own schedule is late or skips it.

Why: the update is scheduled for 16:07 and 22:07 UTC (about 11 AM and 5 PM New York time), but
GitHub starts timed runs whenever it gets to them. From Nov 19 to Nov 29, 2026 they started 5 to 7
hours late; from Nov 30 to Dec 2 they started 13 to 22 hours late, so no board was built in the
evening and no prop lines were read (the pull needs a run shortly before tip). Found Dec 2, 2026.

What it does: for each slot, from when it opens until it closes, if no "Update NBA and college
boards" run has been created since an hour before the slot and none is queued or running, it starts
one (workflow_dispatch, no inputs: the plain daily build). It never edits files or commits; besides
the build it starts only the pre-tip loop (below).

Slots (fix C5, Dec 4, 2026: the schedule follows tip times). The Dec 3 review found games tipping
before their first build of the day: Nov 23, 5 of 10 (the first build ran at 7:47 PM ET); Nov 29,
4 of 10 afternoon games; and builds at odd hours (1:45 and 5:51 AM ET). So there are two kinds:
- the two daily anchors, 16:07 and 22:07 UTC (the crons in update-nba.yml): open from 20 minutes
  after until 4 hours after;
- tip slots: every NBA or college game today or tomorrow (ESPN's scoreboards, free) must have a
  build that starts between 6 hours (the props window, oddsapi.props.WINDOW_HOURS) and 90 minutes
  before its tip. For the earliest game no slot covers, a slot is added 2 hours before its tip (not
  before 7 AM ET), and so on through the day. A tip slot is watched from its time for 90 minutes.
  If ESPN can't be read, only the anchors are watched (as before Dec 4).

`--gate` is the same rule for update-nba.yml's own timed (cron) runs: such a run builds only if a slot
is open (from an hour before it) and no other run has been created for it, so a cron that GitHub
starts hours late, at an hour no slot needs, does nothing. It prints `due=true|false`. A build
started by hand, by the Watchdog or by the props backstop always runs.

Prop coverage (fix C3, Dec 4, 2026): it reads docs/nba/props_coverage.json (scripts/props_coverage.py)
and raises, once, each NBA game that tipped since the previous Watchdog run with no prop lines: written
to ALERT_FILE, and the Action's last step fails so GitHub emails. It starts nothing for this.

Keeps failing (Dec 22, 2026): it raises an alert when the last two finished runs of the board build or the
pre-tip loop both failed and nothing has worked since, and once more for each further 24 hours; January to
June also when Prop Ladder's prices have not been read for over 3 hours (fb-value-board's Watchdog has August
to December). Rules: scripts/fail_streaks.py, the same file in both repos. And a failed build no longer
counts as covering its slot: it is tried once more, then left alone (`decide`).

Stopped or unpublished (second review F17 and F31, Dec 23, 2026; `quiet_alerts`): it raises an alert when football's
Watchdog has had no run for 1.5 hours, a board's live page has missed a build for over an hour, the shadow log
has had nothing new for 36 hours or a league's Circa log for 24 hours while games are near.
scripts/watchdog_alive.py restarts this Watchdog from the board build and the pre-tip loop.

The pre-tip loop (fix H20, Dec 14, 2026): pretip.yml starts when a board build finishes
(workflow_run), but GitHub sends no such event for a build the Watchdog itself started (the Actions
token), so from Dec 5 to Dec 14 the 38 Watchdog builds started no loop, and with GitHub's crons hours
late most NBA nights had no loop: 304 of 432 prop picks got no closing price. So the Watchdog also
starts pretip.yml itself (`loop_decide`): whenever a game in the board feeds tips within LOOP_HOURS and
no loop is queued or running, and, LOOP_HANDOFF before a running loop reaches its time cap, one more
(it waits in the concurrency group and starts the moment the first ends) when games still tip after
that. While a game tips within LOOP_HOURS it checks at least every 30 minutes. The loop decisions use
the board feeds' games (`feed_tips`, the same list `loop_due` reads), not ESPN's full scoreboards: the
loop has nothing to do for a game that isn't on a board (fix H25, Dec 15, 2026).

Needs GH_TOKEN (the Action's own token, with actions: write) and GITHUB_REPOSITORY. Prints what it
did, then a last line `sleep=<seconds>` for the workflow's chaining job (.github/workflows/watchdog.yml).
`--dry-run` prints what it would start and starts nothing.
"""
from __future__ import annotations

import json
import os
import sys
import urllib.request
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from typing import NamedTuple
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fail_streaks as FS  # noqa: E402

UTC = timezone.utc
ET = ZoneInfo("America/New_York")
WORKFLOW = "update-nba.yml"
# The anchors are 11:07 AM and 5:07 PM New York time (fix H25, Dec 14, 2026). They were UTC (16:07 and
# 22:07), which is the same in winter, but from Mar 14, 2027 (daylight time) 22:07 UTC is 6:07 PM EDT:
# too late to cover a 7 PM tip, so every such night added a tip slot and a second evening build (Odds
# API credits). update-nba.yml's UTC crons stay; in daylight time they fire an hour after the anchor and
# act as backups (the gate finds the Watchdog's build).
SLOTS_ET = (time(11, 7), time(17, 7))
LOOP_STOP_ET = time(23, 30)           # pretip.yml runs to 11:30 PM New York time (fix H25)
GRACE = timedelta(minutes=20)         # give GitHub's own start this long before stepping in (anchors only)
OPEN_FOR = timedelta(hours=4)         # past this the slot is left alone (the next one is near, or the night is over)
EARLY = timedelta(hours=1)            # a run created up to an hour before the slot counts for it
# tip slots (fix C5, Dec 4, 2026)
COVER_MAX = timedelta(hours=6)        # a build counts for a game if it starts at most 6 h before tip (the props window)
COVER_MIN = timedelta(minutes=90)     # ... and at least 90 minutes before (a build takes 5-25 minutes)
TIP_LEAD = timedelta(hours=2)         # a tip slot is this long before the first game it is added for
TIP_OPEN = timedelta(minutes=90)      # and is watched for this long (until 30 minutes before that tip)
FIRST_ET = time(7, 0)                 # no tip slot before 7 AM Eastern
SCOREBOARDS = {
    "nba": "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard?dates={d}",
    "cbb": "https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/scoreboard?dates={d}&groups=50&limit=400",
}
SEASON_MONTHS = (10, 11, 12, 1, 2, 3, 4, 5, 6)   # the months in the update's own cron
# the pre-tip loop (fix H20, Dec 14, 2026)
LOOP_WORKFLOW = "pretip.yml"
LOOP_HOURS = timedelta(hours=3.5)     # the loop works on games tipping within this (watchdog.loop_due)
LOOP_CAP = timedelta(minutes=330)     # pretip.yml runs at most this long from its start (GitHub stops jobs at 6 h)
LOOP_HANDOFF = timedelta(minutes=60)  # queue the next loop this long before a running one reaches its cap
QUEUED = ("queued", "waiting", "pending", "requested")
MIN_SLEEP, MAX_SLEEP = 10 * 60, 3600   # at least hourly, so a streak of failures is raised soon (was 5 h until Dec 22, 2026)
FAILED = ("failure", "timed_out", "startup_failure", "cancelled")   # a build that ended like this covers no slot
LADDER_MONTHS = {1, 2, 3, 4, 5, 6}   # Prop Ladder's prices; fb-value-board's Watchdog has August to December
BOTH_MONTHS = {10, 11, 12, 1, 2}     # both Watchdogs in season: each looks at the other (second review F17)
LIVE_FEEDS = (("NBA board", "docs/feed/nba.json"), ("College basketball board", "docs/feed/cbb.json"))   # F31
LIVE_SITE = "https://rhyman7.github.io/bb-value-board/"
OTHER_WATCHDOG = "https://api.github.com/repos/rhyman7/fb-value-board/actions/workflows/watchdog.yml/runs?per_page=20"
SHADOW_LOG_H = 36     # its longest gap Dec 4-23, 2026 was 27 hours
CIRCA_LOG_H = 24      # the longest gap Dec 2-23, 2026 was 20 hours
BUSY = ("queued", "in_progress", "waiting", "pending", "requested")


def _t(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


class Slot(NamedTuple):
    at: datetime          # UTC
    kind: str             # "anchor" or "tip"

    @property
    def opens(self) -> datetime:
        return self.at + (GRACE if self.kind == "anchor" else timedelta(0))

    @property
    def closes(self) -> datetime:
        return self.at + (OPEN_FOR if self.kind == "anchor" else TIP_OPEN)


def slots_near(now: datetime) -> list[datetime]:
    """The anchor times (UTC) of yesterday, today and tomorrow (New York dates), in order."""
    out = []
    for d in (-1, 0, 1):
        day = now.astimezone(ET).date() + timedelta(days=d)
        out += [datetime.combine(day, t, tzinfo=ET).astimezone(UTC) for t in SLOTS_ET]
    return sorted(out)


def loop_stop(start: datetime) -> datetime:
    """The 11:30 PM New York time a pre-tip loop started at `start` runs to: that evening's, or, for a
    start after midnight but before 4 AM, the one just gone (so it does nothing). pretip.yml's rule."""
    local = start.astimezone(ET)
    day = local.date() - (timedelta(days=1) if local.hour < 4 else timedelta(0))
    return datetime.combine(day, LOOP_STOP_ET, tzinfo=ET).astimezone(UTC)


def _covers(at: datetime, tip: datetime) -> bool:
    return tip - COVER_MAX <= at <= tip - COVER_MIN


def tip_slots(tips, now: datetime) -> list[datetime]:
    """Extra build times (UTC) so every game has a build 6 h to 90 min before it.
    Greedy: the earliest game no slot covers gets one 2 hours before its tip (not before 7 AM ET)."""
    have = list(slots_near(now))
    added = []
    for tip in sorted(tips):        # games already tipped too, so the day's plan doesn't shift as they start
        if any(_covers(a, tip) for a in have):
            continue
        local = tip.astimezone(ET)
        floor = datetime.combine(local.date(), FIRST_ET, tzinfo=ET).astimezone(UTC)
        at = max(tip - TIP_LEAD, floor)
        if at > tip - COVER_MIN / 3:  # a game before about 7:30 AM ET: nothing useful to add
            continue
        have.append(at)
        added.append(at)
    return sorted(added)


def all_slots(now: datetime, tips=()) -> list[Slot]:
    return sorted([Slot(a, "anchor") for a in slots_near(now)] + [Slot(a, "tip") for a in tip_slots(tips, now)])


def open_slot(now: datetime, tips=(), early: bool = False) -> datetime | None:
    """The slot being watched right now, if any (the latest-starting one when two overlap).
    early=True (the cron gate) counts a slot as open from an hour before it."""
    if now.month not in SEASON_MONTHS:
        return None
    hits = [s.at for s in all_slots(now, tips) if ((s.at - EARLY) if early else s.opens) <= now < s.closes]
    return max(hits) if hits else None


def fetch_tips(now: datetime) -> list[datetime]:
    """Tip times (UTC) of every NBA and Division I college game on ESPN's scoreboards for today and
    tomorrow (Eastern dates). Games with no set time are left out. Raises if a scoreboard can't be read."""
    out = []
    day = now.astimezone(ET).date()
    for d in (day, day + timedelta(days=1)):
        for url in SCOREBOARDS.values():
            req = urllib.request.Request(url.format(d=d.strftime("%Y%m%d")), headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=30) as r:
                js = json.loads(r.read())
            for ev in js.get("events", []):
                comp = (ev.get("competitions") or [{}])[0]
                if comp.get("timeValid") is False or ev.get("timeValid") is False or not ev.get("date"):
                    continue
                out.append(_t(ev["date"]))
    return sorted(set(out))


def counts_from(slot: datetime, now: datetime, tips=()) -> datetime:
    """A run counts for `slot` if created from an hour before it, but not within 30 minutes after the
    previous slot (so the build a 10:00 AM ET tip slot starts doesn't also stand in for the 11:07
    anchor)."""
    prev = [s.at for s in all_slots(now, tips) if s.at < slot]
    start = slot - EARLY
    if prev and max(prev) + timedelta(minutes=30) > start:
        start = max(prev) + timedelta(minutes=30)
    return start


def gated_noop(run: dict) -> bool:
    """A finished timed (cron) run whose gate said no build was due: its update job was skipped, so it
    built nothing. Until Dec 14, 2026 such runs counted as builds and held the props backstop off for
    2.5 hours (fix H25, review finding bb F-13) and could stand in for a Watchdog slot's build (fix
    H25b). Reads the run's jobs; if they can't be read, it counts."""
    if run.get("event") != "schedule" or run.get("status") != "completed":
        return False
    try:
        jobs = _api(f"actions/runs/{run['id']}/jobs")["jobs"]
    except Exception:
        return False
    upd = [j for j in jobs if j.get("name") == "update"]
    return bool(upd) and all(j.get("conclusion") == "skipped" for j in upd)


def decide(runs: list[dict], slot: datetime, since: datetime | None = None, noop=lambda r: False) -> tuple[bool, str]:
    """(start a run?, why) from the workflow's recent runs. `since`: runs created from then count
    (default an hour before the slot). `noop`: runs to leave out (gated_noop: timed runs that built nothing)."""
    since = since or slot - EARLY
    runs = [r for r in runs if not noop(r)]
    if any(r.get("status") in BUSY for r in runs):
        return False, "a run is already queued or running"
    done = [r for r in runs if _t(r["created_at"]) >= since]
    good = [r for r in done if r.get("conclusion") not in FAILED]
    if good:
        last = max(_t(r["created_at"]) for r in good)
        return False, f"a run was created at {last:%H:%M} UTC"
    if len(done) >= 2:                               # Dec 22, 2026: one retry, so a broken build can't burn credits
        return False, f"gave up: {len(done)} runs failed since {since:%H:%M} UTC"
    if done:
        return True, f"the run created at {_t(done[0]['created_at']):%H:%M} UTC ended {done[0]['conclusion']}"
    return True, f"no run since {since:%H:%M} UTC"


def loop_end(run: dict) -> datetime:
    """When a running pre-tip loop stops: its cap from the time it started, or 11:30 PM ET, whichever
    is first (pretip.yml's own rule)."""
    start = _t(run.get("run_started_at") or run["created_at"])
    return min(start + LOOP_CAP, loop_stop(start))


def loop_decide(runs: list[dict], tips, now: datetime) -> tuple[bool, str]:
    """(start a pre-tip loop?, why). runs: pretip.yml's recent runs; tips: today's and tomorrow's tip times."""
    if any(r.get("status") in QUEUED for r in runs):
        return False, "a loop is already queued"
    running = [r for r in runs if r.get("status") == "in_progress"]
    if running:
        end = max(loop_end(r) for r in running)
        later = [t for t in tips if end < t <= end + LOOP_HOURS]
        if end - now <= LOOP_HANDOFF and later:
            return True, (f"the running loop stops at {end:%H:%M} UTC and a game tips at {min(later):%H:%M} UTC: "
                          "queued the next")
        return False, f"a loop is running until {end:%H:%M} UTC"
    near = [t for t in tips if now < t <= now + LOOP_HOURS]
    if not near:
        return False, f"no game tips within {LOOP_HOURS.total_seconds() / 3600:g} h"
    return True, f"a game tips at {min(near):%H:%M} UTC and no loop is running"


def next_sleep(now: datetime, tips=()) -> int:
    """Seconds until the next check: when the next slot opens (20 minutes into an anchor, the time
    of a tip slot), or sooner while one is open."""
    slots = all_slots(now, tips)
    nxt = [s.opens for s in slots if s.opens > now]
    nxt += [t - LOOP_HOURS for t in tips if t - LOOP_HOURS > now]       # when a game enters the loop's window
    if open_slot(now, tips) is not None or any(now < t <= now + LOOP_HOURS for t in tips):
        secs = 30 * 60                                     # look again while the slot is open
        if nxt:
            secs = min(secs, int((min(nxt) - now).total_seconds()) + 60)
        return max(MIN_SLEEP, secs)
    secs = int((min(nxt) - now).total_seconds()) + 60 if nxt else MAX_SLEEP
    return max(MIN_SLEEP, min(MAX_SLEEP, secs))


def _api(path: str, method: str = "GET", body: dict | None = None):
    repo = os.environ["GITHUB_REPOSITORY"]
    req = urllib.request.Request(
        f"https://api.github.com/repos/{repo}/{path}", method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Authorization": f"Bearer {os.environ['GH_TOKEN']}", "Accept": "application/vnd.github+json",
                 "X-GitHub-Api-Version": "2022-11-28"})
    with urllib.request.urlopen(req, timeout=30) as r:
        raw = r.read()
    return json.loads(raw) if raw else None


def _tips(now: datetime) -> list[datetime]:
    try:
        tips = fetch_tips(now)
        print(f"Tip times: {len(tips)} NBA and college games today and tomorrow (ESPN).")
        return tips
    except Exception as e:
        print(f"ESPN scoreboards not read ({e!r}): watching the two daily slots only.")
        return []


def gate(now: datetime) -> int:
    """For update-nba.yml's timed (cron) runs: build only if a slot needs it."""
    tips = _tips(now)
    slot = open_slot(now, tips, early=True)
    if slot is None:
        print(f"No slot open at {now:%H:%M} UTC ({now.astimezone(ET):%-I:%M %p} ET): this late timed run does nothing.")
        print("due=false")
        return 0
    try:
        me = os.environ.get("GITHUB_RUN_ID", "")
        runs = [r for r in _api(f"actions/workflows/{WORKFLOW}/runs?per_page=15")["workflow_runs"] if str(r.get("id")) != me]
    except Exception as e:
        print(f"Runs not read ({e!r}): building.")
        print("due=true")
        return 0
    # a run already queued or running counts only if it was created for this slot
    since = counts_from(slot, now, tips)
    start, why = decide([r for r in runs if _t(r["created_at"]) >= since], slot, since, gated_noop)
    print(f"Slot {slot:%H:%M} UTC: {'build' if start else 'nothing to do'} ({why}).")
    print(f"due={'true' if start else 'false'}")
    return 0


COVERAGE = Path(__file__).resolve().parent.parent / "docs" / "nba" / "props_coverage.json"


def coverage_alerts(cov: dict | None, since: datetime, now: datetime) -> list[str]:
    """NBA games that tipped in (since, now] with no prop lines, once each."""
    out = []
    for g in (cov or {}).get("games") or []:
        try:
            tip = datetime.fromisoformat(str(g.get("tip")).replace("Z", "+00:00"))
        except ValueError:
            continue
        if since < tip <= now and not g.get("players_with_lines"):
            out.append(f"NBA props: {g.get('label')} tipped {tip:%a %H:%M} UTC with no prop lines")
    return out


FLAG_LAG_H = 3


def no_close_alerts(since: datetime, now: datetime) -> list[str]:
    """Bets graded with no closing price (Outstanding tracker F34, Jan 2, 2027), once each: FLAGS in
    scripts/records_rules.py. Read FLAG_LAG_H late, because a grade reaches main some time after its build stamps it."""
    import records_check
    import records_rules
    lag = timedelta(hours=FLAG_LAG_H)
    return records_check.flags_between(records_rules, since - lag, now - lag)


def previous_check(now: datetime) -> datetime:
    """When the previous Watchdog run started (at most 6 hours back); an hour ago if unknown."""
    try:
        me = str(os.environ.get("GITHUB_RUN_ID", ""))
        for r in _api("actions/workflows/watchdog.yml/runs?per_page=5")["workflow_runs"]:
            if str(r.get("id")) != me and _t(r["created_at"]) < now:
                return max(_t(r["created_at"]), now - timedelta(hours=6))
    except Exception:
        pass
    return now - timedelta(hours=1)


def failing_alerts(since: datetime, now: datetime) -> list[str]:
    """Workflows that keep failing, and Prop Ladder prices that stopped (scripts/fail_streaks.py)."""
    out = []
    for name, wf, noop in (("NBA and college board build", WORKFLOW, gated_noop), ("Pre-tip loop", LOOP_WORKFLOW, lambda r: False),
                           ("Shadow columns", "shadow-columns.yml", lambda r: False)):       # second review F31
        try:
            a = FS.streak_alert(name, _api(f"actions/workflows/{wf}/runs?per_page=100")["workflow_runs"], since, now, noop)
            out += [a] if a else []
        except Exception as e:
            print(f"{name}: failure streak could not be checked ({str(e)[:120]}).")
    if now.month in LADDER_MONTHS:
        try:
            with urllib.request.urlopen(urllib.request.Request(f"{FS.PRICES_URL}?t={int(now.timestamp())}",
                                                               headers={"User-Agent": "bb-value-board-watchdog"}), timeout=30) as r:
                a = FS.prices_alert(json.loads(r.read()), since, now)
            out += [a] if a else []
        except Exception as e:
            print(f"Prop Ladder prices: could not be read ({str(e)[:120]}).")
        try:                                      # F18: a step can fail while the prices stay fresh
            with urllib.request.urlopen(urllib.request.Request(FS.REFRESH_RUNS_URL, headers={
                    "Authorization": f"Bearer {os.environ['GH_TOKEN']}", "Accept": "application/vnd.github+json"}), timeout=30) as r:
                a = FS.streak_alert("Prop Ladder refresh", json.loads(r.read())["workflow_runs"], since, now)
            out += [a] if a else []
        except Exception as e:
            print(f"Prop Ladder refresh: failure streak could not be checked ({str(e)[:120]}).")
    return out


def _get(url: str, token: bool = False):
    h = {"User-Agent": "bb-value-board-watchdog", **({"Authorization": f"Bearer {os.environ['GH_TOKEN']}"} if token else {})}
    with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=30) as r:
        return json.loads(r.read())


def circa_last(league: str, root: Path | None = None) -> datetime | None:
    """When docs/lines/circa/<league>_<month>.csv last got a row (oddsapi/circa_log.py hides its own errors)."""
    root = root or Path(__file__).resolve().parent.parent / "docs" / "lines" / "circa"
    best = None
    for f in sorted(root.glob(f"{league}_????-??.csv"))[-2:]:
        for line in f.read_text().splitlines()[1:]:
            best = max(best or "", line.split(",", 1)[0])
    return datetime.strptime(best, "%Y-%m-%d %H:%M").replace(tzinfo=UTC) if best else None


def quiet_alerts(since: datetime, now: datetime) -> list[str]:
    """Things that stop without a red run (second review F17, F31): football's Watchdog, a board's published
    page, the shadow log, the Circa log. Rules: scripts/fail_streaks.py."""
    out = []

    def ask(name, fn):
        try:
            a = fn()
            out.extend([a] if a else [])
        except Exception as e:
            print(f"{name}: could not be checked ({type(e).__name__}: {str(e)[:120]}).")
    if now.month in BOTH_MONTHS:
        ask("Football's Watchdog", lambda: FS.stopped_alert(
            "Football's Watchdog", _get(OTHER_WATCHDOG, token=True)["workflow_runs"], since, now))
    root = Path(__file__).resolve().parent.parent
    for name, path in LIVE_FEEDS:
        def live(name=name, path=path):
            mine = json.loads((root / path).read_text())["generatedAt"]
            theirs = _get(f"{LIVE_SITE}{path}?t={int(now.timestamp())}")["generatedAt"]
            if FS.built_at(theirs) >= FS.built_at(mine):
                return None
            cs = _api(f"commits?path={path}&since={FS.built_at(theirs):%Y-%m-%dT%H:%M:%SZ}&per_page=100")
            return FS.live_alert(name, theirs, mine, [c["commit"]["committer"]["date"] for c in cs], since, now)
        ask(f"{name} live page", live)
    near = lambda names: any(now - timedelta(hours=6) < t <= now + timedelta(hours=12) for t in feed_tips(names))
    if near(("nba.json", "cbb.json")):
        ask("Shadow log", lambda: FS.log_alert(
            "Basketball shadow log", _api("commits?sha=shadow-log&per_page=1")[0]["commit"]["committer"]["date"], since, now, SHADOW_LOG_H))
    for lg, label in (("nba", "NBA"), ("cbb", "College basketball")):
        if near((f"{lg}.json",)):                 # only when it has games to log: Dec 24-27 has no college games
            ask(f"{label} Circa log", lambda lg=lg, label=label: (
                lambda last: FS.log_alert(f"{label} Circa and Pinnacle line log", last, since, now, CIRCA_LOG_H) if last else None)(circa_last(lg)))
    return out


def main() -> int:
    dry = "--dry-run" in sys.argv[1:]
    now = datetime.now(UTC)
    if "--gate" in sys.argv[1:]:
        return gate(now)
    print(f"Watchdog check at {now:%Y-%m-%d %H:%M} UTC ({now.astimezone(ET):%a %-I:%M %p} ET)")
    tips = _tips(now) if now.month in SEASON_MONTHS else []
    extra = [a for a in tip_slots(tips, now) if a.astimezone(ET).date() == now.astimezone(ET).date()]
    if extra:
        print("Tip slots today: " + ", ".join(f"{a.astimezone(ET):%-I:%M %p}" for a in extra) + " ET.")
    slot = open_slot(now, tips)
    if slot is None:
        print("Board update: no slot open.")
    else:
        runs = _api(f"actions/workflows/{WORKFLOW}/runs?per_page=15")["workflow_runs"]
        start, why = decide(runs, slot, counts_from(slot, now, tips), gated_noop)
        name = f"Board update, {slot:%H:%M} UTC slot"
        if not start:
            print(f"{name}: nothing to do ({why}).")
        elif dry:
            print(f"{name}: would start {WORKFLOW} ({why}). Dry run, not started.")
        else:
            _api(f"actions/workflows/{WORKFLOW}/dispatches", "POST", {"ref": "main"})
            print(f"{name}: started {WORKFLOW} ({why}).")
    try:                                          # the pre-tip loop (fix H20)
        lruns = _api(f"actions/workflows/{LOOP_WORKFLOW}/runs?per_page=10")["workflow_runs"]
        # the board's own games, as the loop reads them (feed_tips), not every D-I game on ESPN: an
        # off-board 11 AM college game started an idle loop at 8 AM ET on Dec 15 (fix H25)
        start, why = loop_decide(lruns, feed_tips(), now)
        if not start:
            print(f"Pre-tip loop: nothing to do ({why}).")
        elif dry:
            print(f"Pre-tip loop: would start {LOOP_WORKFLOW} ({why}). Dry run, not started.")
        else:
            _api(f"actions/workflows/{LOOP_WORKFLOW}/dispatches", "POST", {"ref": "main"})
            print(f"Pre-tip loop: started {LOOP_WORKFLOW} ({why}).")
    except Exception as e:                        # never stops the Watchdog
        print(f"Pre-tip loop: could not be checked ({str(e)[:120]}).")
    since = previous_check(now)
    try:
        cov = json.loads(COVERAGE.read_text()) if COVERAGE.exists() else None
        alerts = coverage_alerts(cov, since, now)
    except Exception as e:                        # the check must never stop the Watchdog
        alerts = []
        print(f"Prop coverage: could not be checked ({str(e)[:120]}).")
    try:                                          # F34, Jan 2, 2027
        blank = no_close_alerts(since, now)
        alerts += blank
        if not blank:
            print("Graded with no closing price: none new.")
    except Exception as e:
        print(f"Graded with no closing price: could not be checked ({str(e)[:120]}).")
    stuck = failing_alerts(since, now)            # Dec 22, 2026
    alerts += stuck
    if not stuck:
        print("Keeps failing: no new problems.")
    try:                                          # second review F17, F31
        quiet = quiet_alerts(since, now)
        alerts += quiet
        if not quiet:
            print("Stopped or unpublished: no new problems.")
    except Exception as e:
        print(f"Stopped or unpublished: could not be checked ({str(e)[:120]}).")
    for a in alerts:
        print(f"ALERT {a}")
    if alerts and os.environ.get("ALERT_FILE"):
        with open(os.environ["ALERT_FILE"], "a") as f:
            f.write("".join(a + "\n" for a in alerts))
    print(f"sleep={next_sleep(now, tips)}")
    return 0


def feed_tips(names=("nba.json", "cbb.json")) -> list[datetime]:
    """Tip times (UTC) of every game in the built board feeds (docs/feed/nba.json and cbb.json): the
    games the pre-tip loop works on. No network. A feed that can't be read adds nothing."""
    root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "docs", "feed")
    out = []
    for name in names:
        try:
            with open(os.path.join(root, name)) as f:
                games = json.load(f).get("games", [])
        except (OSError, ValueError, AttributeError):
            continue
        for g in games:
            try:
                out.append(datetime.fromisoformat(g["tip"]).astimezone(UTC))
            except (KeyError, TypeError, ValueError):
                continue
    return sorted(set(out))


def loop_due(now: datetime | None = None, until: datetime | None = None, hours: float = 3.5) -> bool:
    """For the pre-tip loop (pretip.yml): is any NBA or college game in the built feeds tipping
    after `now` and within `hours` of `until` (default `now`)? No network."""
    now = now or datetime.now(UTC)
    until = until or now
    return any(now < tip <= until + timedelta(hours=hours) for tip in feed_tips())

if __name__ == "__main__":
    if sys.argv[1:2] == ["--loop-stop"]:
        # pretip.yml (fix H25): the epoch second this loop stops, 11:30 PM ET or its cap, whichever is first
        now = datetime.now(UTC)
        print(int(min(now + LOOP_CAP, loop_stop(now)).timestamp()))
        sys.exit(0)
    if sys.argv[1:2] == ["--loop-due"]:
        # pretip.yml: `--loop-due [UNTIL_EPOCH]`, exit 0 if a game tips within 3.5 h of now (or of UNTIL)
        u = datetime.fromtimestamp(int(sys.argv[2]), UTC) if len(sys.argv) > 2 else None
        sys.exit(0 if loop_due(until=u) else 1)
    sys.exit(main())
