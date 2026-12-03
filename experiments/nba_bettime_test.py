"""P1 (Dec 3, 2026): does the NBA game model earn any weight against the closing line on what is
known before tip?  Plan: Project doc claude/plan-nba-bet-time-weight-test-2026-12-03.md, written
before any run, with the amendments recorded there before any scoring.

The board's backtest (nbamodel/backtest.py) builds its two availability inputs from who actually
played: lineup strength (impact.game_strength) and missing players (availability.missing_value).
The live board cannot know that. Versions:

  current   the backtest as it is (reference only: it knows who played)
  A         rotation only: lineup strength from the players in each team's last five games, nobody
            taken out; missing players zero
  B         injury report: as A, less the players the last official report at least an hour before
            tip lists Out or Doubtful; missing players = the value of those listed players.
            Reports exist from 2021-22, so B is graded on 2022-2026; its game model is fitted on A's
            inputs for seasons before that.

For each version the game model is refitted walk-forward on that version's inputs, and one weight w
(held at 0 or above) is fitted on the tuning seasons only: projection = line + w x (model - line).

Rule. Pieces: spread and total, each on its own. Four measures against the closing line on tuning and
on holdout: average miss, RMS miss, Brier of the cover/over chance at the closing line against 50%,
and the flat return at -110 on the model's side when model and line differ by 2+ points (3+ totals).
A version goes to the holdout only if it beats the line on all four tuning measures; kept only if
also better on all four holdout measures, each by at least 1 standard error (paired, clustered by
game date). Tie-break B. Tuning 2021-23 (B: 2022-23), holdout 2024-26.

    python -m experiments.nba_bettime_test build     # version inputs (A here; B comes from the runner)
    python -m experiments.nba_bettime_test           # the test; writes experiments/out/nba_bettime/
"""
from __future__ import annotations

import json
import sys
from collections import defaultdict, deque
from math import erf, sqrt
from pathlib import Path

import numpy as np
import pandas as pd

from nbamodel import availability, backtest, data, impact, market, model, ratings, scoring, sharp

OUT = Path(__file__).resolve().parent / "out" / "nba_bettime"
TUNE = (2021, 2022, 2023)
HOLD = (2024, 2025, 2026)
B_FROM = 2022            # first season with official reports (2021-22)
LAST = 2027
GAP = {"spread": 2.0, "total": 3.0}


# ---------------------------------------------------------------- inputs

def known_strength(seasons, fits, index, listed=None) -> pd.DataFrame:
    """Lineup strength as the live board builds it (impact.today_by), for every past game: the players
    in the team's last five games who last played for it, less `listed[(game_id, team_id)]`, weighted
    by their usual minutes (last 15 games for the team), rated by the fit in force that day."""
    listed = listed or {}
    out = []
    for s in seasons:
        pb = impact.box(s).sort_values(["date", "game_id"])
        usual = defaultdict(lambda: deque(maxlen=15))        # (team, athlete) -> minutes
        last5 = defaultdict(lambda: deque(maxlen=5))         # team -> athlete sets of its last five games
        last_team = {}
        fi, cur = 0, None
        for day, dg in pb.groupby("date", sort=True):
            while fi < len(fits) and fits[fi][0] <= day:
                cur = fits[fi]
                fi += 1
            for gid, g in dg.groupby("game_id", sort=True):
                row = {"game_id": gid}
                for t, tp in g.groupby("team_id"):
                    side = "h" if tp.home.iloc[0] == 1 else "a"
                    pool = {a for gm in last5[t] for a in gm if last_team.get(a) == t}
                    ids = [a for a in pool if a not in listed.get((gid, int(t)), ())]
                    row["pool_" + side] = len(pool)
                    row["cut_" + side] = len(pool) - len(ids)
                    if cur is None or not ids:
                        row["imp_" + side] = np.nan
                        continue
                    w = np.array([np.mean(usual[(t, a)]) for a in ids])
                    r = np.array([cur[1][index[a]] if a in index else 0.0 for a in ids])
                    row["imp_" + side] = float(5 * (w * r).sum() / w.sum())
                out.append(row)
            for gid, g in dg.groupby("game_id", sort=True):       # after the day: add its games
                for t, tp in g.groupby("team_id"):
                    last5[t].append(set(tp.athlete_id))
                    for r in tp.itertuples():
                        usual[(t, r.athlete_id)].append(r.minutes)
                        last_team[r.athlete_id] = t
    d = pd.DataFrame(out)
    d["imp_diff"] = d.imp_h - d.imp_a
    return d


def build_a():
    seasons = list(range(2016, LAST))
    fits, index = impact.walk(seasons)
    a = known_strength(seasons, fits, index)
    OUT.mkdir(parents=True, exist_ok=True)
    a.to_csv(OUT / "a_features.csv", index=False)
    print("A:", len(a), "games;", int(a.imp_diff.notna().sum()), "with strength for both teams")


