"""Sharp-price spreads: a US-regulated book's NBA spread that is off Pinnacle's fair price.

Pinnacle is the sharpest book. Its two prices give a no-vig chance that the home side covers at its
line, which sets the market's expected margin m (normal, sd SD points). That prices any other line:
P(home covers at spread s) = Phi((m + s) / SD). A flag is a regulated book whose line and price beat
that by MIN_EV or more.

On past lines (experiments/sharp_price.py, 2024-26, 11 AM reads; docs/sharp_price_test.json), at the
2% bar used here: 39 of 2,195 games, won 53.8%, +2.5% +/- 15.4%, beat the closing line 59% of the
time. The page quotes the row for MIN_EV from that file (backtest_text), never a hard-coded figure:
until Dec 14, 2026 it quoted the 0%+ row (145 bets, +9.4%) for the 2% filter (fix H22, finding bb F-07).

Ryan bets at DraftKings, FanDuel and Kalshi (MY_BOOKS, as proppicks; Kalshi has no NBA spreads here).
Every book is still flagged and shown; a flag elsewhere is marked "Not your book", and the record is
split by where he bets (grade).

The pre-tip loop (pretip.py) reads one call per run with Pinnacle and nine US books named (the
same 1 credit as a whole region), logs flags to docs/lines/nba_sharp.csv, and grade() writes
docs/nba/sharp.json: tonight's flags and the record (first flag of each game), with closing-line value.

The flags are tracked, not bets (decision I17, Dec 22, 2026): `status` is "tracked" until release() passes,
and the record's `clv_pin` grades each flag at Pinnacle's last logged line before tip (pin_closes).
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from statistics import NormalDist

import numpy as np
import pandas as pd

from oddsapi import books

ROOT = Path(__file__).resolve().parent.parent
LOG = ROOT / "docs" / "lines" / "nba_sharp.csv"
CLOSES = ROOT / "docs" / "lines" / "circa"     # Pinnacle's logged lines, the close these are graded on
OUT = ROOT / "docs" / "nba" / "sharp.json"
TEST = ROOT / "docs" / "sharp_price_test.json"
MY_BOOKS = books.my_names()                      # same as proppicks.MY_BOOKS (fix H22; F19: oddsapi.books)
BOOKS = ["pinnacle", "draftkings", "fanduel", "betmgm", "williamhill_us", "betrivers", "fanatics", "espnbet",
         "hardrockbet", "ballybet"]
NAMES = {"draftkings": "DraftKings", "fanduel": "FanDuel", "betmgm": "BetMGM", "williamhill_us": "Caesars",
         "betrivers": "BetRivers", "fanatics": "Fanatics", "espnbet": "ESPN BET", "hardrockbet": "Hard Rock",
         "ballybet": "Bally Bet"}
SD = 12.5
MIN_EV = 0.02
RELEASE_N = 50     # flags at his books with a Pinnacle close before the release rule can pass (I17)
N = NormalDist()
COLS = ["fetched_at", "game_id", "home", "away", "minutes_to_tip", "side", "team", "spread", "price", "book",
        "pin_spread", "pin_home_price", "pin_away_price", "fair", "ev"]


def _dec(p):
    return 1 + (p / 100 if p > 0 else 100 / -p)


def fetch():
    from oddsapi import client
    js, _ = client.get(f"/sports/{client.SPORTS['nba']}/odds", bookmakers=",".join(BOOKS), markets="spreads",
                       oddsFormat="american")
    return js


def _quotes(e):
    """[(book, home spread (Odds API sign: - = home favored), home price, away price)]."""
    out = []
    for bk in e.get("bookmakers", []):
        for m in bk.get("markets", []):
            if m.get("key") != "spreads":
                continue
            o = {x["name"]: x for x in m.get("outcomes", []) if x.get("point") is not None}
            h, a = o.get(e["home_team"]), o.get(e["away_team"])
            if h and a:
                out.append((bk["key"], float(h["point"]), int(h["price"]), int(a["price"])))
    return out


def consensus(js):
    """{(home, away): (median home spread in our sign, + = home favored; books)} like pretip.odds_spreads."""
    import statistics
    out = {}
    for e in js:
        q = _quotes(e)
        if q:
            out[(e["home_team"], e["away_team"])] = (statistics.median(-x[1] for x in q), len(q))
    return out


def flags(js, games, now_iso):
    """games: {(home, away): (game_id, minutes_to_tip)}. Returns rows for every regulated quote with
    EV >= MIN_EV against Pinnacle's fair price."""
    rows = []
    for e in js:
        key = (e["home_team"], e["away_team"])
        if key not in games:
            continue
        q = _quotes(e)
        pin = [x for x in q if x[0] == "pinnacle"]
        if not pin:
            continue
        _, ps, ph, pa = pin[0]
        a, b = 1 / _dec(ph), 1 / _dec(pa)
        fair_home = min(max(a / (a + b), 1e-4), 1 - 1e-4)
        m = SD * N.inv_cdf(fair_home) - ps
        gid, mins = games[key]
        for book, s, hp, ap in q:
            if book == "pinnacle":
                continue
            for side, team, price, p in (("home", e["home_team"], hp, N.cdf((m + s) / SD)),
                                         ("away", e["away_team"], ap, 1 - N.cdf((m + s) / SD))):
                ev = p * _dec(price) - 1
                if ev >= MIN_EV:
                    rows.append({"fetched_at": now_iso, "game_id": gid, "home": e["home_team"], "away": e["away_team"],
                                 "minutes_to_tip": mins, "side": side, "team": team,
                                 "spread": s if side == "home" else -s, "price": price, "book": NAMES.get(book, book),
                                 "pin_spread": ps, "pin_home_price": ph, "pin_away_price": pa,
                                 "fair": round(p, 3), "ev": round(ev, 3)})
    return rows


