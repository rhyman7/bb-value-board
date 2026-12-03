"""Tests T3-T5 of the Nov 29, 2026 backfill plan (Project doc claude/plan-5m-backfill-tests-2026-11-29.md;
rules written there before the data was read). Lines: data/odds/<league>_<season>.csv.gz (11 AM ET),
<league>_<season>_n.csv.gz (9 PM ET the evening before) and <league>_pinnacle_all.csv.gz (Pinnacle,
11 AM). Models: the walk-forward backtests as they stand (NBA without injury hindsight, which is what
the model knew before tip; college as is), fitted on earlier seasons only.

T3  college model against the 11 AM consensus, 2023-24 to 2025-26 (no ESPN lines exist for these):
    bet signal only if 5+ and 6+ points off are both above 52.4% with return above 0 by 2 SE, and
    both positive at Pinnacle's price.
T4  sharp price: the best US-regulated price against Pinnacle's no-vig number (spreads sd 12.5;
    totals sd fitted on 2024-25 + 2025-26 only and frozen before 2020-21 to 2023-24 are read).
    Strategy only if EV 2%+ return and closing line value are both above 0 by 2 SE on 2020-21 to
    2023-24, per market. College reported.
T5  openers: the model against the night-before consensus, 2+ and 3+ off. Signal only if above
    52.4% with return above 0 by 2 SE on the unseen seasons (NBA 2020-21 to 2023-24; college
    2020-21, 2023-24 to 2025-26) and positive on the seen ones.

    python -m experiments.backfill_5m_tests --nba /path/nba_bt.pkl --cbb /path/cbb_bt.pkl
"""
from __future__ import annotations

import argparse
import gzip
import json
import pickle
from pathlib import Path
from statistics import NormalDist

import numpy as np
import pandas as pd

from experiments.opening_lines import NBA_ALIAS, match
from experiments.props_value import OFFSHORE

ODDS = Path(__file__).resolve().parent.parent / "data" / "odds"
OUT = Path(__file__).resolve().parent.parent / "docs" / "backfill_5m_tests.json"
N = NormalDist()
SD_SPREAD = 12.5
EXCLUDE = OFFSHORE | {"betus", "lowvig", "mybookieag", "bovada", "betonlineag"}
SEASONS = {"nba": [2021, 2022, 2023, 2024, 2025, 2026], "cbb": [2021, 2022, 2023, 2024, 2025, 2026]}
UNSEEN_T5 = {"nba": [2021, 2022, 2023, 2024], "cbb": [2021, 2024, 2025, 2026]}


def dec(a):
    a = np.asarray(a, float)
    return np.where(a > 0, 1 + a / 100, 1 + 100 / np.abs(a))


def read(name):
    p = ODDS / name
    if not p.exists():
        return pd.DataFrame()
    with gzip.open(p, "rt") as f:
        d = pd.read_csv(f, low_memory=False)
    d = d.dropna(subset=["event_id"])
    d["snap"] = pd.to_datetime(d.snapshot, utc=True)
    d["tip"] = pd.to_datetime(d.commence_time, utc=True)
    return d[d.tip > d.snap]


def consensus(d):
    """One row per event and snapshot: median home spread and total across US books."""
    g = d.groupby(["event_id", "snap"]).agg(home=("home_team", "first"), away=("away_team", "first"), tip=("tip", "first"),
                                            spread=("home_spread", "median"), total=("total", "median"),
                                            books=("book", "nunique")).reset_index()
    return g


def ats(lean_side_result, n_extra=None):
    w, l = int((lean_side_result > 0).sum()), int((lean_side_result < 0).sum())
    n = w + l
    if not n:
        return {"n": 0}
    roi = (w * 100 / 110 - l) / n
    # SE of the return of a -110 bet
    p = w / n
    se = np.sqrt(p * (1 - p) / n) * (1 + 100 / 110)
    return {"w": w, "l": l, "pct": round(100 * p, 1), "roi": round(100 * roi, 1), "se": round(100 * se, 1)}


