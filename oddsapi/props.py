"""Live NBA player props: points, rebounds, assists and threes for today's games, from every US book
the Odds API carries, reduced to one consensus line per player and market (the median line, with
the median over and under prices at it).

Since 2026-11-18 the same call also asks for first-half spreads and totals (Ryan chose to log them
live rather than buy history), reduced the same way to one consensus line per game.

Cost: about 6 credits per game (one per market returned). The pipeline reads a game's props on any
run inside the six hours before its tip (`due`), so a full slate costs roughly 40 to 90 credits a run.
"""
from __future__ import annotations

import statistics
from datetime import datetime, timezone

from . import client

MARKETS = {"player_points": "points", "player_rebounds": "rebounds", "player_assists": "assists", "player_threes": "threes"}
GAME_MARKETS = ["spreads_h1", "totals_h1"]
GAME_LINES = {}     # filled by today_props: {game_id: {"h1_spread", "h1_spread_home_price", ...}}
WINDOW_HOURS = 6    # a game's props are read on runs inside this many hours before its tip


def due(tips, now, hours=WINDOW_HOURS):
    """The games whose props this run should read: tip still ahead and no more than `hours` away.

    tips: {game_id: tip time or None}; now: the same clock (both timezone-aware). A game with no tip
    time falls back to the old clock rule (4 PM New York time or later).

    Until Dec 2, 2026 the rule was the clock alone ("4 PM or later"). GitHub started the scheduled
    builds at 1:45 AM, 8:55 AM and 12:30 PM for three days, each one failed that test, and no props
    were read. Keyed to the tip, a build at any hour does the right thing, afternoon games included.
    """
    out = set()
    for gid, tip in tips.items():
        if tip is None or tip != tip:                      # missing or NaT
            if now.hour >= 16:
                out.add(gid)
            continue
        ahead = (tip - now).total_seconds()
        if 0 < ahead <= hours * 3600:
            out.add(gid)
    return out


def _norm(name):
    return "".join(c for c in name.lower().replace("jr.", "").replace("sr.", "").replace("iii", "").replace("ii", "") if c.isalnum())


def today_props(game_teams, day_iso):
    """game_teams: {game_id: (home_full_name, away_full_name)} for today's games. Returns
    {game_id: {normalized player name: {stat: {"line", "over", "under", "books", "best_over",
    "best_over_book", "best_under", "best_under_book"}}}}. The best prices are the best a US-regulated
    book offers at the consensus line (offshore books left out)."""
    events, _ = client.get(f"/sports/{client.SPORTS['nba']}/events")
    by_teams = {}
    for e in events:
        d = datetime.fromisoformat(e["commence_time"].replace("Z", "+00:00")).astimezone(timezone.utc)
        by_teams[(e["home_team"], e["away_team"])] = e["id"]
    out = {}
    for gid, (home, away) in game_teams.items():
        eid = by_teams.get((home, away))
        if not eid:
            continue
        try:
            ev, _ = client.get(f"/sports/{client.SPORTS['nba']}/events/{eid}/odds", regions="us",
                               markets=",".join(list(MARKETS) + GAME_MARKETS), oddsFormat="american")
        except Exception as ex:
            print("  props failed for", home, away, repr(ex))
            continue
        GAME_LINES[gid] = _game_lines(ev, home)
        quotes = {}
        for bk in ev.get("bookmakers", []):
            for m in bk.get("markets", []):
                stat = MARKETS.get(m["key"])
                if not stat:
                    continue
                sides = {}
                for o in m.get("outcomes", []):
                    who = o.get("description") or ""
                    if o.get("point") is None:
                        continue
                    sides.setdefault(who, {})[o["name"].lower()] = (float(o["point"]), int(o["price"]))
                for who, s in sides.items():
                    if "over" in s and "under" in s and s["over"][0] == s["under"][0]:
                        quotes.setdefault((_norm(who), stat), []).append((s["over"][0], s["over"][1], s["under"][1], bk["key"]))
        g = {}
        for (who, stat), qs in quotes.items():
            line = statistics.median(q[0] for q in qs)
            if not any(q[0] == line for q in qs):        # median between two lines: the more common one
                line = statistics.mode(q[0] for q in qs)
            at = [q for q in qs if q[0] == line]
            g.setdefault(who, {})[stat] = {"line": line, "over": median_price(q[1] for q in at),
                                           "under": median_price(q[2] for q in at), "books": len(qs), **_best(at)}
        out[gid] = g
    return out


