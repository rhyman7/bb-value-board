"""Closing prices for the NBA prop picks (fix B6, Dec 5, 2026). Records only.

The prop picks (nbamodel/proppicks.py) stored the price a pick was made at and nothing later, so
closing line value (CLV) could not be measured (440 graded picks at 220-220 by Dec 3). Each pre-tip
run (nbamodel/pretip.py, every 30 minutes) now reads the prices once more for every game with
picks that tips within CLOSE_MINUTES and whose picks have no close yet, and appends one row per
pick to docs/lines/nba_prop_closes.csv:

- the same book's price at the pick's line (and that book's line, if it moved off it);
- the same at Ryan's book for the pick (my_book), where the pick had one;
- Pinnacle's line and prices, and its no-vig chance of the pick's side when its line is the pick's;
- the US books' close at the pick's line: the median over and under among the books still quoting
  it, and the no-vig chance from them (power method, proppicks.no_vig_power);
- CLV, in points of chance: the no-vig close chance minus the chance the pick's price needed
  (1 / decimal price), against Pinnacle and against the books; and the same-book price move
  (the close price's chance minus the pick price's; positive means the price shortened).

One call per game: up to ten named books (Pinnacle, the picks' books, DraftKings and FanDuel, then
other US books), which the Odds API counts as one region, so it costs one credit per prop market
with a pick (1 to 4). A game with a Kalshi pick adds one call to Kalshi's alternate markets (one
credit per market). About 3 credits a game with picks: 15 to 35 a night, roughly 500 to 1,000 a
month on the 5M plan.

A pick has one close row, from the first run inside CLOSE_MINUTES. A pick made later than that
read (a build inside the window) gets its own read on the next run, if that is still before tip.
Picks still without a row after tip have no close; `coverage` counts them. Nothing here changes a
pick, a chance or a page. CLV ignores pushes (on a whole-number line the no-vig chances are of the
over and under only).
"""
from __future__ import annotations

import os
import statistics
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from . import proppicks

ROOT = Path(__file__).resolve().parent.parent
CLOSES = ROOT / "docs" / "lines" / "nba_prop_closes.csv"
CLOSE_MINUTES = 35          # the loop runs every 30 minutes: the last run before tip lands inside this
PINNACLE = "pinnacle"
KALSHI = "kalshi"
FILL = ("draftkings", "fanduel", "betmgm", "williamhill_us", "fanatics", "espnbet", "betrivers",
        "hardrockbet", "ballybet")     # US books that make up the books' close, after the picks' own books
MAX_BOOKS = 10                         # up to ten named books cost one region
KEYS = {v: k for k, v in proppicks.BOOKS.items()}      # display name -> Odds API key
STAT_MARKET = {"points": "player_points", "rebounds": "player_rebounds", "assists": "player_assists",
               "threes": "player_threes"}
COLS = ["closed_at", "minutes_to_tip", "date", "game_id", "athlete_id", "name", "stat", "side", "line", "price", "book",
        "close_book_line", "close_price", "my_price", "my_book", "close_my_line", "close_my_price",
        "pin_line", "pin_over", "pin_under", "pin_novig", "books_n", "books_line", "books_over", "books_under", "books_novig",
        "clv_pin", "clv_books", "price_move", "clv_pin_my", "clv_books_my"]


def book_key(name) -> str | None:
    if name is None or (isinstance(name, float) and name != name) or name == "":
        return None
    return KEYS.get(name, str(name))


def implied(price) -> float:
    return 1 / proppicks._dec(float(price))


def books_for(picks: pd.DataFrame) -> list[str]:
    """Pinnacle, then the picks' books and Ryan's books (Kalshi is read on its own), then FILL, to ten."""
    want = [PINNACLE]
    for col in ("book", "my_book"):
        for b in picks[col].dropna().map(book_key):
            if b and b != KALSHI and b not in want:
                want.append(b)
    for b in FILL:
        if len(want) >= MAX_BOOKS:
            break
        if b not in want:
            want.append(b)
    return want[:MAX_BOOKS]