def side_record(model, line, actual, gap):
    """model, line, actual in home-minus-away points (line = market's expected margin)."""
    lean = model - line
    sel = lean.abs() >= gap
    res = np.sign(actual - line)[sel] * np.sign(lean[sel])
    return ats(res)


def summ(r, clv=None):
    r = pd.Series(r, dtype=float)
    n = len(r)
    if not n:
        return {"n": 0}
    out = {"n": int(n), "win": round(float((r > 0).mean()), 4), "roi": round(float(r.mean()), 4),
           "roi_se": round(float(r.std(ddof=1) / np.sqrt(n)), 4) if n > 1 else None}
    if clv is not None:
        c = pd.Series(clv, dtype=float).dropna()
        if len(c) > 1:
            out.update(clv_pts=round(float(c.mean()), 3), clv_se=round(float(c.std(ddof=1) / np.sqrt(len(c))), 3), clv_n=int(len(c)))
    return out


def load(league, bt):
    from importlib import import_module
    data = import_module(f"{'nbamodel' if league == 'nba' else 'cbbmodel'}.data")
    rows = []
    for s in SEASONS[league]:
        day = consensus(read(f"{league}_{s}.csv.gz")).assign(kind="day", season=s)
        night = consensus(read(f"{league}_{s}_n.csv.gz")).assign(kind="night", season=s)
        rows += [day, night]
    c = pd.concat(rows, ignore_index=True).dropna(subset=["spread"])
    first = c.sort_values("snap").groupby("event_id").first().reset_index()            # the opener stand-in
    morning = c[c.kind == "day"].sort_values("snap").groupby("event_id").last().reset_index()
    o = first[["event_id", "home", "away", "tip", "season", "spread", "total", "kind", "snap"]].rename(
        columns={"spread": "open_spread", "total": "open_total", "kind": "open_kind", "snap": "open_snap"})
    o = o.merge(morning[["event_id", "spread", "total"]].rename(columns={"spread": "am_spread", "total": "am_total"}), on="event_id", how="left")
    o["date"] = o.tip.dt.tz_convert("America/New_York").dt.tz_localize(None).dt.normalize()
    sched = pd.concat([data.schedule(s) for s in SEASONS[league]], ignore_index=True)
    m = match(o.rename(columns={"home": "home", "away": "away"}), sched, NBA_ALIAS if league == "nba" else None)
    m = m.dropna(subset=["game_id"])
    bt = bt.copy()
    bt["game_id"] = bt.game_id.astype(str)
    tcol = "m_total" if "m_total" in bt else "r_total"
    keep = ["game_id", "margin", "total", "m_margin", tcol] + [c for c in ("close_spread", "close_total", "neutral") if c in bt]
    x = m.merge(bt[keep].rename(columns={tcol: "model_total"}), on="game_id", how="inner")
    x = x.drop_duplicates("game_id")
    if "neutral" in x:
        x = x[~x.neutral.astype(bool)]
    # the Odds API spread is the home handicap: market's expected home margin = -spread
    for k in ("open", "am"):
        x[f"{k}_margin"] = -x[f"{k}_spread"]
    return x, m


def t5(league, x):
    out = {}
    for label, seasons in (("unseen", UNSEEN_T5[league]), ("seen", [s for s in SEASONS[league] if s not in UNSEEN_T5[league]])):
        y = x[x.season.isin(seasons)].dropna(subset=["open_margin"])
        out[label] = {"seasons": seasons, "games": int(len(y)),
                      "side": {f"{g}+": side_record(y.m_margin, y.open_margin, y.margin, g) for g in (2, 3)},
                      "total": {f"{g}+": side_record(y.model_total, y.open_total, y.total, g) for g in (2, 3)},
                      "opener_from_night_snapshot_pct": round(100 * float((y.open_kind == "night").mean()), 1)}
    u, s = out["unseen"], out["seen"]
    def ok(rec_u, rec_s):
        return bool(rec_u.get("n") and rec_u["pct"] > 52.4 and rec_u["roi"] > 0 and rec_u["roi"] >= 2 * rec_u["se"]
                    and rec_s.get("n") and rec_s["roi"] > 0)
    out["signal"] = {m: {g: ok(u[m][g], s[m][g]) for g in ("2+", "3+")} for m in ("side", "total")}
    return out


