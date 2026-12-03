"""Pre-set test: are college basketball lines softer in small-conference or early-season games?

Rule written before this run: CFB/NFL Model Project doc `claude/plan-cbb-small-conf-early-season-test-2026-12-01.md`
(Dec 1, 2026). In short:

Segments (fixed): small-conference game = neither team in a high-major conference that season (ESPN group ids
ACC 2, Big East 4, Big Ten 7, Big 12 8, SEC 23, and Pac-12 21 through 2023-24); early season = either team has
played 7 or fewer Division I games before this one. Each is compared with the rest of the games.

Bets (rules from earlier tests, nothing tuned here), spreads and totals separately:
  R1  the college board's model 5+ points off the 11 AM ET consensus line, at the best DraftKings / FanDuel
      11 AM price for that side (graded at that book's own line).
  R2  a DraftKings / FanDuel 11 AM price beating Pinnacle's 11 AM no-vig chance by 2%+ (T4's method: spreads
      sd 12.5; totals sd as T4 froze it, fitted on 2024-25 + 2025-26).
Pieces: 2 segments x 2 rules x 2 markets = 8, each judged alone.
Seasons (end year): tuning 2021-2023, holdout 2024-2026, 2027 (2026-27 to date) reported only.
A piece is a LEAD only if, in its segment: return above 0 in tuning and above 0 by 2 SE in the holdout, 100+ bets
in each period, and better than the same rule on the rest of the games in both periods.
Reported, not judged: 11 AM line accuracy (mean absolute miss) by segment and season; night-before -> 11 AM move
toward the R1 side; bets per week; sample accounting.
No true close exists in this history (11 AM is the latest line), so no closing line value.

    python -m experiments.cbb_segment_test [--bt /path/cbb_bt.pkl]

Writes docs/cbb/segment_test.json. Research only: nothing on the board changes, no Odds API credits.
"""
from __future__ import annotations

import argparse
import json
import pickle
from pathlib import Path
from statistics import NormalDist

import numpy as np
import pandas as pd

from experiments import backfill_5m_tests as B

OUT = Path(__file__).resolve().parent.parent / "docs" / "cbb" / "segment_test.json"
N = NormalDist()
HIGH = {2, 4, 7, 8, 23}
PAC12_LAST = 2024
TUNE, HOLD, LIVE = [2021, 2022, 2023], [2024, 2025, 2026], [2027]
MY_BOOKS = {"draftkings", "fanduel"}
EARLY_GAMES = 7


def segments(seasons):
    """game_id -> small_conf, early, from the hoopR schedules."""
    from cbbmodel import data
    rows = []
    for s in seasons:
        sch = data.schedule(s).copy()
        sch["game_id"] = sch.game_id.astype(str)
        hi = HIGH | ({21} if s <= PAC12_LAST else set())
        h = sch.home_conference_id.isin(hi)
        a = sch.away_conference_id.isin(hi)
        d1 = sch.home_conference_id.notna() & sch.away_conference_id.notna()
        sch["small_conf"] = d1 & ~h & ~a
        # D-I games played before this one, per team (played games only, by date)
        g = sch[d1].copy()
        g["dt"] = pd.to_datetime(g.game_date if "game_date" in g else g.date)
        long = pd.concat([g[["game_id", "dt", "home_id"]].rename(columns={"home_id": "team"}),
                          g[["game_id", "dt", "away_id"]].rename(columns={"away_id": "team"})]).sort_values(["team", "dt", "game_id"])
        long["before"] = long.groupby("team").cumcount()
        mn = long.groupby("game_id").before.min()
        sch["early"] = sch.game_id.map(mn).le(EARLY_GAMES) & d1
        rows.append(sch[["game_id", "small_conf", "early"]].assign(season=s, d1=d1))
    return pd.concat(rows, ignore_index=True).drop_duplicates("game_id")


def summ(r):
    r = pd.Series(r, dtype=float)
    n = len(r)
    if n < 2:
        return {"n": int(n)}
    return {"n": int(n), "win": round(float((r > 0).mean()), 4), "roi": round(float(r.mean()), 4),
            "roi_se": round(float(r.std(ddof=1) / np.sqrt(n)), 4)}


def my_quotes():
    us = pd.concat([B.read(f"cbb_{s}.csv.gz").assign(season=s) for s in B.SEASONS["cbb"]], ignore_index=True)
    return us[us.book.isin(MY_BOOKS)]