def parse(ev: dict) -> dict:
    """{(normalized player, stat): {book: {line: {"over": price, "under": price}}}} from an event's
    main prop markets (any book in the response)."""
    from oddsapi.props import MARKETS, _norm
    out = {}
    for bk in (ev or {}).get("bookmakers", []):
        for m in bk.get("markets", []):
            stat = MARKETS.get(m.get("key"))
            if not stat:
                continue
            for o in m.get("outcomes", []):
                side, who = str(o.get("name", "")).lower(), o.get("description") or ""
                if side not in ("over", "under") or o.get("point") is None or o.get("price") is None or not who:
                    continue
                at = out.setdefault((_norm(who), stat), {}).setdefault(bk["key"], {}).setdefault(float(o["point"]), {})
                at[side] = int(o["price"])
    return out


def add_kalshi(quotes: dict, kalshi: dict) -> dict:
    """Kalshi's rungs (oddsapi.props.parse_kalshi, prices after its fee) as the book 'kalshi'."""
    for key, rungs in (kalshi or {}).items():
        quotes.setdefault(key, {})[KALSHI] = rungs
    return quotes


def _book_close(qb: dict, line: float, side: str):
    """(the book's line nearest the pick's, its price for `side` at the pick's line or None)."""
    if not qb:
        return None, None
    at = qb.get(float(line)) or {}
    if at.get(side) is not None:
        return float(line), at[side]
    near = min(qb, key=lambda x: abs(x - float(line)))
    return near, None


def _main_line(qb: dict):
    """A book's main line in the main markets: the one with both sides priced, closest to even."""
    both = {ln: v for ln, v in qb.items() if v.get("over") is not None and v.get("under") is not None}
    if not both:
        return None
    return min(both, key=lambda ln: abs(implied(both[ln]["over"]) - implied(both[ln]["under"])))


def close_row(p: dict, q: dict, closed_at: str, minutes_to_tip: int) -> dict:
    """One pick's close from the quotes for its player and stat ({book: {line: {...}}})."""
    line, side = float(p["line"]), p["side"]
    bk, mk = book_key(p.get("book")), book_key(p.get("my_book"))
    r = {c: None for c in COLS}
    r.update({k: p.get(k) for k in ("date", "game_id", "athlete_id", "name", "stat", "side", "line", "price", "book",
                                    "my_price", "my_book")})
    r.update({"closed_at": closed_at, "minutes_to_tip": minutes_to_tip})
    r["close_book_line"], r["close_price"] = _book_close(q.get(bk) or {}, line, side)
    if mk:
        r["close_my_line"], r["close_my_price"] = _book_close(q.get(mk) or {}, line, side)
    pin = q.get(PINNACLE) or {}
    pl = _main_line(pin)
    if pl is not None:
        r.update({"pin_line": pl, "pin_over": pin[pl]["over"], "pin_under": pin[pl]["under"]})
        if pl == line:
            nv = proppicks.no_vig_power(pin[pl]["over"], pin[pl]["under"])
            r["pin_novig"] = round(nv if side == "over" else 1 - nv, 4)
    # the US books' close: every book (not Pinnacle, Kalshi or offshore) still quoting both sides at the pick's line
    from oddsapi.props import OFFSHORE, median_price
    us = {b: v for b, v in q.items() if b not in (PINNACLE, KALSHI) and b not in OFFSHORE}
    mains = [m for m in (_main_line(v) for v in us.values()) if m is not None]
    if mains:
        r["books_line"] = statistics.median(mains)
    at = [v[line] for v in us.values() if (v.get(line) or {}).get("over") is not None and (v.get(line) or {}).get("under") is not None]
    if at:
        o, u = median_price(a["over"] for a in at), median_price(a["under"] for a in at)
        nv = proppicks.no_vig_power(o, u)
        r.update({"books_n": len(at), "books_over": o, "books_under": u,
                  "books_novig": round(nv if side == "over" else 1 - nv, 4)})
    need = implied(p["price"])
    if r["pin_novig"] is not None:
        r["clv_pin"] = round(r["pin_novig"] - need, 4)
    if r["books_novig"] is not None:
        r["clv_books"] = round(r["books_novig"] - need, 4)
    if r["close_price"] is not None:
        r["price_move"] = round(implied(r["close_price"]) - need, 4)
    mp = p.get("my_price")
    if mp is not None and mp == mp:
        if r["pin_novig"] is not None:
            r["clv_pin_my"] = round(r["pin_novig"] - implied(mp), 4)
        if r["books_novig"] is not None:
            r["clv_books_my"] = round(r["books_novig"] - implied(mp), 4)
    return r