OFFSHORE = {"betonlineag", "bovada", "mybookieag", "betus", "lowvig"}
MY_BOOKS = ("draftkings", "fanduel")       # where Ryan bets props (Kalshi's player props are not read here)


def _dec(p):
    return 1 + (p / 100 if p > 0 else 100 / -p)


def _best(at):
    """Best over and under price at the consensus line among US-regulated books, with the book."""
    legal = [q for q in at if q[3] not in OFFSHORE]
    if not legal:
        return {}
    o = max(legal, key=lambda q: _dec(q[1]))
    u = max(legal, key=lambda q: _dec(q[2]))
    out = {"best_over": o[1], "best_over_book": o[3], "best_under": u[2], "best_under_book": u[3]}
    mine = [q for q in at if q[3] in MY_BOOKS]          # the best price where Ryan bets, beside the best anywhere
    if mine:
        mo, mu = max(mine, key=lambda q: _dec(q[1])), max(mine, key=lambda q: _dec(q[2]))
        out.update({"mine_over": mo[1], "mine_over_book": mo[3], "mine_under": mu[2], "mine_under_book": mu[3]})
    return out


def median_price(prices):
    """Median of American prices, taken in decimal odds. A plain median of an even count can land
    between -100 and +100 (median of -110 and +105 is -2.5), which isn't a price."""
    dec = [1 + (p / 100 if p > 0 else 100 / -p) for p in prices if p]
    if not dec:
        return None
    d = statistics.median(dec) - 1
    return int(round(100 * d)) if d >= 1 else int(round(-100 / d))


def _consensus(qs):
    """qs: (line, price_a, price_b) per book -> median line and the median prices at it."""
    line = statistics.median(q[0] for q in qs)
    at = [q for q in qs if q[0] == line] or qs
    return line, median_price(q[1] for q in at), median_price(q[2] for q in at), len(qs)


def _game_lines(ev, home):
    """First-half spread (+ = home favored, our sign) and total, consensus across books."""
    sp, tot = [], []
    for bk in ev.get("bookmakers", []):
        for m in bk.get("markets", []):
            o = {x["name"]: x for x in m.get("outcomes", []) if x.get("point") is not None}
            if m["key"] == "spreads_h1" and home in o and len(o) == 2:
                away = next(x for k, x in o.items() if k != home)
                sp.append((-float(o[home]["point"]), int(o[home]["price"]), int(away["price"])))
            elif m["key"] == "totals_h1" and "Over" in o and "Under" in o and o["Over"]["point"] == o["Under"]["point"]:
                tot.append((float(o["Over"]["point"]), int(o["Over"]["price"]), int(o["Under"]["price"])))
    out = {}
    if sp:
        out["h1_spread"], out["h1_home_price"], out["h1_away_price"], out["h1_spread_books"] = _consensus(sp)
    if tot:
        out["h1_total"], out["h1_over_price"], out["h1_under_price"], out["h1_total_books"] = _consensus(tot)
    return out


def attach(players_by_game, props):
    """Put each player's consensus lines on his projection row (row['props'][stat])."""
    n = 0
    for gid, e in players_by_game.items():
        g = props.get(gid) or {}
        for side in ("home", "away"):
            for r in e.get(side, []):
                p = g.get(_norm(r["name"]))
                if p:
                    r["props"] = p
                    n += 1
    return n
