"""Referee log (Dec 3, 2026). Data only: touches no page, play log or Results, and uses no Odds API credits.

Saves who officiated each NBA and men's college basketball game, with each team's fouls and free throws
and each player's minutes, points, free throws and fouls, from ESPN's free public API (no key). Also
saves the NBA's own pre-game assignment page (official.nba.com/referee-assignments, posted about
9:00 am ET on game day) with the time it was read, so a later test can use only what was known
before tip-off.

Modes:
  daily     (default) yesterday's and the day before's finished games, plus today's NBA assignment page
  backfill  every finished NBA game from START to END (dates YYYYMMDD; env START/END or args)

Files (appended, de-duplicated by game id):
  data/refs/<league>_games.csv          one row per game: officials, score, fouls and FTA by team
  data/refs/<league>_players.csv.gz     one row per player per game
  data/refs/nba_assignments.csv         rows from the NBA's assignment page, with fetched_at (UTC)
"""
import csv, gzip, io, json, os, re, sys, time, urllib.request
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser

ROOT = os.path.join(os.path.dirname(__file__), "..", "data", "refs")
B = "https://site.api.espn.com/apis/site/v2/sports/basketball"
LEAGUES = {"nba": "nba", "ncaab": "mens-college-basketball"}
GAME_COLS = ["game_id", "date", "season", "season_type", "home", "away", "home_pts", "away_pts",
             "home_fouls", "away_fouls", "home_fta", "away_fta", "officials", "n_officials"]
PLAYER_COLS = ["game_id", "date", "team", "home", "player", "starter", "min", "pts", "fta", "ftm", "pf"]


def get(url, tries=3):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.read()
        except Exception as e:
            if i == tries - 1:
                print("fail", url, repr(e)[:120])
                return None
            time.sleep(2 + 3 * i)


def getj(url):
    b = get(url)
    try:
        return json.loads(b) if b else None
    except Exception:
        return None


def seen(path):
    if not os.path.exists(path):
        return set()
    with open(path, newline="") as f:
        return {r["game_id"] for r in csv.DictReader(f)}


def append(path, cols, rows, gz=False):
    if not rows:
        return
    new = not os.path.exists(path)
    op = (lambda p: gzip.open(p, "at", newline="")) if gz else (lambda p: open(p, "a", newline=""))
    with op(path) as f:
        w = csv.DictWriter(f, fieldnames=cols)
        if new:
            w.writeheader()
        w.writerows(rows)


def num(x):
    try:
        return int(x)
    except Exception:
        return ""


def abbr(team):
    """A team's short code. All-Star and exhibition entries can lack 'abbreviation'."""
    team = team or {}
    return team.get("abbreviation") or team.get("shortDisplayName") or team.get("displayName") or str(team.get("id", ""))


def parse(summary):
    """One finished game's summary -> (game row, player rows), or None if not finished / no officials."""
    h = summary.get("header") or {}
    comp = (h.get("competitions") or [{}])[0]
    if not ((comp.get("status") or {}).get("type") or {}).get("completed"):
        return None
    offs = [o.get("displayName") or o.get("fullName") for o in (summary.get("gameInfo") or {}).get("officials") or []]
    side = {abbr(c.get("team")): c.get("homeAway") for c in comp.get("competitors") or []}
    score = {abbr(c.get("team")): num(c.get("score")) for c in comp.get("competitors") or []}
    home = next((t for t, s in side.items() if s == "home"), "")
    away = next((t for t, s in side.items() if s == "away"), "")
    tstat = {}
    for t in (summary.get("boxscore") or {}).get("teams") or []:
        d = {s.get("name"): s.get("displayValue") for s in t.get("statistics") or []}
        fta = (d.get("freeThrowsMade-freeThrowsAttempted") or "-").split("-")[-1]
        tstat[abbr(t.get("team"))] = (num(d.get("fouls")), num(fta))
    date = (comp.get("date") or "")[:10]
    gid = str(h.get("id"))
    g = dict(game_id=gid, date=date, season=(h.get("season") or {}).get("year"), season_type=(h.get("season") or {}).get("type"),
             home=home, away=away, home_pts=score.get(home, ""), away_pts=score.get(away, ""),
             home_fouls=tstat.get(home, ("", ""))[0], away_fouls=tstat.get(away, ("", ""))[0],
             home_fta=tstat.get(home, ("", ""))[1], away_fta=tstat.get(away, ("", ""))[1],
             officials="|".join(o for o in offs if o), n_officials=len(offs))
    players = []
    for tb in (summary.get("boxscore") or {}).get("players") or []:
        team = abbr(tb.get("team"))
        for st in tb.get("statistics") or []:
            keys = st.get("keys") or []
            for a in st.get("athletes") or []:
                if a.get("didNotPlay") or not a.get("stats"):
                    continue
                v = dict(zip(keys, a["stats"]))
                ft = (v.get("freeThrowsMade-freeThrowsAttempted") or "-").split("-")
                players.append(dict(game_id=gid, date=date, team=team, home=int(team == home),
                                    player=(a.get("athlete") or {}).get("displayName", ""), starter=int(bool(a.get("starter"))),
                                    min=num(v.get("minutes")), pts=num(v.get("points")), ftm=num(ft[0]),
                                    fta=num(ft[-1]), pf=num(v.get("fouls"))))
    return g, players