def pinnacle(league):
    p = read(f"{league}_pinnacle_all.csv.gz")
    return p[p.book == "pinnacle"]


def sharp(league, x, m, sd_total):
    """T4: per game and market, the best US-regulated price's EV against Pinnacle's no-vig chance at 11 AM."""
    pin = pinnacle(league)
    us = pd.concat([read(f"{league}_{s}.csv.gz").assign(season=s) for s in SEASONS[league]], ignore_index=True)
    us = us[~us.book.isin(EXCLUDE)]
    ids = x.set_index("event_id")
    rows = []
    from oddsapi.snapshots import last_day_per_event
    pin = last_day_per_event(pin)      # one snapshot day a game: a re-listed game was graded twice
    for (eid, day), pg in pin.groupby(["event_id", "snapshot_day"]):
        if eid not in ids.index:
            continue
        g = us[(us.event_id == eid) & (us.snapshot_day == day)]
        if g.empty:
            continue
        p = pg.iloc[-1]
        gm = ids.loc[eid]
        if isinstance(gm, pd.DataFrame):
            gm = gm.iloc[0]
        for mk in ("spreads", "totals"):
            if mk == "spreads":
                if pd.isna(p.home_spread) or pd.isna(p.home_spread_price) or pd.isna(p.away_spread_price):
                    continue
                a, b = 1 / dec(p.home_spread_price), 1 / dec(p.away_spread_price)
                ph = float(np.clip(a / (a + b), 1e-4, 1 - 1e-4))
                mu = SD_SPREAD * N.inv_cdf(ph) - p.home_spread          # expected home margin
                best = None
                for q in g.dropna(subset=["home_spread", "home_spread_price", "away_spread_price"]).itertuples():
                    pc = N.cdf((mu + q.home_spread) / SD_SPREAD)
                    for side, d, pr in (("home", float(dec(q.home_spread_price)), pc), ("away", float(dec(q.away_spread_price)), 1 - pc)):
                        ev = pr * d - 1
                        if best is None or ev > best[0]:
                            best = (ev, side, q.home_spread, d)
                if best is None:
                    continue
                ev, side, s, d = best
                cover = gm.margin + s
                res = cover if side == "home" else -cover
                clv = None
                if "close_spread" in gm and pd.notna(gm.close_spread):
                    hc = -gm.close_spread
                    clv = (s - hc) if side == "home" else (hc - s)
            else:
                if pd.isna(p.total) or pd.isna(p.over_price) or pd.isna(p.under_price) or not sd_total:
                    continue
                a, b = 1 / dec(p.over_price), 1 / dec(p.under_price)
                po = float(np.clip(a / (a + b), 1e-4, 1 - 1e-4))
                mu = p.total + sd_total * N.inv_cdf(po)
                best = None
                for q in g.dropna(subset=["total", "over_price", "under_price"]).itertuples():
                    pov = 1 - N.cdf((q.total - mu) / sd_total)
                    for side, d, pr in (("over", float(dec(q.over_price)), pov), ("under", float(dec(q.under_price)), 1 - pov)):
                        ev = pr * d - 1
                        if best is None or ev > best[0]:
                            best = (ev, side, q.total, d)
                if best is None:
                    continue
                ev, side, t, d = best
                diff = gm.total - t
                res = diff if side == "over" else -diff
                clv = None
                if "close_total" in gm and pd.notna(gm.get("close_total")):
                    clv = (gm.close_total - t) if side == "over" else (t - gm.close_total)
            ret = 0.0 if res == 0 else (d - 1 if res > 0 else -1.0)
            rows.append({"event_id": eid, "season": int(gm.season), "market": mk, "ev": ev, "ret": ret, "clv": clv})
    d = pd.DataFrame(rows)
    out = {}
    for mk, y in d.groupby("market"):
        r = {}
        for lab, seasons in (("2020-21 to 2023-24 (unseen)", [2021, 2022, 2023, 2024]), ("2024-25 and 2025-26", [2025, 2026])):
            z = y[y.season.isin(seasons)]
            r[lab] = {f"ev {int(t * 100)}%+": summ(z[z.ev >= t].ret, z[z.ev >= t].clv) for t in (0.0, 0.02, 0.03, 0.05)}
            r[lab]["by_season_ev2"] = {int(s): summ(v[v.ev >= 0.02].ret) for s, v in z.groupby("season")}
        u = r["2020-21 to 2023-24 (unseen)"]["ev 2%+"]
        r["strategy"] = bool(u.get("n", 0) > 1 and u["roi"] > 0 and u["roi"] >= 2 * (u["roi_se"] or 1e9)
                             and u.get("clv_pts", -1) > 0 and u["clv_pts"] >= 2 * u["clv_se"])
        out[mk] = r
    return out