def log(rows):
    if not rows:
        return 0
    LOG.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows, columns=COLS).to_csv(LOG, mode="a", header=not LOG.exists(), index=False)
    return len(rows)


def best(rows):
    """The best quote for each game and side, highest EV first. `mine` says whether it is at one of
    Ryan's books; when it isn't, the best of his books' quotes that also clears the bar rides along
    as my_book / my_spread / my_price / my_ev (none when no book of his clears it)."""
    rows = sorted(rows, key=lambda r: -r["ev"])
    seen, out, mine = set(), [], {}
    MY_BOOKS = books.my_names()
    for r in rows:
        k = (r["game_id"], r["side"])
        if r["book"] in MY_BOOKS and k not in mine:
            mine[k] = r
        if k not in seen:
            seen.add(k)
            out.append(dict(r, mine=r["book"] in MY_BOOKS))
    for r in out:
        m = mine.get((r["game_id"], r["side"]))
        if not r["mine"] and m:
            r.update(my_book=m["book"], my_spread=m["spread"], my_price=m["price"], my_ev=m["ev"])
    return out


def backtest_text(test_path=None, min_ev=None):
    """The past-lines result for the bar in use, read from docs/sharp_price_test.json."""
    t = json.loads(Path(test_path or TEST).read_text()) if Path(test_path or TEST).exists() else {}
    bar = round(100 * (MIN_EV if min_ev is None else min_ev))
    r = t.get(f"ev {bar}%+")
    if not r:
        return f"Past lines: no backtest row for the {bar}% bar."
    roi = 100 * r["roi"]
    return (f"Past lines, 2024-26, at the {bar}% bar used here: {r['n']} bets, {100 * r['win']:.1f}%, "
            f"{'+' if roi >= 0 else '−'}{abs(roi):.1f}% ± {100 * r['roi_se']:.1f}%; beat the closing line "
            f"{r['beat_close_pct']:.0f}% of the time, at any US book"
            + ("; too few bets to tell from zero." if abs(r["roi"]) < r["roi_se"] else "."))


