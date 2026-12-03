"""Start the NBA and college board update when GitHub's own schedule is late or skips it.

Why: the update is scheduled for 16:07 and 22:07 UTC (about 11 AM and 5 PM New York time), but
GitHub starts timed runs whenever it gets to them. From Nov 19 to Nov 29, 2026 they started 5 to 7
hours late; from Nov 30 to Dec 2 they started 13 to 22 hours late, so no board was built in the
evening and no prop lines were read (the pull needs a run shortly before tip). Found Dec 2, 2026.

What it does: for each of the two daily slots, from 20 minutes after the slot until 4 hours after
it, if no "Update NBA and college boards" run has been created since an hour before the slot and
none is queued or running, it starts one (workflow_dispatch, no inputs: the plain daily build).
It never edits files or commits, and starts nothing else.

Needs GH_TOKEN (the Action's own token, with actions: write) and GITHUB_REPOSITORY. Prints what it
did, then a last line `sleep=<seconds>` for the workflow's chaining job (.github/workflows/watchdog.yml).
`--dry-run` prints what it would start and starts nothing.
"""
from __future__ import annotations

import json
import os
import sys
import urllib.request
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

UTC = timezone.utc
ET = ZoneInfo("America/New_York")
WORKFLOW = "update-nba.yml"
SLOTS = ((16, 7), (22, 7))            # UTC, the two crons in update-nba.yml
GRACE = timedelta(minutes=20)         # give GitHub's own start this long before stepping in
OPEN_FOR = timedelta(hours=4)         # past this the slot is left alone (the next one is near, or the night is over)
EARLY = timedelta(hours=1)            # a run created up to an hour before the slot counts for it
SEASON_MONTHS = (10, 11, 12, 1, 2, 3, 4, 5, 6)   # the months in the update's own cron
MIN_SLEEP, MAX_SLEEP = 10 * 60, 5 * 3600
BUSY = ("queued", "in_progress", "waiting", "pending", "requested")


def _t(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def slots_near(now: datetime) -> list[datetime]:
    """The slot times (UTC) of yesterday, today and tomorrow, in order."""
    out = []
    for d in (-1, 0, 1):
        day = (now + timedelta(days=d)).date()
        out += [datetime(day.year, day.month, day.day, h, m, tzinfo=UTC) for h, m in SLOTS]
    return sorted(out)


def open_slot(now: datetime) -> datetime | None:
    """The slot being watched right now, if any."""
    if now.month not in SEASON_MONTHS:
        return None
    for s in slots_near(now):
        if s + GRACE <= now < s + OPEN_FOR:
            return s
    return None


def decide(runs: list[dict], slot: datetime) -> tuple[bool, str]:
    """(start a run?, why) from the workflow's recent runs."""
    if any(r.get("status") in BUSY for r in runs):
        return False, "a run is already queued or running"
    done = [r for r in runs if _t(r["created_at"]) >= slot - EARLY]
    if done:
        last = max(_t(r["created_at"]) for r in done)
        return False, f"a run was created at {last:%H:%M} UTC"
    return True, f"no run since {slot - EARLY:%H:%M} UTC"


def next_sleep(now: datetime) -> int:
    """Seconds until the next check: 20 minutes into the next slot, or sooner while one is open."""
    if open_slot(now) is not None:
        return 30 * 60                                     # look again while the slot is open
    nxt = [s + GRACE for s in slots_near(now) if s + GRACE > now]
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


def main() -> int:
    dry = "--dry-run" in sys.argv[1:]
    now = datetime.now(UTC)
    print(f"Watchdog check at {now:%Y-%m-%d %H:%M} UTC ({now.astimezone(ET):%a %-I:%M %p} ET)")
    slot = open_slot(now)
    if slot is None:
        print("Board update: not due (checked from 20 minutes to 4 hours after 16:07 and 22:07 UTC).")
    else:
        runs = _api(f"actions/workflows/{WORKFLOW}/runs?per_page=15")["workflow_runs"]
        start, why = decide(runs, slot)
        name = f"Board update, {slot:%H:%M} UTC slot"
        if not start:
            print(f"{name}: nothing to do ({why}).")
        elif dry:
            print(f"{name}: would start {WORKFLOW} ({why}). Dry run, not started.")
        else:
            _api(f"actions/workflows/{WORKFLOW}/dispatches", "POST", {"ref": "main"})
            print(f"{name}: started {WORKFLOW} ({why}).")
    print(f"sleep={next_sleep(now)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
