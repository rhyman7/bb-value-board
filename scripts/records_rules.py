"""What scripts/records_check.py checks in this repo (basketball boards). A new append-only log gets a
line in RECORDS in the same pull request, and a line in CHECKS if it is graded."""
from __future__ import annotations

import datetime as dt
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
LATE = dt.timedelta(hours=3)          # a run that started before a tip, or before midnight, may push this long after


def _night_over(row: dict, now: dt.datetime) -> bool:
    """The night's logs are rewritten by later runs the same day; the day after, they are final."""
    return row.get("date", "") < (now.astimezone(ET) - LATE).date().isoformat()


def _nights(d: dict, now: dt.datetime) -> dict:
    """Past nights: a game's frozen numbers once it has tipped, and its grade once given."""
    grade = ("final", "su", "ats", "ou", "err")
    out = {}
    for gid, g in (d.get("games") or {}).items():
        if g.get("tip") and dt.datetime.fromisoformat(g["tip"]) + LATE < now:
            out[f"game {gid}"] = {k: v for k, v in g.items() if k not in grade}
        if g.get("final"):
            out[f"grade {gid}"] = {k: g.get(k) for k in grade}
    return out


# (glob, kind, rule). rule None: no row may ever change. Otherwise it says which rows are final.
RECORDS = [
    ("docs/lines/nba_prop_picks.csv", "csv", _night_over),
    ("docs/lines/nba_kotc.csv", "csv", _night_over),
    ("docs/players/*_log.csv", "csv", _night_over),
    ("docs/lines/*.csv", "csv", None),                    # closes, sharp, soft, pre-tip, lines, Circa, credits
    ("docs/archive/*/20??-??-??.json", "json", _nights),
    ("data/corrections/*.json", "json", lambda d, now: d),
]


def prop_picks(t) -> list[str]:
    """One pick per night, game, player, stat and side; and every close belongs to a pick."""
    picks, closes = "docs/lines/nba_prop_picks.csv", "docs/lines/nba_prop_closes.csv"
    key = lambda r: "|".join((r["date"], r["game_id"], str(int(float(r["athlete_id"]))), r["stat"], r["side"]))
    out, seen = [], set()
    for r in t.rows(picks):
        k = key(r)
        if k in seen:
            out.append(f"{picks}: duplicate pick {k}")
        seen.add(k)
    done = set()
    for r in t.rows(closes):
        k = key(r)
        if k in done:
            out.append(f"{closes}: duplicate close {k}")
        done.add(k)
        if k not in seen:
            out.append(f"{closes}: close with no pick {k}")
    return out


def _sign(x) -> int:
    return (x > 0) - (x < 0)


def nights(t) -> list[str]:
    """Past nights: each grade follows from the final score, the frozen model number and the line."""
    out = []
    for f in t.match("docs/archive/*/20??-??-??.json"):
        for gid, g in (t.json(f).get("games") or {}).items():
            fin = g.get("final")
            if not fin:
                continue
            m, sp = fin["home"] - fin["away"], g.get("mkt_spread")
            mod = g.get("margin")
            su = None if m == 0 or mod is None else "W" if _sign(m) == _sign(mod) else "L"
            ats = None
            if sp is not None and mod is not None and mod != sp:
                s = _sign(m - sp) * _sign(mod - sp)
                ats = "W" if s > 0 else "L" if s < 0 else "P"
            if g.get("su") != su or g.get("ats") != ats:
                out.append(f"{f}: grade doesn't fit the score, game {gid} ({fin['away']}-{fin['home']}, su {g.get('su')}, ats {g.get('ats')})")
    return out


CHECKS = [("NBA prop picks and closes", prop_picks), ("Past nights", nights)]
