"""Who is out tonight: ESPN's injury list, with the NBA's official injury report as the fallback.

The build keys players listed Out or Doubtful by ESPN athlete id. Until Dec 2, 2026 a failed read of
ESPN's endpoint was treated as nobody out, with no line in the log. Now (Ryan, Dec 2, 2026):
  1. ESPN is tried three times.
  2. If it still can't be read, the NBA's official injury report is read through the `nbainjuries`
     package (it parses the league's PDF; needs Java). Its players are named "Last, First", so names
     are matched to athlete ids from this season's and last season's player box scores.
  3. If neither can be read the caller gets None, as before, and the log says so.

The official report only covers teams with a game in the next day or so, which is what tonight's
numbers need. Players it lists as on G League assignment or two-way are left out, as ESPN's list
leaves them out. Probe: experiments/nba_injury_source_probe.py (Dec 2, 2026: every Out or Doubtful
injury on the official report matched an ESPN player by name, 58 of 58).
"""
from __future__ import annotations

import json
import re
import time
import unicodedata
import urllib.request
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from . import availability

ESPN_INJURIES = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/injuries"
ET = ZoneInfo("America/New_York")
OUT_LIKE = ("out", "doubtful")
SUFFIX = {"jr", "sr", "ii", "iii", "iv", "v"}
ESPN_TRIES, ESPN_WAIT = 3, 5


