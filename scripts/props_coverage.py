"""NBA prop coverage for the status page and the Watchdog (fix C3, Dec 4, 2026).

    python scripts/props_coverage.py          # write docs/nba/props_coverage.json
    python scripts/props_coverage.py --print  # also print each game's state

For each NBA game on the feed (docs/feed/nba.json): how many players have prop lines in
docs/players/nba_log.csv, when the pre-tip loop last read lines for it (docs/lines/nba_props_reads.csv,
fix C4), the board's build time and the newest prop read, and (fix B6, Dec 5, 2026) how many of the
game's prop picks have a closing price in docs/lines/nba_prop_closes.csv and when it was read.
Reads files only, no Odds API calls. Run at the end of the
board update and by the pre-tip loop; a failure never stops them.

Rules (`judge`; the status page at rhyman7.github.io/status/ repeats them, change both together):
lines "ok" when any player has a line; "missing" once the game is 90 minutes from tip or later
without any (the props backstop should have started a build by then); else "pending". Close (fix
B6): "no_picks" for a game with no prop picks; "ok" when every pick has a close row; "partial" when
some do; before tip "pending"; after tip with none, "missed". The status page's "NBA props: closing
snapshot" row reads these fields (from rhyman7.github.io #53, open item A3, Dec 15, 2026).
"""
from __future__ import annotations

import csv
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "nba" / "props_coverage.json"
UTC = timezone.utc
LINES = ("line_points", "line_rebounds", "line_assists", "line_threes")
RULES = {"missing_minutes_before_tip": 90}


def _t(s) -> datetime | None:
    if not s:
        return None
    try:
        d = datetime.fromisoformat(str(s).strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return (d if d.tzinfo else d.replace(tzinfo=UTC)).astimezone(UTC)


def _iso(d):
    return d.strftime("%Y-%m-%dT%H:%M:%SZ") if d else None


def build(root: Path = ROOT) -> dict:
    try:
        feed = json.loads((root / "docs" / "feed" / "nba.json").read_text())
    except (OSError, ValueError):
        feed = {}
    games = feed.get("games") or []
    want = {str(g.get("id")) for g in games}
    lines: dict[str, int] = {}
    log = root / "docs" / "players" / "nba_log.csv"
    if log.exists():
        with log.open(newline="") as f:
            for r in csv.DictReader(f):
                gid = str(r.get("game_id"))
                if gid in want and any((r.get(c) or "").strip() for c in LINES):
                    lines[gid] = lines.get(gid, 0) + 1
    reads: dict[str, datetime] = {}
    newest = None
    rp = root / "docs" / "lines" / "nba_props_reads.csv"
    if rp.exists():
        with rp.open(newline="") as f:
            for r in csv.DictReader(f):
                t = _t(r.get("fetched_at"))
                gid = str(r.get("game_id"))
                if t and gid in want and (gid not in reads or t > reads[gid]):
                    reads[gid] = t
                if t and (newest is None or t > newest):
                    newest = t
    picks: dict[str, int] = {}
    pk = root / "docs" / "lines" / "nba_prop_picks.csv"
    keys = []
    if pk.exists():
        with pk.open(newline="") as f:
            for r in csv.DictReader(f):
                gid = str(r.get("game_id"))
                if gid in want:
                    picks[gid] = picks.get(gid, 0) + 1
                    keys.append((gid, _pick_key(r)))
    closed_at: dict[str, datetime] = {}
    done = set()
    cp = root / "docs" / "lines" / "nba_prop_closes.csv"
    if cp.exists():
        with cp.open(newline="") as f:
            for r in csv.DictReader(f):
                gid = str(r.get("game_id"))
                t = _t(r.get("closed_at"))
                if gid in want:
                    done.add(_pick_key(r))
                    if t and (gid not in closed_at or t > closed_at[gid]):
                        closed_at[gid] = t
    closed: dict[str, int] = {}
    for gid, k in keys:
        if k in done:
            closed[gid] = closed.get(gid, 0) + 1
    built = _t(feed.get("generatedAt"))
    if lines and built and (newest is None or built > newest):
        newest = built                    # the build read the lines it logged
    out = [{"id": str(g.get("id")), "date": g.get("date"), "label": f"{g.get('away')} at {g.get('home')}",
            "tip": _iso(_t(g.get("tip"))), "players_with_lines": lines.get(str(g.get("id")), 0),
            "pretip_read": _iso(reads.get(str(g.get("id")))),
            "picks": picks.get(str(g.get("id")), 0), "picks_closed": closed.get(str(g.get("id")), 0),
            "close_read": _iso(closed_at.get(str(g.get("id"))))} for g in games]
    return {"written": _iso(datetime.now(UTC)), "rules": RULES, "board_built": _iso(built),
            "newest_price": _iso(newest), "close": "kept", "games": out}


def _pick_key(r) -> tuple:
    try:
        line = float(r.get("line"))
    except (TypeError, ValueError):
        line = None
    return (r.get("date"), str(r.get("game_id")), str(r.get("athlete_id")), r.get("stat"), r.get("side"), line)


def judge(game: dict, now: datetime) -> dict:
    tip = _t(game.get("tip"))
    if game.get("players_with_lines"):
        state = "ok"
    elif tip and tip - now <= timedelta(minutes=RULES["missing_minutes_before_tip"]):
        state = "missing"
    else:
        state = "pending"
    n, c = game.get("picks", 0), game.get("picks_closed", 0)
    if not n:
        close = "no_picks"
    elif c >= n:
        close = "ok"
    elif c:
        close = "partial"
    elif tip and tip > now:
        close = "pending"
    else:
        close = "missed"
    return {"lines": state, "close": close}


def main() -> int:
    data = build()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(data, indent=1) + "\n")
    if "--print" in sys.argv[1:]:
        now = datetime.now(UTC)
        print(f"built {data['board_built']}, newest {data['newest_price']}")
        for g in data["games"]:
            print("  ", g["label"], g["tip"], g["players_with_lines"], judge(g, now))
    print(f"wrote {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