def total_sd(league, x):
    """Totals sd for the sharp test, fitted on 2024-25 + 2025-26 only: sd of (final total - Pinnacle's 11 AM total)."""
    pin = pinnacle(league).dropna(subset=["total"])
    pin = pin.sort_values("snap").groupby("event_id").last().reset_index()
    y = x[x.season.isin([2025, 2026])].merge(pin[["event_id", "total"]].rename(columns={"total": "pin_total"}), on="event_id")
    return round(float((y.total - y.pin_total).std(ddof=1)), 3) if len(y) > 100 else None


def t3(x):
    """College model against the 11 AM consensus and at Pinnacle's price, 2023-24 to 2025-26, home-court games."""
    y = x[x.season.isin([2024, 2025, 2026])].dropna(subset=["am_margin"])
    out = {"games": int(len(y)), "mae": {"model": round(float((y.margin - y.m_margin).abs().mean()), 2),
                                         "line_11am": round(float((y.margin - y.am_margin).abs().mean()), 2)},
           "vs_11am_line": {f"{g}+": side_record(y.m_margin, y.am_margin, y.margin, g) for g in (5, 6)},
           "by_season_5plus": {int(s): side_record(v.m_margin, v.am_margin, v.margin, 5) for s, v in y.groupby("season")}}
    pin = pinnacle("cbb").dropna(subset=["home_spread", "home_spread_price", "away_spread_price"])
    pin = pin.sort_values("snap").groupby("event_id").last().reset_index()
    z = y.merge(pin[["event_id", "home_spread", "home_spread_price", "away_spread_price"]], on="event_id")
    at_pin = {}
    for g in (5, 6):
        pm = -z.home_spread
        lean = z.m_margin - pm
        k = lean.abs() >= g
        q = z[k]
        side_home = (lean[k] > 0)
        cover = q.margin + q.home_spread
        res = np.where(side_home, cover, -cover)
        price = np.where(side_home, dec(q.home_spread_price), dec(q.away_spread_price))
        ret = np.where(res == 0, 0.0, np.where(res > 0, price - 1, -1.0))
        at_pin[f"{g}+"] = summ(ret)
    out["at_pinnacle_price"] = at_pin
    v = out["vs_11am_line"]
    out["signal"] = bool(all(v[g].get("n") and v[g]["pct"] > 52.4 and v[g]["roi"] > 0 and v[g]["roi"] >= 2 * v[g]["se"] for g in ("5+", "6+"))
                         and all(at_pin[g].get("n") and at_pin[g]["roi"] > 0 for g in ("5+", "6+")))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--nba", required=True)
    ap.add_argument("--cbb", required=True)
    a = ap.parse_args()
    res = {}
    for league, path in (("nba", a.nba), ("cbb", a.cbb)):
        bt = pickle.load(open(path, "rb"))
        x, m = load(league, bt)
        res[f"{league}_games_matched"] = int(len(x))
        res[f"{league}_t5_openers"] = t5(league, x)
        sdt = total_sd(league, x)
        res[f"{league}_totals_sd"] = sdt
        res[f"{league}_t4_sharp"] = sharp(league, x, m, sdt)
        if league == "cbb":
            res["cbb_t3"] = t3(x)
        print(league, "done", flush=True)
    OUT.write_text(json.dumps(res, indent=1, default=str))
    print(json.dumps(res, indent=1, default=str))


if __name__ == "__main__":
    main()