def r1(x, q):
    """Model 5+ off the 11 AM consensus; best DK/FD price for that side, graded at that book's line."""
    rows = []
    qq = {k: v for k, v in q.groupby("event_id")}
    for r in x.itertuples():
        g = qq.get(r.event_id)
        if g is None:
            continue
        for mk in ("spreads", "totals"):
            if mk == "spreads":
                if pd.isna(r.am_margin) or pd.isna(r.m_margin) or abs(r.m_margin - r.am_margin) < 5:
                    continue
                home = r.m_margin > r.am_margin
                c = g.dropna(subset=["home_spread", "home_spread_price", "away_spread_price"])
                if c.empty:
                    continue
                c = c.assign(d=B.dec(c.home_spread_price if home else c.away_spread_price))
                b = c.sort_values("d").iloc[-1]
                cover = r.margin + b.home_spread
                res = cover if home else -cover
                d = float(b.d)
            else:
                if pd.isna(r.am_total) or pd.isna(r.model_total) or abs(r.model_total - r.am_total) < 5:
                    continue
                over = r.model_total > r.am_total
                c = g.dropna(subset=["total", "over_price", "under_price"])
                if c.empty:
                    continue
                c = c.assign(d=B.dec(c.over_price if over else c.under_price))
                b = c.sort_values("d").iloc[-1]
                diff = r.total - b.total
                res = diff if over else -diff
                d = float(b.d)
            ret = 0.0 if res == 0 else (d - 1 if res > 0 else -1.0)
            rows.append({"event_id": r.event_id, "game_id": r.game_id, "season": int(r.season), "market": mk, "ret": ret, "tip": r.tip})
    return pd.DataFrame(rows)


def r2(x, m, sd_total):
    """T4's sharp-price method restricted to DraftKings and FanDuel, EV 2%+."""
    excl = B.EXCLUDE
    B.EXCLUDE = set(pd.concat([B.read(f"cbb_{s}.csv.gz") for s in B.SEASONS["cbb"]]).book.unique()) - MY_BOOKS
    try:
        rows = []
        pin = B.pinnacle("cbb")
        us = pd.concat([B.read(f"cbb_{s}.csv.gz").assign(season=s) for s in B.SEASONS["cbb"]], ignore_index=True)
        us = us[us.book.isin(MY_BOOKS)]
        ids = x.set_index("event_id")
        usg = {k: v for k, v in us.groupby(["event_id", "snapshot_day"])}
        from oddsapi.snapshots import last_day_per_event
        pin = last_day_per_event(pin)      # one snapshot day a game: a re-listed game was graded twice
        for (eid, day), pg in pin.groupby(["event_id", "snapshot_day"]):
            if eid not in ids.index or (eid, day) not in usg:
                continue
            g, p = usg[(eid, day)], pg.iloc[-1]
            gm = ids.loc[eid]
            gm = gm.iloc[0] if isinstance(gm, pd.DataFrame) else gm
            for mk in ("spreads", "totals"):
                best = None
                if mk == "spreads":
                    if pd.isna(p.home_spread) or pd.isna(p.home_spread_price) or pd.isna(p.away_spread_price):
                        continue
                    a, b = 1 / B.dec(p.home_spread_price), 1 / B.dec(p.away_spread_price)
                    ph = float(np.clip(a / (a + b), 1e-4, 1 - 1e-4))
                    mu = B.SD_SPREAD * N.inv_cdf(ph) - p.home_spread
                    for qr in g.dropna(subset=["home_spread", "home_spread_price", "away_spread_price"]).itertuples():
                        pc = N.cdf((mu + qr.home_spread) / B.SD_SPREAD)
                        for side, d, pr in (("home", float(B.dec(qr.home_spread_price)), pc), ("away", float(B.dec(qr.away_spread_price)), 1 - pc)):
                            if best is None or pr * d - 1 > best[0]:
                                best = (pr * d - 1, side, qr.home_spread, d)
                    if best is None:
                        continue
                    ev, side, s, d = best
                    cover = gm.margin + s
                    res = cover if side == "home" else -cover
                else:
                    if pd.isna(p.total) or pd.isna(p.over_price) or pd.isna(p.under_price) or not sd_total:
                        continue
                    a, b = 1 / B.dec(p.over_price), 1 / B.dec(p.under_price)
                    po = float(np.clip(a / (a + b), 1e-4, 1 - 1e-4))
                    mu = p.total + sd_total * N.inv_cdf(po)
                    for qr in g.dropna(subset=["total", "over_price", "under_price"]).itertuples():
                        pov = 1 - N.cdf((qr.total - mu) / sd_total)
                        for side, d, pr in (("over", float(B.dec(qr.over_price)), pov), ("under", float(B.dec(qr.under_price)), 1 - pov)):
                            if best is None or pr * d - 1 > best[0]:
                                best = (pr * d - 1, side, qr.total, d)
                    if best is None:
                        continue
                    ev, side, t, d = best
                    diff = gm.total - t
                    res = diff if side == "over" else -diff
                if ev < 0.02:
                    continue
                ret = 0.0 if res == 0 else (d - 1 if res > 0 else -1.0)
                rows.append({"event_id": eid, "game_id": gm.game_id, "season": int(gm.season), "market": mk, "ret": ret, "tip": gm.tip})
        return pd.DataFrame(rows)
    finally:
        B.EXCLUDE = excl


