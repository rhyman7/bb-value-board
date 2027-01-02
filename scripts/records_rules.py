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
    ("docs/lines/*.csv", "csv", None),                    # closes, sharp, soft, pre-tip, lines, Circa, credits, and the stored grades (F34)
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


def _dec(p: float) -> float:
    return p / 100 if p > 0 else 100 / -p


def _latest(rows: list[dict], key, path: str, out: list[str]) -> dict:
    """The newest grade of each bet. A bet has a second row only when its grade came out differently."""
    by: dict = {}
    for r in rows:
        k, old = key(r), by.get(key(r))
        if old and {**old, "graded_at": ""} == {**r, "graded_at": ""}:
            out.append(f"{path}: the same grade stored twice {k}")
        by[k] = r
    return by


def _fits(r: dict, margin: float) -> bool:
    """W/L/P from the winning margin of the bet, and units from its price."""
    want = "P" if margin == 0 else "W" if margin > 0 else "L"
    return r["result"] == want and abs(float(r["units"]) - {"W": _dec(float(r["price"])), "L": -1.0, "P": 0.0}[want]) < 0.00011


PROP_RESULTS, SHARP_RESULTS = "docs/lines/nba_prop_results.csv", "docs/lines/nba_sharp_results.csv"
_prop_key = lambda r: "|".join((r["date"], r["game_id"], str(int(float(r["athlete_id"]))), r["stat"], r["side"]))


def prop_results(t) -> list[str]:
    """Stored NBA prop grades (nbamodel/gradelog.py, F34): each fits a logged pick, its stat and its price."""
    picks = {_prop_key(r): r for r in t.rows("docs/lines/nba_prop_picks.csv")}
    out: list[str] = []
    for k, r in _latest(t.rows(PROP_RESULTS), _prop_key, PROP_RESULTS, out).items():
        p = picks.get(k)
        if p is None or float(p["line"]) != float(r["line"]) or float(p["price"]) != float(r["price"]):
            out.append(f"{PROP_RESULTS}: result with no such pick {k} {r['line']} at {r['price']}")
        elif not _fits(r, (1 if r["side"] == "over" else -1) * (float(r["actual"]) - float(r["line"]))):
            out.append(f"{PROP_RESULTS}: grade doesn't fit the pick {k} {r['line']} (stat {r['actual']}, {r['result']}, {r['units']} units)")
    return out


def sharp_results(t) -> list[str]:
    """Stored sharp-price grades (F34): each fits a logged flag, the final margin and its price."""
    fkey = lambda r: (r["fetched_at"], r["game_id"], r["side"], float(r["spread"]), float(r["price"]), r["book"])
    flags = {fkey(r) for r in t.rows("docs/lines/nba_sharp.csv")}
    out: list[str] = []
    for k, r in _latest(t.rows(SHARP_RESULTS), lambda r: f"{r['record']}|{r['game_id']}", SHARP_RESULTS, out).items():
        if r["record"] not in ("first", "mine") or fkey(r) not in flags:
            out.append(f"{SHARP_RESULTS}: result with no such flag {k}")
        elif not _fits(r, (1 if r["side"] == "home" else -1) * float(r["margin"]) + float(r["spread"])):
            out.append(f"{SHARP_RESULTS}: grade doesn't fit the flag {k} (home margin {r['margin']}, {r['result']}, {r['units']} units)")
    return out


CHECKS = [("NBA prop picks and closes", prop_picks), ("NBA prop grades", prop_results), ("NBA sharp-price grades", sharp_results),
          ("Past nights", nights)]


# ---- flags: right, but incomplete (Outstanding tracker F34, Jan 2, 2027) ----------------------------
# A flag is (time graded, text): a warning in the run that adds it, and one phone alert from the Watchdog.
# It never stops a push. A close row whose Pinnacle price is blank is not flagged: Pinnacle posts no line
# for about half the props.

FLAG_FROM = "2027-01-01"      # older nights were stored in one go on the first run, gaps of early December included


def _flag(rows: list[dict], what: str) -> list[tuple[str, str]]:
    by: dict = {}
    for at, name in rows:
        by.setdefault(at, []).append(name)
    return [(at, f"{len(x)} {what}, e.g. {x[0]}") for at, x in sorted(by.items())]


def props_no_close(t) -> list[tuple[str, str]]:
    have = {_prop_key(r) for r in t.rows("docs/lines/nba_prop_closes.csv")}
    last = _latest(t.rows(PROP_RESULTS), _prop_key, PROP_RESULTS, [])
    return _flag([(r["graded_at"], k) for k, r in last.items() if r["date"] >= FLAG_FROM and k not in have], "graded with no closing price")


def sharp_no_close(t) -> list[tuple[str, str]]:
    last = _latest(t.rows(SHARP_RESULTS), lambda r: f"{r['record']}|{r['game_id']}", SHARP_RESULTS, [])
    return _flag([(r["graded_at"], f"{r['team']} {r['fetched_at'][:10]}") for k, r in last.items()
                  if r["record"] == "first" and r["fetched_at"] >= FLAG_FROM and not r["clv_pin"]], "graded with no Pinnacle close")


FLAGS = [("NBA prop picks", props_no_close), ("NBA sharp-price spreads", sharp_no_close)]