# ---------------------------------------------------------------- scoring

def phi(x):
    return 0.5 * (1.0 + np.vectorize(erf)(np.asarray(x, float) / sqrt(2.0)))


def cluster_se(d, key):
    """Standard error of the mean of d, clustered by key."""
    d = np.asarray(d, float)
    df = pd.DataFrame({"d": d, "k": np.asarray(key)})
    g = df.groupby("k").d.agg(["sum", "count"])
    n, m = len(df), len(g)
    mean = df.d.mean()
    if m < 2:
        return float("nan")
    r = g["sum"] - mean * g["count"]
    return float(np.sqrt((r ** 2).sum() * m / (m - 1)) / n)


def fit_models(rated: pd.DataFrame, feats: pd.DataFrame | None) -> pd.DataFrame:
    """Walk-forward game model on a version's inputs. feats: game_id, imp_diff, miss_h, miss_a
    (None = the current backtest's own, hindsight, inputs)."""
    r = rated.copy()
    r.loc[~r.has_mk.astype(bool), ["mk_margin", "mk_total"]] = np.nan      # as before model.features filled them
    r = r.drop(columns=["rest_diff", "b2b_h", "b2b_a", "both_b2b", "g7_diff", "has_mk", "miss_diff", "miss_sum"], errors="ignore")
    if feats is not None:
        r = r.drop(columns=["imp_diff", "miss_h", "miss_a"], errors="ignore").merge(
            feats[["game_id", "imp_diff", "miss_h", "miss_a"]], on="game_id", how="left")
    r = model.features(r)
    out = []
    for s in [x for x in sorted(r.season.unique()) if x >= backtest.FIRST_FIT]:
        out.append(model.predict(r[r.season == s], model.fit(r[r.season < s])))
    return pd.concat(out, ignore_index=True)


def weight(d, mcol, lcol, ycol):
    w, se, n = model.market_weight(d, mcol, lcol, ycol)
    return max(w, 0.0), w, se, n


def measures(d: pd.DataFrame, piece: str, w: float, sd: float) -> dict:
    """The four measures for one piece on the games in d: blended projection against the line."""
    mcol, lcol, ycol = ("m_margin", "close_spread", "margin") if piece == "spread" else ("m_total", "close_total", "total")
    line, y, m = d[lcol].to_numpy(float), d[ycol].to_numpy(float), d[mcol].to_numpy(float)
    proj = line + w * (m - line)
    key = d.date.dt.strftime("%Y-%m-%d").to_numpy()
    out = {"games": int(len(d)), "w": round(w, 4)}
    dm = np.abs(y - proj) - np.abs(y - line)
    out["mae"] = {"line": float(np.abs(y - line).mean()), "blend": float(np.abs(y - proj).mean()),
                  "diff": float(dm.mean()), "se": cluster_se(dm, key)}
    dr = (y - proj) ** 2 - (y - line) ** 2
    out["rmse"] = {"line": float(np.sqrt(((y - line) ** 2).mean())), "blend": float(np.sqrt(((y - proj) ** 2).mean())),
                   "diff_mse": float(dr.mean()), "se_mse": cluster_se(dr, key)}
    live = y != line                                    # pushes have no cover result
    p = phi((proj - line) / sd)[live]
    won = (y > line)[live].astype(float)
    db = (p - won) ** 2 - 0.25
    out["brier"] = {"line": 0.25, "blend": float(((p - won) ** 2).mean()), "diff": float(db.mean()),
                    "se": cluster_se(db, key[live]), "n": int(live.sum()),
                    "murphy": scoring.murphy_pair(np.full(len(p), 0.5), p, won)}
    sel = np.abs(m - line) >= GAP[piece]
    res = np.sign(y - line) * np.where(m > line, 1.0, -1.0)
    units = np.where(res > 0, 100 / 110, np.where(res < 0, -1.0, 0.0))[sel]
    out["bets"] = {"n": int(sel.sum()), "w": int((res[sel] > 0).sum()), "l": int((res[sel] < 0).sum()),
                   "p": int((res[sel] == 0).sum()),
                   "roi": float(units.mean()) if sel.any() else float("nan"),
                   "se": cluster_se(units, key[sel]) if sel.sum() > 1 else float("nan")}
    return out


