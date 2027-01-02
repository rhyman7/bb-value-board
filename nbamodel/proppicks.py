"""Tonight's prop picks: bets where the chance of winning beats the best US-regulated price.

The chance blends the model with the market (docs/nba/prop_dist.json): the model's own chance,
from its projection (nbamodel/propprob.py), gets weight w and the market's no-vig chance (from the
consensus prices) gets 1 - w. The model alone is overconfident, and w = 0.3 fit best on 2023-24 past
props. Edge = chance x decimal price - 1 at the best regulated book's price. A pick needs MIN_EDGE.

Backtest (experiments/props_value.py, 2024-25 and 2025-26): betting every positive-edge side broke
even, +0.1% +/- 2.6% over 1,541 bets. So these are tracked, not proven.

Logged to docs/lines/nba_prop_picks.csv (a later run the same day replaces that day's picks) and
graded every morning into docs/nba/prop_picks.json with tonight's list. Closing prices are read by
the pre-tip loop (nbamodel/prop_close.py, fix B6) into docs/lines/nba_prop_closes.csv; the record's
`clv` block summarises them.

Since Dec 13, 2026 (decision H-D4, fix H-D4a) the page shows them as "Tracked props", not picks:
`status` is "tracked" until `release_stat` (CLV at his books' price against Pinnacle, game-clustered)
is above 0 by 1 SE on RELEASE_N+ picks with a close; then "picks", and the pick layout returns.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from oddsapi import books

from . import propprob
from .players import NBA, STATS

ROOT = Path(__file__).resolve().parent.parent
LOG = ROOT / "docs" / "lines" / "nba_prop_picks.csv"
OUT = ROOT / "docs" / "nba" / "prop_picks.json"
COLS = ["date", "game_id", "athlete_id", "name", "team", "opp", "stat", "side", "line", "price", "book", "chance",
        "model_chance", "market_chance", "edge", "projection", "my_price", "my_book", "my_edge",
        "first_seen"]   # first_seen: UTC time the pick first appeared (decision I13, Dec 19, 2026); blank before
MY_BOOKS = books.my_names()                      # where Ryan bets props NOW; every book is still shown, marked (Dec 3, 2026).
                                                 # F19: Kalshi drops out from oddsapi.books.KALSHI_UNTIL (None today).
                                                 # A Kalshi price is after its fee (oddsapi.props.kalshi_net)
BOOKS = {"draftkings": "DraftKings", "fanduel": "FanDuel", "betmgm": "BetMGM", "williamhill_us": "Caesars",
         "betrivers": "BetRivers", "fanatics": "Fanatics", "espnbet": "ESPN BET", "hardrockbet": "Hard Rock",
         "ballybet": "Bally Bet", "pointsbetus": "PointsBet", "unibet_us": "Unibet", "betparx": "betPARX",
         "circasports": "Circa", "kalshi": "Kalshi"}


# The page's blurb. It quoted only the every-positive-edge result (+0.1%) until Dec 3, 2026, though
# a pick needs 3%+; the bars either side of that are quoted now, with the blend against the market
# (docs/nba/props_value.json, blend.value_bets_test_2025_26 and blend.test_logloss).
BACKTEST_NOTE = ("Past props, 2024-25 and 2025-26: betting every side with a 2%+ claimed edge returned −1.2% ± 3.2% over 994 bets, "
                 "and 4%+ returned −3.0% ± 4.3% over 585. The blend scored slightly worse than the market's own number "
                 "(log loss 0.6871 against 0.6859). Tracked, not proven.")


def _dec(p):
    return 1 + (p / 100 if p > 0 else 100 / -p)


def no_vig_power(over, under) -> float:
    """The market's chance of the over with the books' margin removed by the power method: the k
    with a^k + b^k = 1, as the football boards do it. Dividing each side by their sum (the method
    here until Dec 3, 2026) leaves too much of the margin on the favourite, so it overstated long
    underdogs by 1.6 to 2.4 points on basketball moneylines (outside review F-09). Even prices are
    unchanged."""
    a, b = 1 / _dec(over), 1 / _dec(under)
    lo, hi = 0.2, 5.0
    for _ in range(60):
        k = (lo + hi) / 2
        if a ** k + b ** k > 1:
            lo = k
        else:
            hi = k
    return a ** ((lo + hi) / 2)


def params():
    d = json.loads(propprob.PARAMS.read_text())
    return d["k"], d["w"], d["min_edge"]


def picks(day, todays):
    """todays: {game_id: {"home": [player rows], "away": [...]}} with row["props"] attached."""
    k, w, min_edge = params()
    rows = []
    for gid, e in todays.items():
        for side in ("home", "away"):
            for r in e.get(side, []):
                for s, p in (r.get("props") or {}).items():
                    if s not in STATS or not p.get("best_over") or not p.get("best_under") or not p.get("over") or not p.get("under"):
                        continue
                    po, pu, pp = (float(v[0]) for v in propprob.chances(np.array([r[s]]), np.array([p["line"]]), k[s]))
                    model = po / max(1 - pp, 1e-9)                       # chance of over, given no push
                    market = no_vig_power(p["over"], p["under"])
                    ch = w * model + (1 - w) * market
                    for sd, c, price, book in (("over", ch, p["best_over"], p.get("best_over_book")),
                                               ("under", 1 - ch, p["best_under"], p.get("best_under_book"))):
                        # a push returns the stake: on a whole-number line the edge is smaller by the
                        # chance of a push (propprob.edge). It was computed as if a push could not happen.
                        ev = propprob.edge(c * (1 - pp), pp, _dec(price))
                        mp, mb = p.get(f"mine_{sd}"), p.get(f"mine_{sd}_book")      # the same bet at DraftKings or FanDuel
                        if ev >= min_edge:
                            rows.append({"date": day.isoformat(), "game_id": str(gid), "athlete_id": r["id"], "name": r["name"],
                                         "team": r["team"], "opp": r["opp"], "stat": s, "side": sd, "line": p["line"],
                                         "price": int(price), "book": BOOKS.get(book, book), "chance": round(c, 3),
                                         "model_chance": round(model if sd == "over" else 1 - model, 3),
                                         "market_chance": round(market if sd == "over" else 1 - market, 3),
                                         "edge": round(ev, 3), "projection": round(float(r[s]), 1),
                                         "my_price": int(mp) if mp else None, "my_book": BOOKS.get(mb, mb) if mp else None,
                                         "my_edge": round(propprob.edge(c * (1 - pp), pp, _dec(mp)), 3) if mp else None})
    return sorted(rows, key=lambda x: -x["edge"])


def log(day, rows, game_ids, frozen=frozenset(), now=None):
    """Replace the picks for the games in this run (all still to tip); picks for other games stay.
    `frozen` (fix H20, Dec 14, 2026; prop_close.frozen_games): games inside their close window or
    already closed keep the picks they have, and new rows for them are dropped, so a close row
    never loses its pick."""
    frozen = {str(g) for g in frozen}
    replace = {str(g) for g in game_ids} - frozen
    rows = [r for r in rows if str(r["game_id"]) not in frozen]
    new = pd.DataFrame(rows, columns=COLS)
    stamp = (now or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%MZ")
    if LOG.exists():
        old = pd.read_csv(LOG, dtype={"game_id": str, "first_seen": str})
        if "first_seen" not in old:
            old["first_seen"] = None
        old = relabel_books(old)
        gone = (old.date == day.isoformat()) & old.game_id.isin(replace)
        # decision I13 (Dec 19, 2026): a pick a later run logs again keeps the time it first appeared;
        # rows logged before the column existed keep a blank rather than a time that isn't theirs
        seen = {_pick_key(r): r["first_seen"] for _, r in old[gone].iterrows()}
        new["first_seen"] = [seen.get(_pick_key(r), stamp) for _, r in new.iterrows()]
        new = pd.concat([old[~gone], new], ignore_index=True)
    else:
        new["first_seen"] = stamp
    LOG.parent.mkdir(parents=True, exist_ok=True)
    new.to_csv(LOG, index=False)
    return len(rows)


def _pick_key(r) -> tuple:
    """One pick: the same bet on the same night (a new line is a new pick)."""
    return (str(r["date"]), str(r["game_id"]), str(int(float(r["athlete_id"]))), str(r["stat"]), str(r["side"]),
            float(r["line"]))


def relabel_books(lg: pd.DataFrame) -> pd.DataFrame:
    """Book names as the page shows them. Before the feed's keys were mapped (late Nov 2026) 25 picks,
    Nov 20-29, were logged with Circa's feed key "circasports" (decision I13, Dec 19, 2026: a one-time
    relabel of the `book` field only; price, result and grade unchanged). Idempotent: once relabelled
    nothing matches, so later runs change nothing."""
    for c in ("book", "my_book"):
        if c in lg:
            lg[c] = lg[c].map(lambda b: BOOKS.get(b, b) if isinstance(b, str) else b)
    return lg


# Decision H-D4 (Dec 13, 2026, Ryan; fix H-D4a): the picks close about 2 points of chance worse than
# Pinnacle at his books' price, so they are shown as "Tracked props", not picks, until this is met:
# CLV at his books' price against Pinnacle's no-vig close (clv_pin_my), clustered by game, above 0
# by at least 1 standard error over RELEASE_N or more picks with a close. Set before more data came in.
RELEASE_N = 100
RELEASE_RULE = (f"Shown as picks again only when, at {books.books_text()}'s price, they beat Pinnacle's "
                "closing price by more than 1 standard error over 100 or more picks with a close.")


def release_stat(j: pd.DataFrame) -> dict:
    """j: logged picks joined to their close rows. Mean and game-clustered SE of clv_pin_my, in points."""
    v = j[j["clv_pin_my"].notna()] if "clv_pin_my" in j else j.iloc[0:0]
    n = len(v)
    out = {"n": int(n), "need": RELEASE_N, "rule": RELEASE_RULE, "mean_pts": None, "se_pts": None, "beat_pct": None,
           "released": False}
    if not n:
        return out
    g = v.groupby(v["game_id"].astype(str))["clv_pin_my"].agg(["sum", "count"])
    mu = float(g["sum"].sum() / n)
    G = len(g)
    se = float(np.sqrt(G / (G - 1) * ((g["sum"] - mu * g["count"]) ** 2).sum()) / n) if G > 1 else None
    out.update(mean_pts=round(100 * mu, 2), se_pts=round(100 * se, 2) if se is not None else None,
               beat_pct=round(100 * float((v["clv_pin_my"] > 0).mean()), 1),
               released=bool(n >= RELEASE_N and se is not None and mu - se > 0))
    return out


# Decision I13 (Dec 19, 2026, Ryan; fix I13a): a stop rule set beside the release rule. While the
# release stat, on every pick with a close, is below 0 by more than 2 SE over STOP_N or more picks,
# they are "stopped": not shown on the board or the matchup PDF, still logged, closed and graded.
# Once stopped (`stopped_since` in prop_picks.json), only picks dated after that day count, and they
# are shown as picks again only if the release rule passes on them; until then, or if it falls back,
# they stay stopped. The bars were set before the numbers that follow them.
STOP_N = 200
STOP_RULE = (f"Stopped while, at {books.books_text()}'s price, they close worse than Pinnacle's closing "
             "price by more than 2 standard errors over 200 or more picks with a close. Once stopped, they come "
             "back only if picks made after the stop beat Pinnacle's close by more than 1 standard error over "
             "100 or more picks with a close.")


def stop_hit(st: dict) -> bool:
    """The stop rule on a release_stat result (points, rounded as written to the file)."""
    return bool(st.get("n", 0) >= STOP_N and st.get("se_pts") is not None and st["mean_pts"] + 2 * st["se_pts"] < 0)


def prop_status(j: pd.DataFrame, day: str, prev: dict | None) -> dict:
    """status, release, stop and stopped_since for prop_picks.json. j: picks joined to their close rows;
    day: the grade date (YYYY-MM-DD); prev: the file the last grade wrote (or None)."""
    since = (prev or {}).get("stopped_since")
    allstat = release_stat(j)
    stop = {"n": allstat["n"], "need": STOP_N, "rule": STOP_RULE, "mean_pts": allstat["mean_pts"],
            "se_pts": allstat["se_pts"], "beat_pct": allstat["beat_pct"], "hit": stop_hit(allstat)}
    if not since and stop["hit"]:
        since = day
    if since:
        after = release_stat(j[j["date"].astype(str) > since] if len(j) else j)
        return {"status": "picks" if after["released"] else "stopped", "release": after, "stop": stop,
                "stopped_since": since}
    return {"status": "picks" if allstat["released"] else "tracked", "release": allstat, "stop": stop,
            "stopped_since": None}


def _record(x):
    n = len(x)
    if not n:
        return {"picks": 0}
    w, l, p = int((x.res > 0).sum()), int((x.res < 0).sum()), int((x.res == 0).sum())
    return {"picks": n, "w": w, "l": l, "p": p, "units": round(float(x.profit.sum()), 2),
            "roi": round(100 * float(x.profit.mean()), 1),
            # what the cards said against what happened: the blend's average chance, the market's own
            # no-vig chance for the same picks, and the share that won
            "said": round(float(x.chance.mean()), 3), "market": round(float(x.market_chance.mean()), 3),
            "won": round(w / (w + l), 3) if w + l else None}


def _clustered(x: pd.DataFrame, col: str) -> float | None:
    """Return per unit and its standard error clustered by game (fix G10)."""
    n = len(x)
    g = x.groupby(x["game_id"].astype(str))[col].agg(["sum", "count"])
    G = len(g)
    if n == 0 or G < 2:
        return None
    mu = g["sum"].sum() / n
    return float(np.sqrt(G / (G - 1) * ((g["sum"] - mu * g["count"]) ** 2).sum()) / n)


def _record_my_price(x: pd.DataFrame) -> dict:
    """Fix G10 (Dec 16, 2026): the record graded at Ryan's own price (my_price: DraftKings, FanDuel or
    Kalshi's price for the same bet), for the picks his books quote. The by_books rows grade at the
    best price and only say where that best price was."""
    x = x[x["my_price"].notna()].copy()
    if not len(x):
        return {"picks": 0}
    x["profit"] = np.where(x.res > 0, x.my_price.astype(float).map(_dec) - 1, np.where(x.res < 0, -1.0, 0.0))
    r = _record(x)
    se = _clustered(x, "profit")
    r.update(roi_se=round(100 * se, 1) if se is not None else None, games=int(x["game_id"].astype(str).nunique()))
    return r


def grade(season, day, tonight, store=False):
    """Grade logged picks against the box scores; write tonight's list and the record. store: also keep each
    grade as a row (nbamodel/gradelog.py); the board build only, so the pre-tip loop never writes the file."""
    # tonight's rows come back from the CSV, where a pick with no DraftKings or FanDuel price has
    # blanks: blanks become null, or the strict JSON write below would fail and drop the whole file
    tonight = [{k: (None if isinstance(v, float) and np.isnan(v) else v) for k, v in r.items()} for r in tonight]
    out = {"generated": day.isoformat(), "tonight": tonight, "record": None, "min_edge": params()[2], "my_books": list(books.my_names()),
           "method": "Blend = 30% model + 70% market (no vig, power method); a pick needs a 3%+ claimed edge at the best US-regulated price.",
           "backtest": BACKTEST_NOTE, "status": "tracked", "release": release_stat(pd.DataFrame())}
    prev = None                         # decision I13: the last grade's file carries stopped_since
    if OUT.exists():
        try:
            prev = json.loads(OUT.read_text())
        except ValueError:
            prev = None
    if prev and prev.get("stopped_since"):      # a grade with no closes to read never un-stops them
        out.update(status="stopped", stopped_since=prev["stopped_since"])
    if LOG.exists():
        lg = pd.read_csv(LOG, dtype={"game_id": str})
        b = NBA.box(season, refresh=False)
        b = b.melt(id_vars=["game_id", "athlete_id"], value_vars=STATS, var_name="stat", value_name="actual")
        b["game_id"] = b.game_id.astype(str)
        m = lg.merge(b, on=["game_id", "athlete_id", "stat"], how="inner")
        if len(m):
            m["res"] = np.where(m.side == "over", np.sign(m.actual - m.line), np.sign(m.line - m.actual))
            m["profit"] = np.where(m.res > 0, m.price.map(_dec) - 1, np.where(m.res < 0, -1.0, 0.0))
            if store:                            # F34 (Jan 2, 2027); never stops the record
                try:
                    from . import gradelog
                    print(f"prop grades stored: {gradelog.props(m, LOG.parent)} new")
                except Exception as e:
                    print("prop grades not stored:", repr(e))
            last = m.date.max()
            mine = books.mine_mask(m.book, m.date)        # his books as of each pick's own day (F19)
            out["record"] = {"season": _record(m), "last_night": _record(m[m.date == last]), "last_night_date": last,
                             "by_books": {"mine": _record(m[mine]), "other": _record(m[~mine])},
                             "by_my_price": _record_my_price(m),
                             "by_my_price_bar": _record_my_price(m[m["my_edge"].astype(float) >= out["min_edge"]]),
                             "by_stat": {s: _record(g) for s, g in m.groupby("stat")},
                             "last_night_picks": m[m.date == last][["name", "team", "stat", "side", "line", "price", "book",
                                                                   "edge", "actual", "res"]].to_dict("records")}
    try:                                    # fix B6: closing line value of every pick with a close row
        from . import prop_close
        if prop_close.CLOSES.exists() and LOG.exists():
            c = pd.read_csv(prop_close.CLOSES, dtype={"game_id": str, "athlete_id": str})
            lg = pd.read_csv(LOG, dtype={"game_id": str, "athlete_id": str})
            k = ["date", "game_id", "athlete_id", "stat", "side", "line"]
            c = c.drop_duplicates(k, keep="first")
            j = lg.merge(c[k + ["clv_pin", "clv_books", "price_move", "clv_pin_my", "clv_books_my"]], on=k, how="inner")
            if len(j):
                out["clv"] = {"picks": int(len(lg)), "with_close": int(len(j)), "since": str(c.date.min()),
                              **prop_close.summary(j)}
                out.update(prop_status(j, day.isoformat(), prev))
    except Exception as e:
        print("prop picks CLV not summarised:", repr(e))
    OUT.write_text(json.dumps(out, indent=1, allow_nan=False, default=float))
    return out
