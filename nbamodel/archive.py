"""Past nights: every game on the board frozen as it stood before tip-off, then graded once the
final is in. Shared by the NBA and college pipelines.

    freeze(league, games, now)   save today's games that have not tipped yet (a later run the same
                                 day replaces them, so each game keeps its last pre-tip numbers)
    merge_nights(a, b)           one night from two copies written at once (a board build and the
                                 pre-tip loop): each game keeps its newer snapshot

Who freezes (fix C4, Dec 4, 2026): every board build, and the pre-tip loop every 30 minutes for the
games in its window (nbamodel/pretip.py), so the last snapshot before tip is at most about half an
hour old. Until then only the builds froze, and a game was graded on numbers up to 6+ hours old
(NBA 16 of 102 games, college 141 of 447 in the Dec 3 review). A snapshot is only ever replaced by a
newer one, never after tip. `frozenBy` says which wrote it ("build" or "pretip"); `builtAt` is when
the numbers the pre-tip loop does not redo were built.
    grade(league, results)       fill in finals and write the season record (index.json)

Files: docs/archive/<league>/<date>.json and docs/archive/<league>/index.json.
Spreads and margins are home minus away (+ = home favored), as in the feeds.

NBA totals: the model's own total is no longer shown or graded (decision 0.4, Dec 3, 2026; it ran
about 6 pts above the line). Games dated after OU_GRADED_THROUGH get no O/U grade; the record up to
then stays as history. The frozen `total` is still saved, for the totals-bias test (fix E7).
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import numpy as np

from .lines import side

ROOT = Path(__file__).resolve().parent.parent / "docs" / "archive"
KEEP = ["id", "date", "tip", "away", "home", "neutral", "margin", "total", "win_prob", "model_win_prob", "win_prob_from", "projection",
        "mkt_spread", "mkt_total", "mkt_ml_home", "mkt_ml_away"]


# last game date whose model total is graded over/under, by league (None = no cut-off)
OU_GRADED_THROUGH = {"nba": "2026-12-03"}


def _path(league, day):
    return ROOT / league / f"{day}.json"


def _read(p):
    try:
        return json.loads(p.read_text())
    except Exception:
        return None


def freeze(league, games, now: datetime, by: str = "build", built_at: str | None = None):
    """games: the feed's game list (each with 'tip', an ISO time with offset). Only games dated
    today in the feed are frozen, only before they tip, and never over a newer snapshot."""
    today = now.date().isoformat()
    todays = [g for g in games if g.get("date") == today and g.get("tip")]
    if not todays:
        return 0
    p = _path(league, today)
    night = _read(p) or {"date": today, "games": {}}
    n = 0
    for g in todays:
        if datetime.fromisoformat(g["tip"]) <= now:
            continue                      # already started: keep what was frozen before tip-off
        old = night["games"].get(g["id"])
        if old and _when(old) and _when(old) > now:
            continue                      # a newer snapshot is already there
        night["games"][g["id"]] = {**{k: g.get(k) for k in KEEP}, "frozenAt": now.isoformat(timespec="minutes"),
                                   "frozenBy": by, "builtAt": built_at or now.isoformat(timespec="minutes")}
        n += 1
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(night, indent=1, allow_nan=False))
    return n


def _when(g):
    try:
        return datetime.fromisoformat(g["frozenAt"])
    except Exception:
        return None


GRADE_KEYS = ("final", "su", "ats", "ou", "err")


def merge_nights(a: dict, b: dict) -> dict:
    """Two copies of one night's file (for a git clash between a build and the pre-tip loop): each
    game keeps the copy frozen later; a grade either copy has is kept."""
    out = {**(a or {}), **(b or {})}
    games = {}
    ga, gb = (a or {}).get("games", {}), (b or {}).get("games", {})
    for gid in list(ga) + [k for k in gb if k not in ga]:
        x, y = ga.get(gid), gb.get(gid)
        if x is None or y is None:
            games[gid] = x or y
            continue
        wx, wy = _when(x), _when(y)
        pick, other = (y, x) if (wy and (not wx or wy >= wx)) else (x, y)
        pick = dict(pick)
        if not pick.get("final") and other.get("final"):
            pick.update({k: other.get(k) for k in GRADE_KEYS})
        games[gid] = pick
    out["games"] = games
    return out


def _res(a, b):
    """W/L/P for taking side a against line b's direction: sign(a) is the outcome vs the line,
    sign(b) the model's lean."""
    if b == 0:
        return None
    s = np.sign(a) * np.sign(b)
    return "W" if s > 0 else "L" if s < 0 else "P"