def _json(url):
    req = urllib.request.Request(url, headers={"User-Agent": "bb-value-board"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.load(r)


def norm(name) -> str:
    """'Last, First' or 'First Last' -> 'first last'; accents, punctuation and suffixes dropped."""
    s = unicodedata.normalize("NFKD", str(name)).encode("ascii", "ignore").decode()
    if "," in s:
        last, first = s.split(",", 1)
        s = f"{first} {last}"
    return " ".join(t for t in re.sub(r"[^a-z ]", "", s.lower().replace("-", " ")).split() if t not in SUFFIX)


def parse_espn(js: dict) -> dict:
    out = {}
    for team in js.get("injuries", []):
        for it in team.get("injuries", []):
            st = (it.get("status") or "").lower()
            aid = availability.espn_athlete_id(it.get("athlete") or {})
            if aid and st in OUT_LIKE:
                out[int(aid)] = st
    return out


def parse_espn_returns(js: dict) -> dict:
    """{athlete_id: date} ESPN expects each Out or Doubtful player back (details.returnDate); players
    with no date are left out."""
    out = {}
    for team in js.get("injuries", []):
        for it in team.get("injuries", []):
            st = (it.get("status") or "").lower()
            aid = availability.espn_athlete_id(it.get("athlete") or {})
            raw = str(((it.get("details") or {}).get("returnDate")) or "")[:10]
            if not (aid and st in OUT_LIKE and raw):
                continue
            try:
                out[int(aid)] = datetime.strptime(raw, "%Y-%m-%d").date()
            except ValueError:
                pass
    return out


# The return dates of the last list read() returned: {} when it came from the official report,
# which has none. pipeline.injury_returns() hands them to the build.
LAST_RETURNS: dict = {}


def out_for_day(inj: dict | None, returns: dict | None, game_day, today) -> dict | None:
    """Who counts as out for a game on `game_day` (Dec 3, 2026; Ryan's choice B). Tonight's games:
    everyone on the list. A later day: a player ESPN expects back on or before that day is left
    off, so one night's rest does not carry to the next game; a player with no return date stays
    out. Before this the whole list was applied to every game for three days."""
    if inj is None:
        return None
    if game_day <= today:
        return dict(inj)
    returns = returns or {}
    return {a: s for a, s in inj.items() if returns.get(a) is None or returns[a] > game_day}


ESPN_SUMMARY = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/summary?event={}"


def parse_starters(js: dict) -> set:
    """Athlete ids flagged `starter` in ESPN's game summary (boxscore.players[].statistics[0]
    .athletes[]). Empty unless both teams show exactly five: a lineup that is not posted yet, or
    half posted, is no evidence."""
    teams = []
    for t in ((js.get("boxscore") or {}).get("players") or []):
        ath = ((t.get("statistics") or [{}])[0] or {}).get("athletes") or []
        five = {int(a["athlete"]["id"]) for a in ath if a.get("starter") and (a.get("athlete") or {}).get("id")}
        teams.append(five)
    if len(teams) != 2 or any(len(f) != 5 for f in teams):
        return set()
    return teams[0] | teams[1]


def starters(game_id, fetch=None) -> set:
    """The posted starting ten for one game; empty when not posted or the page can't be read."""
    try:
        return parse_starters((fetch or _json)(ESPN_SUMMARY.format(game_id)))
    except Exception as e:  # noqa: BLE001
        print(f"starting lineup not read for {game_id}: {e!r}")
        return set()


def espn(tries: int = ESPN_TRIES, wait: float = ESPN_WAIT, fetch=None, sleep=time.sleep):
    """{athlete_id: status} for players ESPN lists Out or Doubtful; None if it can't be read."""
    global LAST_RETURNS
    for i in range(1, tries + 1):
        try:
            js = (fetch or _json)(ESPN_INJURIES)
            LAST_RETURNS = parse_espn_returns(js)
            return parse_espn(js)
        except Exception as e:  # noqa: BLE001
            print(f"ESPN injury list not read, try {i} of {tries}: {e!r}")
            if i < tries:
                sleep(wait)
    return None


def report_times(now: datetime) -> list:
    """Report times to try, newest first: every 15 minutes back 3 hours, then each half hour back a day."""
    base = now.replace(second=0, microsecond=0, minute=(now.minute // 15) * 15, tzinfo=None)
    ts = [base - timedelta(minutes=15 * i) for i in range(12)]
    half = base.replace(minute=30) if base.minute >= 30 else (base - timedelta(hours=1)).replace(minute=30)
    ts += [half - timedelta(hours=i) for i in range(24)]
    return list(dict.fromkeys(ts))


def official_rows(now: datetime | None = None, max_tries: int = 12) -> list | None:
    """The latest official report as rows (dicts); None if the package or the report can't be had."""
    try:
        from nbainjuries import injury
    except Exception as e:  # noqa: BLE001
        print(f"official injury report not available (nbainjuries: {e!r})")
        return None
    now = now or datetime.now(ET)
    last = None
    for t in report_times(now)[:max_tries]:
        try:
            return injury.get_reportdata(t, return_df=True).to_dict("records")
        except Exception as e:  # noqa: BLE001
            last = e
    print(f"official injury report not read ({last!r})")
    return None


def ids_by_name(season: int) -> dict:
    """Normalised player name -> athlete id, from this season's and last season's box scores. Names two
    players share are left out."""
    seen = {}
    for s in (season - 1, season):
        try:
            pb = availability.player_box(s)
        except Exception:  # noqa: BLE001
            continue
        for aid, name in zip(pb.athlete_id, pb.athlete_display_name):
            seen.setdefault(norm(name), set()).add(int(aid))
    return {n: next(iter(a)) for n, a in seen.items() if len(a) == 1}


def from_official(rows: list, names: dict) -> tuple[dict, dict]:
    """({athlete_id: status}, counts) from official-report rows. Out and Doubtful only; G League
    assignments and two-way players left out, as on ESPN's list."""
    def col(r, key):
        return next((v for k, v in r.items() if str(k).strip().lower() == key), None)
    out, n = {}, {"listed": 0, "g_league": 0, "matched": 0, "unmatched": []}
    for r in rows:
        name, st, why = col(r, "player name"), str(col(r, "current status") or "").strip().lower(), str(col(r, "reason") or "")
        if not name or str(name).strip().lower() in ("nan", "none", "") or st not in OUT_LIKE:
            continue
        if why.lower().startswith("g league"):
            n["g_league"] += 1
            continue
        n["listed"] += 1
        aid = names.get(norm(name))
        if aid is None:
            n["unmatched"].append(str(name))
        else:
            out[aid] = st
            n["matched"] += 1
    return out, n


def official(season: int, now: datetime | None = None, rows: list | None = None):
    """{athlete_id: status} from the official report, or None if it can't be read or holds nobody."""
    rows = official_rows(now) if rows is None else rows
    if not rows:
        return None
    out, n = from_official(rows, ids_by_name(season))
    print(f"official injury report: {n['listed']} out or doubtful, {n['matched']} matched to a player id"
          + (f", not matched: {', '.join(n['unmatched'][:8])}" if n["unmatched"] else "") + f"; {n['g_league']} G League rows left out")
    return out or None


def read(season: int | None = None):
    """(injuries, source). ESPN first; the official report if ESPN can't be read and the season is
    given. source is 'espn', 'nba official report' or None."""
    inj = espn()
    if inj:
        return inj, "espn"
    if season is not None:      # not read, or read with nobody on it (in season that is a failed read too)
        print("ESPN injury list " + ("came back empty" if inj is not None else "could not be read") + ": trying the NBA's official injury report")
        alt = official(season)
        if alt is not None:
            global LAST_RETURNS
            LAST_RETURNS = {}                    # the official report has no return dates
            return alt, "nba official report"
    if inj is not None:
        return inj, "espn"
    print("NO INJURY LIST READ: full rosters assumed for tonight's numbers")
    return None, None
