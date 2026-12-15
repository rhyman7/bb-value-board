"""Second line of defence for NBA prop lines, run from the pre-tip loop every 30 minutes.

If a game tips within the next three hours and today's player log has no prop line for it, the
board build has not read props for that game (it reads them on any build inside the six hours
before tip, oddsapi.props.due). This starts one build, unless a build is queued or running or one
was created in the last 2.5 hours (so a game the books post no props for cannot start build after
build). It never edits files or commits. See scripts/watchdog.py for why this exists.

Needs GH_TOKEN (actions: write) and GITHUB_REPOSITORY. `--dry-run` starts nothing.
"""
from __future__ import annotations

import csv
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

import watchdog as W

ROOT = Path(__file__).resolve().parents[1]
FEED = ROOT / "docs/feed/nba.json"
LOG = ROOT / "docs/players/nba_log.csv"
LINES = ("line_points", "line_rebounds", "line_assists", "line_threes")
SOON = timedelta(hours=3)
COOLDOWN = timedelta(hours=2, minutes=30)


def missing(games: list[dict], logged: set[str], now: datetime) -> list[str]:
    """Ids of games tipping within SOON of `now` that have no prop line in today's log."""
    out = []
    for g in games:
        try:
            tip = datetime.fromisoformat(g["tip"])
        except (KeyError, TypeError, ValueError):
            continue
        if timedelta(0) < tip - now <= SOON and str(g["id"]) not in logged:
            out.append(str(g["id"]))
    return out


def logged_games(path: Path, day: str) -> set[str]:
    """Game ids with at least one prop line logged on `day`."""
    out = set()
    if not path.exists():
        return out
    with path.open(newline="") as f:
        for r in csv.DictReader(f):
            if r.get("date") == day and any((r.get(c) or "").strip() not in ("", "nan") for c in LINES):
                out.add(str(r.get("game_id")))
    return out


def gated_noop(run: dict) -> bool:
    """A finished timed (cron) run whose gate said no build was due: its update job was skipped, so it
    built nothing. Until Dec 14, 2026 such runs counted as builds and held the backstop off for 2.5
    hours (fix H25, review finding bb F-13). Reads the run's jobs; if they can't be read, it counts."""
    if run.get("event") != "schedule" or run.get("status") != "completed":
        return False
    try:
        jobs = W._api(f"actions/runs/{run['id']}/jobs")["jobs"]
    except Exception:
        return False
    upd = [j for j in jobs if j.get("name") == "update"]
    return bool(upd) and all(j.get("conclusion") == "skipped" for j in upd)


def decide(runs: list[dict], now: datetime, noop=lambda r: False) -> tuple[bool, str]:
    runs = [r for r in runs if not noop(r)]
    if any(r.get("status") in W.BUSY for r in runs):
        return False, "a build is already queued or running"
    recent = [W._t(r["created_at"]) for r in runs if now - W._t(r["created_at"]) < COOLDOWN]
    if recent:
        return False, f"a build was created at {max(recent):%H:%M} UTC, inside the 2.5-hour wait"
    return True, "no build in the last 2.5 hours"


def main() -> int:
    dry = "--dry-run" in sys.argv[1:]
    now = datetime.now(W.UTC)
    day = now.astimezone(W.ET).date().isoformat()
    try:
        games = [g for g in json.loads(FEED.read_text())["games"] if g.get("date") == day]
    except Exception as e:
        print(f"Props backstop: feed not readable ({e!r}); nothing started.")
        return 0
    need = missing(games, logged_games(LOG, day), now)
    if not need:
        print("Props backstop: nothing to do (every game tipping in the next 3 hours has prop lines, or none tips).")
        return 0
    start, why = decide(W._api(f"actions/workflows/{W.WORKFLOW}/runs?per_page=15")["workflow_runs"], now, gated_noop)
    if not start:
        print(f"Props backstop: {len(need)} game(s) without prop lines; not starting a build ({why}).")
    elif dry:
        print(f"Props backstop: would start {W.WORKFLOW} for {len(need)} game(s) ({why}). Dry run.")
    else:
        W._api(f"actions/workflows/{W.WORKFLOW}/dispatches", "POST", {"ref": "main"})
        print(f"Props backstop: started {W.WORKFLOW}; {len(need)} game(s) tip within 3 hours with no prop lines ({why}).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