def log_dates(league, dates):
    os.makedirs(ROOT, exist_ok=True)
    gpath = os.path.join(ROOT, f"{league}_games.csv")
    ppath = os.path.join(ROOT, f"{league}_players.csv.gz")
    have = seen(gpath)
    extra = "&groups=50&limit=400" if league == "ncaab" else ""
    n = 0
    for d in dates:
        sb = getj(f"{B}/{LEAGUES[league]}/scoreboard?dates={d}{extra}") or {}
        grows, prows = [], []
        for ev in sb.get("events") or []:
            if str(ev.get("id")) in have:
                continue
            if not (((ev.get("status") or {}).get("type") or {}).get("completed")):
                continue
            s = getj(f"{B}/{LEAGUES[league]}/summary?event={ev['id']}")
            try:
                r = parse(s) if s else None
            except Exception as e:   # one odd game (All-Star, exhibition) must not stop a backfill
                print("skipped", ev.get("id"), type(e).__name__, e)
                r = None
            if r:
                grows.append(r[0]); prows += r[1]; have.add(r[0]["game_id"]); n += 1
            time.sleep(0.25)
        append(gpath, GAME_COLS, grows)
        append(ppath, PLAYER_COLS, prows, gz=True)
    print(league, "games added", n)


class Rows(HTMLParser):
    """Collects every table row's cell texts."""
    def __init__(self):
        super().__init__(); self.rows = []; self.row = None; self.cell = None
    def handle_starttag(self, tag, attrs):
        if tag == "tr": self.row = []
        elif tag in ("td", "th") and self.row is not None: self.cell = []
    def handle_endtag(self, tag):
        if tag in ("td", "th") and self.cell is not None and self.row is not None:
            self.row.append(re.sub(r"\s+", " ", "".join(self.cell)).strip()); self.cell = None
        elif tag == "tr" and self.row is not None:
            if any(self.row): self.rows.append(self.row)
            self.row = None
    def handle_data(self, data):
        if self.cell is not None: self.cell.append(data)


def nba_assignments():
    """Today's NBA referee assignments as posted (with the time read). Saved even if the layout changes:
    every table row is kept as text, so nothing is lost; the header row says which column is which."""
    b = get("https://official.nba.com/referee-assignments/")
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    path = os.path.join(ROOT, "nba_assignments.csv")
    if not b:
        print("assignment page not reached"); return
    p = Rows(); p.feed(b.decode("utf-8", "replace"))
    date = re.search(r"Referee Assignments?\s*(?:for)?\s*([A-Z][a-z]+day,?\s+[A-Z][a-z]+\s+\d{1,2},?\s+\d{4})", b.decode("utf-8", "replace"))
    page_date = date.group(1) if date else ""
    rows = [dict(fetched_at=now, page_date=page_date, cells="|".join(r)) for r in p.rows]
    old = set()
    if os.path.exists(path):
        with open(path, newline="") as f:
            old = {(r["page_date"], r["cells"]) for r in csv.DictReader(f)}
    rows = [r for r in rows if (r["page_date"], r["cells"]) not in old]
    append(path, ["fetched_at", "page_date", "cells"], rows)
    print("assignment rows added", len(rows), "page date", page_date or "(not found)")


def days(a, b):
    d0, d1 = datetime.strptime(a, "%Y%m%d"), datetime.strptime(b, "%Y%m%d")
    while d0 <= d1:
        yield d0.strftime("%Y%m%d"); d0 += timedelta(days=1)


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("MODE", "daily")
    os.makedirs(ROOT, exist_ok=True)
    if mode == "backfill":
        start = os.environ.get("START") or sys.argv[2]
        end = os.environ.get("END") or sys.argv[3]
        # NBA off-season months (Jul-Sep) have no games; skip them to save requests
        log_dates("nba", [d for d in days(start, end) if d[4:6] not in ("07", "08", "09")])
    else:
        now = datetime.now(timezone.utc)
        recent = [(now - timedelta(days=k)).strftime("%Y%m%d") for k in (2, 1)]
        nba_assignments()
        for lg in LEAGUES:
            log_dates(lg, recent)