def update_tonight(rows, now_iso):
    """Every pre-tip run: this run's flags (possibly none) replace tonight's list in sharp.json."""
    out = json.loads(OUT.read_text()) if OUT.exists() else {"record": None}
    out.update({"read_at": now_iso, "tonight": best(rows)})
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, indent=1, default=float))


def grade(season, pretip_log):
    """First flag of each game (its best quote at that read), graded on the final margin and against
    the last consensus line logged before tip."""
    from . import data
    prev = json.loads(OUT.read_text()) if OUT.exists() else {}
    out = {"generated": datetime.now().date().isoformat(), "read_at": prev.get("read_at"),
           "tonight": prev.get("tonight", []), "record": None,
           "backtest": backtest_text(), "my_books": list(books.my_names())}
    if not LOG.exists():
        OUT.write_text(json.dumps(out, indent=1))
        return out
    lg = pd.read_csv(LOG, dtype={"game_id": str}).sort_values(["fetched_at", "ev"], ascending=[True, False])
    res = data.games(season)[["game_id", "margin"]].assign(game_id=lambda d: d.game_id.astype(str))
    first = lg.drop_duplicates("game_id", keep="first")
    closes = pin_closes()
    kept = {"first": []}                          # the graded flags, kept as rows (F34, nbamodel/gradelog.py)
    rec = _record(first, res, pretip_log, closes, kept["first"])
    if rec:
        # where Ryan bets (fix H22): the first flag at DraftKings/FanDuel/Kalshi in each game, and the
        # games flagged only at other books; together they cover every graded game once
        at_mine = lg[books.mine_mask(lg.book, lg.fetched_at)].drop_duplicates("game_id", keep="first")   # as of each flag's day (F19)
        other = first[~first.game_id.isin(at_mine.game_id)]
        kept["mine"] = []
        rec["by_books"] = {"mine": _record(at_mine, res, pretip_log, closes, kept["mine"]), "other": _record(other, res, pretip_log, closes)}
    out["record"] = rec
    out["status"], out["release"] = release(rec)
    OUT.write_text(json.dumps(out, indent=1, default=float))
    try:
        from . import gradelog
        print(f"sharp grades stored: {gradelog.sharp({k: v[0] for k, v in kept.items() if v}, LOG.parent)} new")
    except Exception as e:                        # never stops the record
        print("sharp grades not stored:", repr(e))
    return out


def pin_closes(root=None):
    """Pinnacle's last logged spread before tip for each game, from the Circa/Pinnacle log
    (oddsapi/circa_log.py, about every 30 minutes until a few minutes before tip; no credits here).
    The log stores a side only when its line or price changed, so each side is carried forward.
    Columns: home, away, tip, pc_spread (home, Odds API sign), pc_home_price, pc_away_price."""
    cols = ["home", "away", "tip", "pc_spread", "pc_home_price", "pc_away_price"]
    parts = [pd.read_csv(f) for f in sorted(Path(root or CLOSES).glob("nba_????-??.csv"))]
    if not parts:
        return pd.DataFrame(columns=cols)
    d = pd.concat(parts, ignore_index=True)
    d = d[(d.book == "pinnacle") & (d.market == "spreads")].copy()
    d["tip"] = pd.to_datetime(d.commence, utc=True)
    d["at"] = pd.to_datetime(d.snapshot, utc=True)
    # a moved tip time gets new rows only for the prices that changed: use the game's last known tip
    d["tip"] = d.sort_values("at").groupby("event_id").tip.transform("last")
    d = d[d["at"] < d.tip].sort_values("at").drop_duplicates(["event_id", "side"], keep="last")
    h, a = d[d.side == "home"].set_index("event_id"), d[d.side == "away"].set_index("event_id")
    x = h.join(a[["line", "price"]], rsuffix="_a", how="inner")
    x = x[(x.line + x.line_a).abs() < 1e-9]              # both sides of the same number
    return x.rename(columns={"line": "pc_spread", "price": "pc_home_price", "price_a": "pc_away_price"})[cols].reset_index(drop=True)


