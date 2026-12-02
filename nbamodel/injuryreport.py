"""Who is out tonight: ESPN's injury list, with the NBA's official injury report as the fallback.

The build keys players listed Out or Doubtful by ESPN athlete id. Until Dec 2, 2026 a failed read of
ESPN's endpoint was treated as nobody out, with no line in the log. Now (Ryan, Dec 2, 2026):
  1. ESPN is tried three times.
  2. If it still can't be read, the NBA's official injury report is read through the `nbainjuries`
     package (it parses the league's PDF; needs Java). Its players are named "Last, First", so names
     are matched to athlete ids from this season's and last season's player box scores.
  3. If neither can be read, the last list that was read is used again, if it was read within the
     last 24 hours (docs/nba/injuries_last.json, saved by each board build that reads a list; the
     pre-tip loop uses it but does not write it, so its commits never touch the file). It is wrong only for
     players whose status changed since.
  4. With no list that recent the caller gets None, as before (full rosters), and the log says so.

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
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from . import availability

ESPN_INJURIES = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/injuries"
ET = ZoneInfo("America/New_York")
OUT_LIKE = ("out", "doubtful")
SUFFIX = {"jr", "sr", "ii", "iii", "iv", "v"}
ESPN_TRIES, ESPN_WAIT = 3, 5
LAST = Path(__file__).resolve().parent.parent / "docs" / "nba" / "injuries_last.json"
SAVED = "saved list"
MAX_SAVED_HOURS = 24        # an older saved list is not used
AS_OF = None                # when the list read() last returned was read (UTC, ISO); differs from now only for a saved list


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


def espn(tries: int = ESPN_TRIES, wait: float = ESPN_WAIT, fetch=None, sleep=time.sleep):
    """{athlete_id: status} for players ESPN lists Out or Doubtful; None if it can't be read."""
    for i in range(1, tries + 1):
        try:
            return parse_espn((fetch or _json)(ESPN_INJURIES))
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


def save(inj: dict, source: str, now: datetime | None = None) -> None:
    """Keep the list just read, for a later run that can read neither source."""
    now = now or datetime.now(timezone.utc)
    players = {str(k): v for k, v in sorted(inj.items())}
    try:
        LAST.parent.mkdir(parents=True, exist_ok=True)
        LAST.write_text(json.dumps({"read_at": now.isoformat(timespec="seconds"), "source": source, "players": players}, indent=0) + "\n")
    except Exception as e:  # noqa: BLE001
        print(f"injury list not saved: {e!r}")


def saved(now: datetime | None = None, max_hours: float = MAX_SAVED_HOURS):
    """(injuries, read_at) from the last good read, or None if there is none or it is too old."""
    now = now or datetime.now(timezone.utc)
    try:
        js = json.loads(LAST.read_text())
        at = datetime.fromisoformat(js["read_at"])
        inj = {int(k): v for k, v in js["players"].items() if v in OUT_LIKE}
    except Exception:  # noqa: BLE001
        return None
    age = (now - at).total_seconds() / 3600
    if not inj or age < 0 or age > max_hours:
        if inj:
            print(f"saved injury list is {age:.0f} hours old (limit {max_hours}): not used")
        return None
    return inj, js["read_at"]


def read(season: int | None = None, keep: bool = True):
    """(injuries, source). ESPN first; the official report if ESPN can't be read and the season is
    given; then the last list read, if under a day old. source is 'espn', 'nba official report',
    'saved list' or None. AS_OF is set to when the list was read. keep=False does not save a good
    read (the pre-tip loop)."""
    global AS_OF
    inj, source = _read(season)
    AS_OF = datetime.now(timezone.utc).isoformat(timespec="seconds") if source else None
    if inj and source:
        if keep:
            save(inj, source)
        return inj, source
    old = saved()
    if old is not None:
        hours = (datetime.now(timezone.utc) - datetime.fromisoformat(old[1])).total_seconds() / 3600
        print(f"NO INJURY LIST READ: using the last list read, {hours:.1f} hours ago ({len(old[0])} players out or doubtful)")
        AS_OF = old[1]
        return old[0], SAVED
    if source is None:
        print("NO INJURY LIST READ, and no saved list from the last 24 hours: full rosters assumed for tonight's numbers")
    return inj, source


def _read(season):
    inj = espn()
    if inj:
        return inj, "espn"
    if season is not None:      # not read, or read with nobody on it (in season that is a failed read too)
        print("ESPN injury list " + ("came back empty" if inj is not None else "could not be read") + ": trying the NBA's official injury report")
        alt = official(season)
        if alt is not None:
            return alt, "nba official report"
    if inj is not None:
        return inj, "espn"
    return None, None
