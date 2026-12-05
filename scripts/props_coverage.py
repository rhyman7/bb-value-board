"""NBA prop coverage for the status page and the Watchdog (fix C3, Dec 4, 2026).

    python scripts/props_coverage.py          # write docs/nba/props_coverage.json
    python scripts/props_coverage.py --print  # also print each game's state

For each NBA game on the feed (docs/feed/nba.json): how many players have prop lines in
docs/players/nba_log.csv, when the pre-tip loop last read lines for it (docs/lines/nba_props_reads.csv,
fix C4), the board's build time and the newest prop read. NBA keeps no closing prop prices until fix
B6, so every game's close is "not_kept". Reads files only, no Odds API calls. Run at the end of the
board update and by the pre-tip loop; a failure never stops them.

Rules (`judge`; the status page at rhyman7.github.io/status/ repeats them, change both together):
lines "ok" when any player has a line; "missing" once the game is 90 minutes from tip or later
without any (the props backstop should have started a build by then); else "pending".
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
    built = _t(feed.get("generatedAt"))
    if lines and built and (newest is None or built > newest):
        newest = built                    # the build read the lines it logged
    out = [{"id": str(g.get("id")), "date": g.get("date"), "label": f"{g.get('away')} at {g.get('home')}",
            "tip": _iso(_t(g.get("tip"))), "players_with_lines": lines.get(str(g.get("id")), 0),
            "pretip_read": _iso(reads.get(str(g.get("id"))))} for g in games]
    return {"written": _iso(datetime.now(UTC)), "rules": RULES, "board_built": _iso(built),
            "newest_price": _iso(newest), "close": "not_kept", "games": out}


def judge(game: dict, now: datetime) -> dict:
    tip = _t(game.get("tip"))
    if game.get("players_with_lines"):
        state = "ok"
    elif tip and tip - now <= timedelta(minutes=RULES["missing_minutes_before_tip"]):
        state = "missing"
    else:
        state = "pending"
    return {"lines": state, "close": "not_kept"}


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