def cover_chance(spread, side, pin_spread, pin_home_price, pin_away_price):
    """The chance a side covers its own spread at Pinnacle's no-vig line (same maths as flags)."""
    a, b = 1 / _dec(pin_home_price), 1 / _dec(pin_away_price)
    m = SD * N.inv_cdf(min(max(a / (a + b), 1e-4), 1 - 1e-4)) - pin_spread
    return N.cdf((m + spread) / SD) if side == "home" else 1 - N.cdf((m - spread) / SD)


def close_value(x, closes):
    """Value per $1 of each flag (its own spread and price) at Pinnacle's close; NaN with no close."""
    out = []
    for r in x.itertuples():
        tip = pd.Timestamp(r.fetched_at) + pd.Timedelta(minutes=int(r.minutes_to_tip))
        q = closes[(closes.home == r.home) & (closes.away == r.away)] if len(closes) else closes
        q = q[(q.tip - tip).abs() < pd.Timedelta(hours=6)] if len(q) else q
        if not len(q):
            out.append(np.nan)
            continue
        c = q.iloc[-1]
        out.append(cover_chance(r.spread, r.side, c.pc_spread, c.pc_home_price, c.pc_away_price) * _dec(r.price) - 1)
    return np.array(out, dtype=float)


def release(rec):
    """(status, release): "tracked" until the CLV of the flags at his books against Pinnacle's close is
    above zero by at least 1 standard error on RELEASE_N+ flags; then "bets". Read at every grade."""
    c = (((rec or {}).get("by_books") or {}).get("mine") or {}).get("clv_pin") or {}
    n, mean, se = c.get("n") or 0, c.get("mean"), c.get("se")
    ok = n >= RELEASE_N and mean is not None and se is not None and mean - se > 0
    return ("bets" if ok else "tracked"), {"n": n, "mean": mean, "se": se, "need": RELEASE_N}


def _record(first, res, pretip_log, closes=None, keep=None):
    """W-L-P, units, return and closing-line value for one flag per game (first: the flags to grade).
    keep: a list that gets the graded flags themselves, one row each (F34)."""
    x = first.merge(res, on="game_id")
    rec = None
    if len(x):
        cover = x.margin + np.where(x.side == "home", x.spread, -x.spread)       # home margin + home handicap
        r = np.where(x.side == "home", np.sign(cover), -np.sign(cover))
        x["profit"] = np.where(r > 0, x.price.map(_dec) - 1, np.where(r < 0, -1.0, 0.0))
        x["res"] = r
        rec = {"bets": int(len(x)), "w": int((r > 0).sum()), "l": int((r < 0).sum()), "p": int((r == 0).sum()),
               "units": round(float(x.profit.sum()), 2), "roi": round(100 * float(x.profit.mean()), 1)}
        if pretip_log is not None and len(pretip_log):
            close = pretip_log.dropna(subset=["line"]).sort_values("fetched_at").groupby("game_id").line.last()   # + = home favored
            c = x.join(close.rename("close"), on="game_id").dropna(subset=["close"])
            if len(c):
                # points gained on the bettor's handicap: the close is + = home favored, so the home
                # handicap at the close is -close and the away handicap is +close
                clv = np.where(c.side == "home", c.spread + c.close, c.spread - c.close)
                rec["avg_clv_pts"] = round(float(np.mean(clv)), 2)
                rec["beat_close_pct"] = round(100 * float(np.mean(clv > 0)), 1)
        if closes is not None:
            v = close_value(x, closes)
            x["clv_pin"] = v
            v = 100 * v[~np.isnan(v)]
            rec["clv_pin"] = {"n": int(len(v)), "mean": round(float(v.mean()), 2) if len(v) else None,
                              "se": round(float(v.std(ddof=1) / len(v) ** 0.5), 2) if len(v) > 1 else None,
                              "beat_pct": round(100 * float((v > 0).mean()), 1) if len(v) else None}
        if keep is not None:
            keep.append(x)
    return rec