def closed_keys(path: Path | None = None) -> set:
    path = path or CLOSES
    if not path.exists():
        return set()
    c = pd.read_csv(path, dtype={"game_id": str, "athlete_id": str})
    return set(zip(c.date, c.game_id, c.athlete_id, c.stat, c.side, c.line.astype(float)))


def _key(p) -> tuple:
    return (p["date"], str(p["game_id"]), str(p["athlete_id"]), p["stat"], p["side"], float(p["line"]))


def frozen_games(day: str, tips: dict, now: datetime, path: Path | None = None) -> set[str]:
    """Games whose prop picks must not be replaced any more (fix H20, Dec 14, 2026): tipping within
    CLOSE_MINUTES or already tipped (tips: game id -> tip time, timezone-aware), or with a close row
    for `day`. Before this a build could re-pick a game after its close was read, leaving the close
    row with no pick (4 rows, Dec 5)."""
    out = {str(g) for g, t in tips.items() if t is not None and (t - now).total_seconds() <= CLOSE_MINUTES * 60}
    path = path or CLOSES
    if path.exists():
        c = pd.read_csv(path, dtype={"game_id": str}, usecols=["date", "game_id"])
        out |= set(c.game_id[c.date == day])
    return out


def open_picks(day: str, game_ids, closed: set) -> pd.DataFrame:
    """Today's picks for these games that have no close row yet."""
    if not proppicks.LOG.exists():
        return pd.DataFrame(columns=proppicks.COLS)
    lp = pd.read_csv(proppicks.LOG, dtype={"game_id": str, "athlete_id": str})
    lp = lp[(lp.date == day) & lp.game_id.isin({str(g) for g in game_ids})]
    if lp.empty:
        return lp
    return lp[[_key(p) not in closed for p in lp.to_dict("records")]]


def append(rows: list[dict], path: Path | None = None) -> None:
    path = path or CLOSES
    if not rows:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows, columns=COLS).to_csv(path, mode="a", header=not path.exists(), index=False)