def grade_game(g, pts_h, pts_a, league=None):
    """su is None when the model's margin is exactly 0.0: it picked nobody (L29, Ryan, Jan 2, 2027)."""
    margin, total = pts_h - pts_a, pts_h + pts_a
    g["final"] = {"home": int(pts_h), "away": int(pts_a)}
    g["su"] = None if margin == 0 or not g.get("margin") else ("W" if np.sign(margin) == np.sign(g["margin"]) else "L")
    sp, tot = g.get("mkt_spread"), g.get("mkt_total")
    g["ats"] = _res(margin - sp, g["margin"] - sp) if sp is not None and g.get("margin") is not None else None
    cut = OU_GRADED_THROUGH.get(league)
    ou_on = cut is None or (g.get("date") or "") <= cut
    g["ou"] = _res(total - tot, g["total"] - tot) if ou_on and tot is not None and g.get("total") is not None else None
    g["err"] = {"model": round(abs(margin - g["margin"]), 1) if g.get("margin") is not None else None,
                "line": round(abs(margin - sp), 1) if sp is not None else None}
    return g


def points_for(g, pts_h, pts_a, home=None, away=None):
    """(home, away) points for the teams as the frozen game lists them (nbamodel/lines.side)."""
    if home is not None and side(g.get("home"), g.get("away"), home, away) < 0:
        return pts_a, pts_h
    return pts_h, pts_a


def _rec(gs, key):
    r = [g[key] for g in gs if g.get(key)]
    w, l, p = r.count("W"), r.count("L"), r.count("P")
    return {"w": w, "l": l, "p": p, "pct": round(100 * w / (w + l), 1) if w + l else None}


def summarize(gs):
    graded = [g for g in gs if g.get("final")]
    both = [g for g in graded if g["err"]["line"] is not None and g["err"]["model"] is not None]
    return {"games": len(gs), "graded": len(graded), "su": _rec(graded, "su"), "ats": _rec(graded, "ats"), "ou": _rec(graded, "ou"),
            "model_mae": round(float(np.mean([g["err"]["model"] for g in both])), 2) if both else None,
            "line_mae": round(float(np.mean([g["err"]["line"] for g in both])), 2) if both else None,
            "with_line": len(both)}


def grade(league, results, season_start: str):
    """results: DataFrame of finished games with game_id, pts_h, pts_a and, to match by team, home and
    away. Writes index.json with each night's record and the season's (nights on or after season_start).
    A game whose home and away teams were swapped after it was frozen gets its score turned round (N4)."""
    d = ROOT / league
    if not d.exists():
        return None
    fin = {str(r.game_id): (int(r.pts_h), int(r.pts_a), getattr(r, "home", None), getattr(r, "away", None)) for r in results.itertuples()}
    nights, season = [], []
    # a game moved to another day keeps its id and is frozen again that day: only the last night it is on is graded (L29)
    last = {}
    for p in sorted(d.glob("????-??-??.json")):
        for gid in (_read(p) or {}).get("games", {}):
            last[gid] = p.name
    for p in sorted(d.glob("????-??-??.json")):
        night = _read(p)
        if not night:
            continue
        changed = False
        for gid, g in night["games"].items():
            if not g.get("final") and gid in fin and last[gid] == p.name:
                grade_game(g, *points_for(g, *fin[gid]), league=league)
                changed = True
        if changed:
            p.write_text(json.dumps(night, indent=1, allow_nan=False))
        gs = list(night["games"].values())
        nights.append({"date": night["date"], **summarize(gs)})
        if night["date"] >= season_start:
            season.extend(gs)
    idx = {"generatedAt": datetime.now().astimezone().isoformat(timespec="seconds"), "seasonStart": season_start,
           "ouGradedThrough": OU_GRADED_THROUGH.get(league),
           "season": summarize(season), "nights": nights[::-1]}
    (d / "index.json").write_text(json.dumps(idx, indent=1, allow_nan=False))
    return idx