def better(ms: dict, by_se: bool) -> dict:
    """Which of the four measures beat the line (holdout: by at least one standard error)."""
    k = 1.0 if by_se else 0.0
    return {"mae": ms["mae"]["diff"] < -k * ms["mae"]["se"] if by_se else ms["mae"]["diff"] < 0,
            "rmse": ms["rmse"]["diff_mse"] < -k * ms["rmse"]["se_mse"] if by_se else ms["rmse"]["diff_mse"] < 0,
            "brier": ms["brier"]["diff"] < -k * ms["brier"]["se"] if by_se else ms["brier"]["diff"] < 0,
            "bets": ms["bets"]["roi"] > k * ms["bets"]["se"] if by_se else ms["bets"]["roi"] > 0}


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    base = backtest.run(LAST, verbose=False)
    rated = base["rated"]
    a = pd.read_csv(OUT / "a_features.csv", dtype={"game_id": str})
    a["miss_h"], a["miss_a"] = 0.0, 0.0
    versions = {"current": None, "A": a}
    bfiles = sorted(OUT.glob("b_features_*.csv"))
    if bfiles:
        b = pd.concat([pd.read_csv(f, dtype={"game_id": str}) for f in bfiles], ignore_index=True)
        early = a[~a.game_id.isin(set(b.game_id))]
        versions["B"] = pd.concat([early[["game_id", "imp_diff", "miss_h", "miss_a"]],
                                   b[["game_id", "imp_diff", "miss_h", "miss_a"]]], ignore_index=True)
    res = {"plan": "claude/plan-nba-bet-time-weight-test-2026-12-03.md", "tuning": TUNE, "holdout": HOLD, "versions": {}}
    acct = []
    for name, feats in versions.items():
        bt = fit_models(rated, feats)
        tune = tuple(s for s in TUNE if name != "B" or s >= B_FROM)
        g = bt[bt.close_spread.notna() & bt.close_total.notna() & (bt.season < LAST)]
        if name != "current":
            ok = g.game_id.isin(set(feats.dropna(subset=["imp_diff"]).game_id))
            for s in sorted(set(tune) | set(HOLD)):
                x = bt[bt.season == s]
                acct.append({"version": name, "season": int(s), "games": int(len(x)),
                             "with_close": int((x.close_spread.notna() & x.close_total.notna()).sum()),
                             "with_strength_both": int(g[(g.season == s)].game_id.isin(set(feats.dropna(subset=["imp_diff"]).game_id)).sum())})
            g = g[ok]
        T, H = g[g.season.isin(tune)], g[g.season.isin(HOLD)]
        sd_total = float((T.total - T.close_total).std())
        v = {"tuning_seasons": tune, "sd_total": round(sd_total, 2), "pieces": {}}
        for piece, cols, sd in (("spread", ("m_margin", "close_spread", "margin"), sharp.SD),
                                ("total", ("m_total", "close_total", "total"), sd_total)):
            w, raw, se, n = weight(T, *cols)
            mt = measures(T, piece, w, sd)
            bt_ = better(mt, False)
            pc = {"w": round(w, 4), "w_raw": round(raw, 4), "w_se": round(se, 4) if se else None,
                  "tuning": mt, "tuning_better": bt_, "to_holdout": bool(all(bt_.values()))}
            # the holdout is read only for a version that passed tuning; the reference row is always shown
            if pc["to_holdout"] or name == "current":
                mh = measures(H, piece, w, sd)
                bh = better(mh, True)
                pc["holdout"], pc["holdout_better_by_1se"] = mh, bh
                pc["kept"] = bool(pc["to_holdout"] and all(bh.values()) and name != "current")
            else:
                pc["kept"] = False
            v["pieces"][piece] = pc
        res["versions"][name] = v
    res["accounting"] = acct
    (OUT / "results.json").write_text(json.dumps(res, indent=1, default=lambda o: o.item() if hasattr(o, "item") else str(o)))
    for name, v in res["versions"].items():
        for piece, pc in v["pieces"].items():
            t = pc["tuning"]
            print(f"{name:8s}{piece:7s} w {pc['w']:.3f} (raw {pc['w_raw']:.3f})  tuning: mae {t['mae']['diff']:+.4f} "
                  f"mse {t['rmse']['diff_mse']:+.3f} brier {t['brier']['diff']:+.5f} bets {t['bets']['n']} roi {t['bets']['roi']:+.3f}"
                  f"  -> {'holdout' if pc['to_holdout'] else 'stops'}  kept {pc['kept']}")
            if "holdout" in pc:
                h = pc["holdout"]
                print(f"{'':15s}holdout: mae {h['mae']['diff']:+.4f} ({h['mae']['se']:.4f}) mse {h['rmse']['diff_mse']:+.3f} "
                      f"({h['rmse']['se_mse']:.3f}) brier {h['brier']['diff']:+.5f} ({h['brier']['se']:.5f}) "
                      f"bets {h['bets']['n']} roi {h['bets']['roi']:+.3f} ({h['bets']['se']:.3f})")


if __name__ == "__main__":
    build_a() if sys.argv[1:] == ["build"] else main()