def run(now: datetime, soon: pd.DataFrame) -> int:
    """soon: the pre-tip run's games (schedule rows in its window, with `et` the tip and the teams).
    Reads closes for games tipping within CLOSE_MINUTES with open picks. Returns rows written."""
    if not os.environ.get("ODDS_API_KEY"):
        return 0
    from oddsapi import client
    from oddsapi import props as oprops
    from .pipeline import TEAM_NAME
    day = now.date().isoformat()
    near = [x for x in soon.itertuples() if 0 < (x.et - now).total_seconds() <= CLOSE_MINUTES * 60]
    if not near:
        return 0
    picks = open_picks(day, [x.game_id for x in near], closed_keys())
    if picks.empty:
        print("prop closes: no open picks in games tipping within", CLOSE_MINUTES, "minutes")
        return 0
    events, _ = client.get(f"/sports/{client.SPORTS['nba']}/events")
    by_teams = oprops.event_ids(events)
    stamp = now.astimezone(timezone.utc).isoformat(timespec="seconds")
    rows = []
    for x in near:
        gp = picks[picks.game_id == str(x.game_id)]
        if gp.empty:
            continue
        home = TEAM_NAME.get(x.home_display_name, x.home_display_name)
        away = TEAM_NAME.get(x.away_display_name, x.away_display_name)
        eid = by_teams.get((home, away))
        mins = int((x.et - now).total_seconds() // 60)
        if not eid:
            print(f"prop closes: {away} at {home}: no Odds API event")
            continue
        stats = sorted(set(gp.stat))
        try:
            ev, _ = client.get(f"/sports/{client.SPORTS['nba']}/events/{eid}/odds", bookmakers=",".join(books_for(gp)),
                               markets=",".join(STAT_MARKET[s] for s in stats), oddsFormat="american")
            quotes = parse(ev)
        except Exception as e:
            print(f"prop closes: {away} at {home}: read failed:", repr(e))
            continue
        kal = gp[(gp.book.map(book_key) == KALSHI) | (gp.my_book.map(book_key) == KALSHI)]
        if len(kal):
            try:
                kev, _ = client.get(f"/sports/{client.SPORTS['nba']}/events/{eid}/odds", bookmakers=KALSHI,
                                    markets=",".join(STAT_MARKET[s] + "_alternate" for s in sorted(set(kal.stat))),
                                    oddsFormat="american")
                add_kalshi(quotes, oprops.parse_kalshi(kev))
            except Exception as e:
                print(f"prop closes: {away} at {home}: Kalshi not read:", repr(e))
        n0 = len(rows)
        for p in gp.to_dict("records"):
            p = {k: (None if isinstance(v, float) and v != v else v) for k, v in p.items()}
            q = quotes.get((oprops._norm(p["name"]), p["stat"])) or {}
            rows.append(close_row(p, q, stamp, mins))
        got = sum(1 for r in rows[n0:] if r["close_price"] is not None)
        pin = sum(1 for r in rows[n0:] if r["pin_novig"] is not None)
        print(f"prop closes: {away} at {home}, {mins} min to tip: {len(rows) - n0} picks, "
              f"{got} with the same book's close, {pin} with Pinnacle's")
    append(rows)
    return len(rows)


def summary(m: pd.DataFrame) -> dict:
    """CLV of graded or open picks with a close row: mean and standard error, in points of chance."""
    def stat(col):
        v = m[col].dropna() if col in m else pd.Series(dtype=float)
        if not len(v):
            return {"n": 0}
        se = float(v.std(ddof=1) / len(v) ** 0.5) if len(v) > 1 else None
        return {"n": int(len(v)), "mean_pts": round(100 * float(v.mean()), 2),
                "se_pts": round(100 * se, 2) if se is not None else None,
                "beat_pct": round(100 * float((v > 0).mean()), 1)}
    return {"vs_pinnacle": stat("clv_pin"), "vs_books": stat("clv_books"), "same_book_move": stat("price_move"),
            "my_price_vs_pinnacle": stat("clv_pin_my"), "my_price_vs_books": stat("clv_books_my")}


def coverage(day: str | None = None) -> pd.DataFrame:
    """Per game: picks, picks with a close row, and when it was read."""
    if not proppicks.LOG.exists():
        return pd.DataFrame(columns=["date", "game_id", "picks", "closed", "closed_at"])
    lp = pd.read_csv(proppicks.LOG, dtype={"game_id": str, "athlete_id": str})
    if day:
        lp = lp[lp.date == day]
    keys = closed_keys()
    lp["closed"] = [_key(p) in keys for p in lp.to_dict("records")]
    out = lp.groupby(["date", "game_id"]).agg(picks=("stat", "size"), closed=("closed", "sum")).reset_index()
    if CLOSES.exists():
        c = pd.read_csv(CLOSES, dtype={"game_id": str})
        out = out.merge(c.groupby(["date", "game_id"]).closed_at.max().reset_index(), on=["date", "game_id"], how="left")
    else:
        out["closed_at"] = None
    return out


if __name__ == "__main__":
    import sys
    since = sys.argv[1] if len(sys.argv) > 1 else None
    cv = coverage()
    if since:
        cv = cv[cv.date >= since]
    print(cv.to_string(index=False))
    print(f"{int(cv.closed.sum())} of {int(cv.picks.sum())} picks closed; "
          f"{int((cv.closed == cv.picks).sum())} of {len(cv)} games fully closed")
