"""The line log: every ESPN line the pipelines read, with the model's number at that moment.

Each pipeline run reads ESPN's scoreboard for the next few days and appends one row per game that
hasn't tipped off: the spread (+ = home favored), the total, and the model's margin and total as
the pipeline projected them in the same run. Over a season the log holds each game's line history:

- the first row for a game is the earliest line the board saw (the opener, or close to it);
- the last row before tip-off stands in for the close.

`openers.py` grades the model against both. The NBA pipeline also uses the last rows as this
season's closes for its market ratings, since hoopR's closing lines arrive after the season.
"""
from __future__ import annotations

import json
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
LOG = {"nba": ROOT / "docs" / "lines" / "nba_lines.csv", "cbb": ROOT / "docs" / "lines" / "cbb_lines.csv"}
SCOREBOARD = {
    "nba": "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard?dates={d}",
    "cbb": "https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/scoreboard?dates={d}&groups=50&limit=400",
}
COLUMNS = ["game_id", "fetched_at", "close_spread", "close_total", "model_margin", "model_total", "home_ml", "away_ml", "model_win_prob", "home"]


def _json(url):
    req = urllib.request.Request(url, headers={"User-Agent": "bb-value-board"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.load(r)


# Which team each row's home-minus-away numbers belong to, for rows logged before the "home" column
# (Dec 30, 2026): read once from the board feeds published at the time (scripts/backfill_line_homes.py).
HOMES = {"cbb": ROOT / "data" / "refs" / "cbb_line_homes.csv"}


def side(home, away, now_home, now_away) -> int:
    """1 when a game's two listings have the same home team, -1 when home and away are swapped, 0 when
    they can't be compared. On neutral floors ESPN sometimes swaps which team it lists as home between
    one read and the next, so a home-minus-away number is only right for the listing it was made with.
    Numbers from two reads are matched by team through this, never by game id alone (N4, Dec 30, 2026)."""
    ok = lambda x: isinstance(x, str) and x != ""
    if (ok(home) and home == now_home) or (ok(away) and away == now_away):
        return 1
    if (ok(home) and home == now_away) or (ok(away) and away == now_home):
        return -1
    return 0


def listed(games):
    """{game_id: (home, away)} for a feed's games."""
    return {str(g["id"]): (g.get("home"), g.get("away")) for g in games}


def flip(line):
    """A (spread, total, home_ml, away_ml) line as the other team's."""
    sp, tot, ml_h, ml_a = line
    return (None if sp is None else 0.0 - sp, tot, ml_a, ml_h)


def home_spread(details, home, away):
    """ESPN's 'BOS -6.5' as the home team's expected margin (+ = home favored)."""
    det = (details or "").strip()
    if det.lower().startswith(("even", "pk", "pick")):
        return 0.0
    if " " not in det:
        return None
    ab, pts = det.rsplit(" ", 1)
    try:
        pts = abs(float(pts))
    except ValueError:
        return None
    return pts if ab == home else -pts if ab == away else None


def _ml(side_odds, odds, side):
    """American moneyline for one side: ESPN has used both homeTeamOdds.moneyLine and
    moneyline.home.close.odds ("-150" as text)."""
    v = (side_odds or {}).get("moneyLine")
    if v is None:
        m = ((odds.get("moneyline") or {}).get(side) or {})
        v = ((m.get("close") or {}).get("odds")) or ((m.get("open") or {}).get("odds"))
    try:
        v = float(str(v).replace("+", "")) if v not in (None, "", "OFF") else None
    except ValueError:
        v = None
    return v if v is None or abs(v) >= 100 else None


def espn_lines(league, days, teams=None):
    """{game_id: (spread, total, home_ml, away_ml)} for games that haven't started, from ESPN's
    scoreboard. Empty when ESPN can't be reached; a missing piece is None. teams: {game_id: (home,
    away)} as the caller lists them; a game the scoreboard lists the other way round is turned to match."""
    out = {}
    for d in days:
        try:
            js = _json(SCOREBOARD[league].format(d=d.strftime("%Y%m%d")))
        except Exception:
            continue
        for ev in js.get("events", []):
            comp = (ev.get("competitions") or [{}])[0]
            state = (((comp.get("status") or ev.get("status") or {}).get("type")) or {}).get("state")
            odds = (comp.get("odds") or [None])[0]
            if not odds or state not in (None, "pre"):
                continue
            sb = {c.get("homeAway"): (c.get("team") or {}).get("abbreviation", "") for c in comp.get("competitors", [])}
            sp = home_spread(odds.get("details"), sb.get("home"), sb.get("away"))
            tot = odds.get("overUnder")
            gid = str(ev.get("id"))
            line = (sp, float(tot) if tot is not None else None,
                    _ml(odds.get("homeTeamOdds"), odds, "home"), _ml(odds.get("awayTeamOdds"), odds, "away"))
            if teams and gid in teams and side(sb.get("home"), sb.get("away"), *teams[gid]) < 0:
                line = flip(line)
            out[gid] = line
    return out


def log(league, games):
    """Append rows for games with a line: dicts with id, mkt_spread, mkt_total, margin, total."""
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    rows = [{"game_id": str(x["id"]), "fetched_at": now, "close_spread": x.get("mkt_spread"),
             "close_total": x.get("mkt_total"), "model_margin": x.get("margin"), "model_total": x.get("total"),
             "home_ml": x.get("mkt_ml_home"), "away_ml": x.get("mkt_ml_away"), "model_win_prob": x.get("model_win_prob", x.get("win_prob")), "home": x.get("home")}
            for x in games if x.get("mkt_spread") is not None or x.get("mkt_ml_home") is not None]
    if not rows:
        return 0
    path = LOG[league]
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        old = pd.read_csv(path, nrows=0)
        if list(old.columns) != COLUMNS:          # an older log without the moneyline or home columns
            pd.read_csv(path, dtype={"game_id": str, "home": str}).reindex(columns=COLUMNS).to_csv(path, index=False)
    pd.DataFrame(rows, columns=COLUMNS).to_csv(path, mode="a", header=not path.exists(), index=False)
    return len(rows)


def read(league):
    path = LOG[league]
    if not path.exists():
        return pd.DataFrame(columns=COLUMNS)
    d = pd.read_csv(path, dtype={"game_id": str, "home": str}).reindex(columns=COLUMNS).sort_values("fetched_at")
    old = HOMES.get(league)
    if old is not None and old.exists() and d.home.isna().any():
        h = pd.read_csv(old, dtype=str).drop_duplicates(["game_id", "fetched_at"])
        key = pd.MultiIndex.from_frame(d[["game_id", "fetched_at"]])
        d["home"] = d.home.where(d.home.notna(), h.set_index(["game_id", "fetched_at"]).home.reindex(key).to_numpy())
    return one_side(d)


def turn(d, mask):
    """The rows under `mask` as the other team's: spread and margin change sign, moneylines swap."""
    d = d.copy()
    m = np.asarray(mask, bool)
    for c in ("close_spread", "model_margin"):
        d.loc[m, c] = 0.0 - d.loc[m, c]
    d.loc[m, ["home_ml", "away_ml"]] = d.loc[m, ["away_ml", "home_ml"]].to_numpy()
    d.loc[m, "model_win_prob"] = 1 - d.loc[m, "model_win_prob"]
    return d


def one_side(d):
    """Every row of a game from the side of the team its last row lists as home, so a game's first and
    last line are the same team's. `home` is that team. A row with no team on file is left as it is."""
    last = d.dropna(subset=["home"]).drop_duplicates("game_id", keep="last").set_index("game_id").home
    now = d.game_id.map(last)
    out = turn(d, d.home.notna() & (d.home != now))
    out["home"] = now
    return out


def last_lines(league):
    """The last logged line per game (stands in for the close)."""
    return read(league).drop_duplicates("game_id", keep="last")[["game_id", "close_spread", "close_total"]]


BACKFILL = {"nba": ROOT / "docs" / "lines" / "nba_lines_backfill.csv"}


def backfill_lines(league):
    """Closes for games the log missed, from the by-hand Odds API backfill (oddsapi/nba_backfill.py,
    fix C8). Empty when there is no file. Rows with no line found are left out."""
    path = BACKFILL.get(league)
    if path is None or not path.exists():
        return pd.DataFrame(columns=["game_id", "close_spread", "close_total"])
    b = pd.read_csv(path, dtype={"game_id": str}).dropna(subset=["close_spread", "close_total"])
    return b.drop_duplicates("game_id", keep="last")[["game_id", "close_spread", "close_total"]]


def with_logged(league, lines, teams=None):
    """ESPN drops a game's line once it tips off, so the late update would show those games with
    no market line. Fill them from the last line logged before tip (spread and total only). teams:
    as in espn_lines; the logged line is turned to the caller's home team."""
    try:
        last = read(league).dropna(subset=["close_spread"]).drop_duplicates("game_id", keep="last")
    except Exception:
        return lines
    out = dict(lines)
    for r in last.itertuples():
        cur = out.get(r.game_id)
        if cur is None or cur[0] is None:
            ml_h, ml_a = (cur[2], cur[3]) if cur else (None, None)
            sp = float(r.close_spread)
            if teams and r.game_id in teams and side(r.home, None, *teams[r.game_id]) < 0:
                sp = 0.0 - sp
            out[r.game_id] = (sp, None if pd.isna(r.close_total) else float(r.close_total), ml_h, ml_a)
    return out
