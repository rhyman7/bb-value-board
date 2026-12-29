"""Live NBA player props: points, rebounds, assists and threes for today's games, from every US book
the Odds API carries, reduced to one consensus line per player and market (the median line, with
the median over and under prices at it).

Since 2026-11-18 the same call also asks for first-half spreads and totals (Ryan chose to log them
live rather than buy history), reduced the same way to one consensus line per game.

Cost: about 6 credits per game (one per market returned). The pipeline reads a game's props on any
run inside the six hours before its tip (`due`), so a full slate costs roughly 40 to 90 credits a run.
"""
from __future__ import annotations

import re
import statistics
import unicodedata
from datetime import datetime, timezone

from . import books, client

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


SUFFIXES = {"jr", "sr", "ii", "iii", "iv", "v"}


def _norm(name):
    """A player's name as a matching key: accents folded, punctuation dropped, a trailing Jr, Sr,
    II, III, IV or V removed with or without its period. Until Dec 3, 2026 only "jr." with the
    period was removed, so ESPN's "Michael Porter Jr." never met the feed's "Michael Porter Jr" and
    six regulars had no prop line in any game; "ii" was also cut out of the middle of names."""
    s = unicodedata.normalize("NFKD", str(name or "")).encode("ascii", "ignore").decode().lower()
    words = re.sub(r"[^a-z0-9 ]", "", s.replace("-", " ")).split()
    while len(words) > 1 and words[-1] in SUFFIXES:
        words.pop()
    return "".join(words)


def event_ids(events) -> dict:
    """{(home, away): event id} for the listed games. When the same two teams meet twice at the
    same arena inside the list, the earlier game is the one kept: the later one used to overwrite
    it, so tonight's game was read with the next game's prop lines."""
    out, when = {}, {}
    for e in events or []:
        k, t = (e.get("home_team"), e.get("away_team")), str(e.get("commence_time") or "")
        if k not in out or t < when[k]:
            out[k], when[k] = e.get("id"), t
    return out


def today_props(game_teams, day_iso):
    """game_teams: {game_id: (home_full_name, away_full_name)} for today's games. Returns
    {game_id: {normalized player name: {stat: {"line", "over", "under", "books", "best_over",
    "best_over_book", "best_under", "best_under_book"}}}}. The best prices are the best a US-regulated
    book offers at the consensus line (offshore books left out)."""
    events, _ = client.get(f"/sports/{client.SPORTS['nba']}/events")
    by_teams = event_ids(events)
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
        try:                                          # Kalshi's rungs for the same game; the picks go on without them
            kev, _ = client.get(f"/sports/{client.SPORTS['nba']}/events/{eid}/odds", bookmakers=KALSHI,
                                markets=",".join(ALT_MARKETS), oddsFormat="american")
            kalshi = parse_kalshi(kev)
        except Exception as ex:
            print("  Kalshi props not read for", home, away, repr(ex))
            kalshi = {}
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
            g.setdefault(who, {})[stat] = with_kalshi({"line": line, "over": median_price(q[1] for q in at),
                                                       "under": median_price(q[2] for q in at), "books": len(qs), **_best(at)},
                                                      kalshi.get((who, stat)))
        out[gid] = g
    return out


OFFSHORE = {"betonlineag", "bovada", "mybookieag", "betus", "lowvig"}
MY_BOOKS = books.my_books()                     # where Ryan bets props NOW (DraftKings, FanDuel, Kalshi; F19: Kalshi
                                                # until books.KALSHI_UNTIL). Code that picks a book calls books.my_books()

# ---- Kalshi (Dec 3, 2026; Ryan asked for it after the probe in claude/kalshi-nba-props-probe-2026-12-03.md)
# The Odds API carries Kalshi's NBA player props only as alternate lines: points every 5 (4.5,
# 9.5, ...), rebounds and assists every 2 (1.5, 3.5, ...), threes every 1, both sides priced. One
# more call per game, naming Kalshi alone (4 markets x 1 = 4 credits; the main read is 6). Kalshi
# is a place to bet, not part of the consensus: the line and the market's no-vig chance still
# come from the sportsbooks, and Kalshi joins only where the consensus line is one of its rungs.
# Its prices are taken after its fee.
KALSHI = "kalshi"
KALSHI_TAKER = 0.07                              # fee per $1 contract: 0.07 x price x (1 - price), as on the football boards
ALT_MARKETS = {k + "_alternate": v for k, v in MARKETS.items()}


def kalshi_net(price) -> int:
    """An American price at Kalshi after the taker fee: the contract price plus the fee is what a
    $1 payout costs, so -150 (60 cents) is about -161."""
    p = 1 / _dec(float(price))
    cost = min(max(p + KALSHI_TAKER * p * (1 - p), 1e-6), 1 - 1e-6)
    return int(round(-100 * cost / (1 - cost) if cost >= 0.5 else 100 * (1 - cost) / cost))


def parse_kalshi(ev: dict) -> dict:
    """{(normalized player, stat): {line: {"over": net price, "under": net price}}} from an event's
    alternate prop markets, Kalshi's rows only."""
    out = {}
    for bk in (ev or {}).get("bookmakers", []):
        if bk.get("key") != KALSHI:
            continue
        for m in bk.get("markets", []):
            stat = ALT_MARKETS.get(m.get("key"))
            if not stat:
                continue
            for o in m.get("outcomes", []):
                side, who = str(o.get("name", "")).lower(), o.get("description") or ""
                if side not in ("over", "under") or o.get("point") is None or o.get("price") is None or not who:
                    continue
                out.setdefault((_norm(who), stat), {}).setdefault(float(o["point"]), {})[side] = kalshi_net(o["price"])
    return out


def with_kalshi(entry: dict, rungs: dict | None) -> dict:
    """Add Kalshi to one player-stat entry when it prices the consensus line: `kalshi_over` and
    `kalshi_under` (after the fee), and Kalshi as the best price, or the best at Ryan's books,
    wherever it beats what is there. Nothing changes when Kalshi has no rung at the line."""
    at = (rungs or {}).get(float(entry["line"])) if entry.get("line") is not None else None
    if not at:
        return entry
    for side in ("over", "under"):
        k = at.get(side)
        if k is None:
            continue
        entry[f"kalshi_{side}"] = k
        for pre in ("best", "mine") if books.kalshi_mine() else ("best",):   # F19: still the best price shown, not his
            cur = entry.get(f"{pre}_{side}")
            if pre == "best" and cur is None:
                continue                       # no sportsbook price at all: the entry is not a pick candidate
            if cur is None or _dec(k) > _dec(cur):
                entry[f"{pre}_{side}"], entry[f"{pre}_{side}_book"] = k, KALSHI
    return entry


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
    mine = [q for q in at if q[3] in books.my_books()]   # the best price where Ryan bets, beside the best anywhere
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
