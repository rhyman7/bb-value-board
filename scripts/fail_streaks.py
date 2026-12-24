"""Alerts for something that keeps failing (Dec 22, 2026; Project doc plan-silent-failure-alerts-2026-12-22).

The Watchdog of each board repo uses this file; it is the same in rhyman7/fb-value-board and
rhyman7/bb-value-board, so change both together. No network here: the Watchdogs read GitHub and the
published Prop Ladder file and pass the answers in.

  streak_alert   a workflow whose last two finished runs both failed, and nothing has worked since.
                 Replayed hourly on Dec 1-22, 2026: 4 pushes across both sports (3 more streaks
                 were over before the next check).
  prices_alert   Prop Ladder prices not read for over PRICES_LIMIT_H hours (a refused key, a spent
                 balance, a crash, or its refresh chain stopped).

Prop Ladder's own refresh is also a streak (REFRESH_RUNS_URL; second review F18, Dec 23, 2026): its Kalshi,
Pinnacle or Fixed step can fail while the main prices stay fresh, so prices_alert would not see it. Replayed
hourly on its 700 runs of Nov 28 - Dec 23, 2026: no push.

  stopped_alert  the other repo's Watchdog has had no run for over WATCHDOG_LIMIT_H (F17). October to February,
                 the months both are in season.
  live_alert     a board's live page is an older build than main, for over LIVE_LIMIT_H after the first build it
                 is missing (F31: 11 page publishes failed on Dec 9-11, 2026, and nothing said so).
  log_alert      a log that can't be filled in later has had nothing new for too long (F31).

Each is raised at the first check after it starts, then once more for each further 24 hours.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

BAD = ("failure", "timed_out", "startup_failure")     # a cancelled run was replaced in a queue: it says nothing
PRICES_LIMIT_H = 3
PRICES_URL = "https://rhyman7.github.io/prop-ladder/data.json"
ACTIVE = ("queued", "in_progress", "waiting", "pending", "requested")
WATCHDOG_LIMIT_H = 1.5     # it checks at least hourly
LIVE_LIMIT_H = 1
SEASON_GAP = timedelta(days=14)     # nothing for this long is the off-season, not a fault
REFRESH_RUNS_URL = "https://api.github.com/repos/rhyman7/prop-ladder/actions/workflows/refresh.yml/runs?per_page=30"


def _t(s) -> datetime:
    t = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def _due(began: datetime, since: datetime, now: datetime) -> bool:
    """A problem that began at `began`: raise at this check (the last one was at `since`)?"""
    if began > now:
        return False
    days = lambda t: int((t - began) / timedelta(hours=24)) if t >= began else -1
    return days(now) > days(since)


def streak_alert(name: str, runs: list[dict], since: datetime, now: datetime, noop=lambda r: False) -> str | None:
    """`runs`: the workflow's recent runs. `noop`: runs that did nothing, left out (asked only as far
    back as the streak goes)."""
    ended = lambda r: _t(r.get("updated_at") or r["created_at"])
    done = sorted((r for r in runs if r.get("status") == "completed" and r.get("conclusion") in BAD + ("success",)),
                  key=ended, reverse=True)
    bad = []
    for r in done:
        if noop(r):
            continue
        if r["conclusion"] == "success":
            break
        bad.append(r)
    if len(bad) < 2:
        return None
    if not _due(ended(bad[-2]), since, now):          # the second failure is when the streak began
        return None
    return (f"{name}: the last {len(bad)} runs failed, the first at {ended(bad[-1]):%a %b %-d %H:%M} UTC. "
            f"Latest: {bad[0].get('html_url', '')}").rstrip()


def prices_alert(data: dict, since: datetime, now: datetime, limit_h: float = PRICES_LIMIT_H) -> str | None:
    """`data`: Prop Ladder's docs/data.json. `sportOk` is when each sport's prices were last read."""
    ok = data.get("sportOk") or {"all": data["pulledAt"]}
    late = {s: _t(t) for s, t in ok.items() if now - _t(t) > timedelta(hours=limit_h)}
    if not late or not any(_due(t + timedelta(hours=limit_h), since, now) for t in late.values()):
        return None
    oldest = min(late.values())
    who = "" if len(late) == len(ok) else ", ".join(sorted(late)) + " "
    return (f"Prop Ladder: {who}prices not read since {oldest:%a %b %-d %H:%M} UTC ({(now - oldest).total_seconds() / 3600:.0f} h). "
            "The page is showing the last prices. Check the Refresh prices run, the ODDS_API_KEY secret and the credit balance.")


def stopped_alert(name: str, runs: list[dict], since: datetime, now: datetime, limit_h: float = WATCHDOG_LIMIT_H) -> str | None:
    """`runs`: a self-chaining workflow's recent runs. A healthy chain always has one queued or running."""
    if not runs or any(r.get("status") in ACTIVE for r in runs):
        return None
    last = max(_t(r.get("updated_at") or r["created_at"]) for r in runs)
    if now - last > SEASON_GAP or not _due(last + timedelta(hours=limit_h), since, now):
        return None
    return (f"{name} has stopped: no run since {last:%a %b %-d %H:%M} UTC ({(now - last).total_seconds() / 3600:.1f} h). "
            "Late builds and alerts there are not covered. Start it by hand: Actions, Watchdog, Run workflow.")


def built_at(s) -> datetime:
    """A feed's build time: ISO, or "2026-12-23 22:10 UTC"."""
    return _t(str(s).replace(" UTC", ""))


def live_alert(name: str, live: str, repo: str, commits: list, since: datetime, now: datetime,
               limit_h: float = LIVE_LIMIT_H) -> str | None:
    """`live`, `repo`: the build time in the published feed and in main's copy. `commits`: when main's copy was
    committed, from the live build on: the first is the live build's own, the second the first one missing."""
    if built_at(live) >= built_at(repo):
        return None
    c = sorted(_t(x) for x in commits if _t(x) >= built_at(live))
    missing = max(c[1] if len(c) > 1 else built_at(repo), built_at(live))
    if not _due(missing + timedelta(hours=limit_h), since, now):
        return None
    return (f"{name}: the live page is behind. It shows the {built_at(live):%a %b %-d %H:%M} UTC build; a newer one has been "
            f"waiting since {missing:%H:%M} UTC. Its prices are old. Re-run the last \"pages build and deployment\" in Actions.")


def log_alert(name: str, last, since: datetime, now: datetime, limit_h: float) -> str | None:
    """`last`: when the log last got a new row. Ask only when there are games it should be logging."""
    last = last if isinstance(last, datetime) else _t(last)
    if now - last > SEASON_GAP or not _due(last + timedelta(hours=limit_h), since, now):
        return None
    return (f"{name}: nothing new since {last:%a %b %-d %H:%M} UTC ({(now - last).total_seconds() / 3600:.0f} h). "
            "What it misses can't be filled in later.")