def judge(bets, seg):
    out = {}
    for rule, b in bets.items():
        for mk in ("spreads", "totals"):
            y = b[b.market == mk]
            for sname in ("small_conf", "early"):
                inn, rest = y[y[sname]], y[~y[sname]]
                cell = {}
                for per, ss in (("tuning", TUNE), ("holdout", HOLD), ("2026_27_to_date", LIVE)):
                    a, r = inn[inn.season.isin(ss)], rest[rest.season.isin(ss)]
                    cell[per] = {"segment": summ(a.ret), "rest": summ(r.ret),
                                 "bets_per_week": round(len(a) / max(1, a.tip.dt.to_period("W").nunique()), 1) if len(a) else 0}
                t, h = cell["tuning"], cell["holdout"]
                ok = (t["segment"].get("n", 0) >= 100 and h["segment"].get("n", 0) >= 100
                      and t["segment"]["roi"] > 0 and h["segment"]["roi"] > 0 and h["segment"]["roi"] >= 2 * h["segment"]["roi_se"]
                      and t["rest"].get("n", 0) > 1 and h["rest"].get("n", 0) > 1
                      and t["segment"]["roi"] > t["rest"]["roi"] and h["segment"]["roi"] > h["rest"]["roi"])
                cell["lead"] = bool(ok)
                out[f"{sname} | {rule} | {mk}"] = cell
    return out


def accuracy(x):
    out = {}
    for sname in ("small_conf", "early"):
        rows = {}
        for s, y in x.groupby("season"):
            r = {}
            for lab, z in (("segment", y[y[sname]]), ("rest", y[~y[sname]])):
                sp = z.dropna(subset=["am_margin"])
                tt = z.dropna(subset=["am_total"])
                r[lab] = {"games": int(len(sp)), "spread_miss": round(float((sp.margin - sp.am_margin).abs().mean()), 2) if len(sp) else None,
                          "total_miss": round(float((tt.total - tt.am_total).abs().mean()), 2) if len(tt) else None}
            rows[int(s)] = r
        out[sname] = rows
    return out


def moves(x):
    """Night-before -> 11 AM move toward the R1 spread side, points, by segment."""
    y = x[(x.open_kind == "night") & x.am_margin.notna() & x.open_margin.notna() & x.m_margin.notna()]
    y = y[(y.m_margin - y.am_margin).abs() >= 5]
    toward = np.sign(y.m_margin - y.am_margin) * (y.am_margin - y.open_margin)
    y = y.assign(toward=toward)
    return {s: {lab: summ(z.toward) for lab, z in (("segment", y[y[s]]), ("rest", y[~y[s]]))} for s in ("small_conf", "early")}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bt")
    a = ap.parse_args()
    if a.bt and Path(a.bt).exists():
        bt = pickle.load(open(a.bt, "rb"))
    else:
        from cbbmodel import backtest
        bt = backtest.run(2027, verbose=False)["games"]
        if a.bt:
            pickle.dump(bt, open(a.bt, "wb"))
    # only seasons with an 11 AM odds file (2026-27 has none yet, so it is reported as empty)
    B.SEASONS["cbb"] = [y for y in TUNE + HOLD + LIVE if (B.ODDS / f"cbb_{y}.csv.gz").exists()]
    x, m = B.load("cbb", bt)
    seg = segments(TUNE + HOLD + LIVE)
    x = x.merge(seg[["game_id", "small_conf", "early"]], on="game_id", how="left")
    acct = {}
    for s in TUNE + HOLD + LIVE:
        sg = seg[seg.season == s]
        xs = x[x.season == s]
        acct[int(s)] = {"schedule_games": int(len(sg)), "d1_v_d1": int(sg.d1.sum()), "small_conf_games": int(sg.small_conf.sum()),
                        "early_games": int(sg.early.sum()), "home_court_games_with_11am_line_and_model": int(len(xs)),
                        "with_line_small_conf": int(xs.small_conf.sum()), "with_line_early": int(xs.early.sum()),
                        "share_d1_with_line": round(len(xs) / max(1, int(sg.d1.sum())), 3)}
    x["small_conf"] = x.small_conf.fillna(False).astype(bool)
    x["early"] = x.early.fillna(False).astype(bool)
    sd_total = B.total_sd("cbb", x)
    q = my_quotes()
    bets = {"R1 model 5+": r1(x, q), "R2 DK/FD price beats Pinnacle 2%+": r2(x, m, sd_total)}
    for k in bets:
        bets[k] = bets[k].merge(x[["game_id", "small_conf", "early"]], on="game_id", how="left")
        bets[k][["small_conf", "early"]] = bets[k][["small_conf", "early"]].fillna(False).astype(bool)
    res = {"rule": "claude/plan-cbb-small-conf-early-season-test-2026-12-01.md", "sd_total_from_T4": sd_total,
           "sample_accounting": acct, "pieces": judge(bets, x), "line_accuracy": accuracy(x), "night_to_11am_move_toward_R1": moves(x)}
    res["leads"] = [k for k, v in res["pieces"].items() if v["lead"]]
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(res, indent=1, default=str))
    print(json.dumps({"leads": res["leads"], "accounting": acct}, indent=1))


if __name__ == "__main__":
    main()
