"""Record-only log of Circa Sports and Pinnacle game lines, NBA and college basketball (Ryan,
Nov 30, 2026: "add Circa for everything").

    python -m oddsapi.circa_log

Why: Circa is a second sharp book to compare with Pinnacle, whose Odds API odds come from
Pinnacle's public website and may be delayed. The Nov 30 probe (rhyman7/fb-value-board
experiments/out/circa_probe/summary.json) found Circa prices about as many NBA games as Pinnacle
and more college basketball games, posts no player props in the feed, and has no history there,
so the comparison has to be logged forward. Football logs Circa the same way
(fb-value-board market.LOG_ONLY).

One call per league with both books named (h2h, spreads, totals; one region): at most 3 credits a
league, 6 a run. Rows are appended to docs/lines/circa/<league>_<YYYY-MM>.csv only when a book's
line or price changed since its last stored row for that game, market and side. Nothing on the
boards reads these files.
"""
from __future__ import annotations

import csv
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIR = ROOT / "docs" / "lines" / "circa"
BOOKS = ["circasports", "pinnacle"]
MARKETS = "h2h,spreads,totals"
COLS = ["snapshot", "league", "event_id", "commence", "home", "away", "book", "market", "side", "line", "price", "updated"]


def flatten(events: list[dict], league: str, snapshot: str) -> list[dict]:
    """One row per book, market and side. side: home / away for h2h and spreads, over / under for
    totals; line is the side's own point (home spread as listed, so negative = home favored)."""
    rows = []
    for e in events:
        for bk in e.get("bookmakers", []):
            for m in bk.get("markets", []):
                for o in m.get("outcomes", []):
                    nm = o.get("name")
                    side = ("home" if nm == e.get("home_team") else "away" if nm == e.get("away_team")
                            else str(nm).lower())
                    rows.append({"snapshot": snapshot, "league": league, "event_id": e.get("id"),
                                 "commence": e.get("commence_time"), "home": e.get("home_team"),
                                 "away": e.get("away_team"), "book": bk.get("key"), "market": m.get("key"),
                                 "side": side, "line": o.get("point"), "price": o.get("price"),
                                 "updated": m.get("last_update") or bk.get("last_update")})
    return rows


def _key(r: dict) -> tuple:
    return (str(r["event_id"]), r["book"], r["market"], r["side"])


def _same(a, b) -> bool:
    try:
        return float(a) == float(b)
    except (TypeError, ValueError):
        return (a in (None, "") and b in (None, "")) or str(a) == str(b)


def store(rows: list[dict], league: str, root: Path = DIR, now: datetime | None = None) -> int:
    """Append the rows whose line or price differs from the last stored row with the same key
    (this month's and last month's files are read). Returns the rows appended."""
    if not rows:
        return 0
    now = now or datetime.now(timezone.utc)
    root.mkdir(parents=True, exist_ok=True)
    last: dict = {}
    for f in sorted(root.glob(f"{league}_????-??.csv"))[-2:]:
        with f.open(newline="") as fh:
            for r in csv.DictReader(fh):
                last[_key(r)] = (r["line"], r["price"])
    new = [r for r in rows if not (_key(r) in last and _same(last[_key(r)][0], r["line"]) and _same(last[_key(r)][1], r["price"]))]
    if not new:
        return 0
    path = root / f"{league}_{now:%Y-%m}.csv"
    head = not path.exists()
    with path.open("a", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=COLS)
        if head:
            w.writeheader()
        w.writerows({c: ("" if r.get(c) is None else r.get(c)) for c in COLS} for r in new)
    return len(new)


def run() -> dict:
    from . import client
    now = datetime.now(timezone.utc)
    snap = now.strftime("%Y-%m-%d %H:%M")
    out = {}
    for league, sport in client.SPORTS.items():
        try:
            js, _ = client.get(f"/sports/{sport}/odds", bookmakers=",".join(BOOKS), markets=MARKETS,
                               oddsFormat="american", dateFormat="iso")
            out[league] = store(flatten(js, league, snap), league, now=now)
        except Exception as e:                    # a failed log never stops the board
            print(f"  circa log {league} failed: {e!r}")
            out[league] = None
    print(f"circa log: {out}")
    return out


if __name__ == "__main__":
    run()
