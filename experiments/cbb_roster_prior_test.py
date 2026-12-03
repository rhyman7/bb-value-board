"""P2 (Dec 3, 2026): the college roster prior, built only from players seen so far.

Plan: Project doc claude/plan-cbb-roster-prior-bet-time-test-2026-12-03.md and its amendments doc,
both written before any scoring.

cbbmodel/roster.py takes a season's roster from the whole season's box scores, so the backtest
knows in November who will play in March. The live board's roster is whoever has played so far.

  current   the full-season roster (reference only)
  N         no roster prior (roster_k = 0)
  A         before each game, the roster is the players who have logged minutes for the team in this
            season's earlier games; a team with no game yet takes no shift
  B         the same, applied only from a team's fourth game

roster_k and carry for A and B come from a grid on the tuning seasons (lowest average miss of the
ratings' own margin); N and current keep the board's settings.

Measures, candidate against N, on the board's blended margin: (1) average miss, all games; (2) RMS
miss, all games; (3) average miss, November and December; (4) flat return at -110 on the model's
side at ESPN's spread when 3+ points off, November and December, home-court games. Tuning 2016-18,
holdout 2019-23 (cbbmodel/backtest.py's own). A version goes to the holdout only if better than N on
all four tuning measures; kept only if better on all four holdout measures, each by at least one
standard error (paired, clustered by date). Tie-break A.

    python -m experiments.cbb_roster_prior_test          # writes experiments/out/cbb_roster_prior/
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from cbbmodel import backtest, data, ratings, roster

OUT = Path(__file__).resolve().parent / "out" / "cbb_roster_prior"
LAST = 2026                       # last finished season
TUNE, HOLD = backtest.TUNE, backtest.GRADE
LATER = [2024, 2025, 2026]        # no ESPN spread in the files: margin measures only, reported
GRID_K = [0.15, 0.3, 0.45, 0.6]
GRID_CARRY = [0.75, 0.85, 0.95]
GAP = 3.0


def box_dates(season):
    p = pd.read_parquet(data.CACHE / f"player_box_{season}.parquet",
                        columns=["game_id", "team_id", "athlete_id", "minutes", "game_date", "season_type"])
    p = p[p.season_type.isin([2, 3])].copy()
    p["minutes"] = pd.to_numeric(p.minutes, errors="coerce").fillna(0)
    p["team_id"] = pd.to_numeric(p.team_id, errors="coerce")
    p["athlete_id"] = pd.to_numeric(p.athlete_id, errors="coerce")
    p = p.dropna(subset=["team_id", "athlete_id"])
    p = p[p.minutes > 0]
    p["date"] = pd.to_datetime(p.game_date).dt.normalize()
    return p


class SeenSoFar:
    """f(day, teams) -> each team's roster shift from the players seen before `day`."""

    def __init__(self, season, min_games, hindsight=False):
        pv, tv = roster.season_values(season - 1)
        p = box_dates(season)
        self.tv, self.min_games, self.hindsight = tv, min_games, hindsight
        first = p.groupby(["team_id", "athlete_id"]).date.min().reset_index()
        first["v"] = first.athlete_id.map(pv).fillna(0.0)
        self.first, self.games, self.n_first = {}, {}, {}
        for t, x in first.sort_values("date").groupby("team_id"):
            self.first[int(t)] = (x.date.to_numpy(), np.cumsum(x.v.to_numpy()))
        for t, x in p.groupby("team_id"):
            self.games[int(t)] = np.sort(x.date.unique())

    def raw(self, day, t):
        if t not in self.first:
            return np.nan, 0, 0
        d, cum = self.first[t]
        if day is None or self.hindsight:
            k, n = len(d), len(self.games[t])
        else:
            day = np.datetime64(day)
            k = int(np.searchsorted(d, day, side="left"))
            n = int(np.searchsorted(self.games[t], day, side="left"))
        if n < self.min_games or k == 0:
            return np.nan, k, n
        return float(cum[k - 1] - self.tv.get(t, 0.0)), k, n

    def __call__(self, day, teams):
        sh = np.array([self.raw(day, int(t))[0] for t in teams])
        ok = ~np.isnan(sh)
        if ok.any():
            sh[ok] -= sh[ok].mean()
        sh[~ok] = 0.0
        return sh


def cluster_se(d, key):
    df = pd.DataFrame({"d": np.asarray(d, float), "k": np.asarray(key)})
    g = df.groupby("k").d.agg(["sum", "count"])
    n, m = len(df), len(g)
    if m < 2:
        return float("nan")
    r = g["sum"] - df.d.mean() * g["count"]
    return float(np.sqrt((r ** 2).sum() * m / (m - 1)) / n)


def run_version(g, settings, day_shifts=None, use_shifts=True):
    """The board's backtest with these rating settings and this roster rule. Returns its games."""
    real_wf, real_ag, real_ps, real_set, real_get = ratings.walk_forward, data.all_games, roster.prior_shift, backtest.SETTINGS, data._get

    def wf(gg, s=None, **kw):
        if "shifts" in kw and day_shifts is not None:
            kw["day_shifts"] = day_shifts
        return real_wf(gg, s, **kw)

    try:
        ratings.walk_forward = wf
        data.all_games = lambda *a, **k: g.copy()
        data._get = lambda rel, dest, refresh: real_get(rel, dest, False)      # the saved files, never a re-download
        if not use_shifts:
            roster.prior_shift = lambda *a, **k: {}
        backtest.SETTINGS = settings
        return backtest.run(LAST, verbose=False)["games"]
    finally:
        ratings.walk_forward, data.all_games, roster.prior_shift, backtest.SETTINGS, data._get = real_wf, real_ag, real_ps, real_set, real_get


def pick_settings(g, min_games):
    """Grid on the tuning seasons: lowest average miss of the ratings' own margin."""
    gt = g[g.season <= max(TUNE)]
    seasons = sorted(gt.season.unique())
    ds = {s: SeenSoFar(s, min_games) for s in seasons if s >= backtest.FIRST_RATED}
    rows = []
    for carry in GRID_CARRY:
        for k in GRID_K:
            st = ratings.Settings(half_life=backtest.SETTINGS.half_life, ridge_eff=backtest.SETTINGS.ridge_eff, carry=carry, roster_k=k)
            r = backtest.rating_projection(ratings.walk_forward(gt, st, seasons=TUNE, day_shifts=ds))
            rows.append({"carry": carry, "roster_k": k, "mae": float((r.margin - r.r_margin).abs().mean()), "games": int(len(r))})
    rows.sort(key=lambda x: x["mae"])
    return rows


def measures(cand, base, seasons, with_lines=True):
    """Candidate minus N on the games in `seasons` (both frames carry the same games)."""
    m = cand[cand.season.isin(seasons)].merge(base[["game_id", "m_margin"]].rename(columns={"m_margin": "b"}), on="game_id")
    key = m.date.dt.strftime("%Y-%m-%d").to_numpy()
    y, c, b = m.margin.to_numpy(float), m.m_margin.to_numpy(float), m.b.to_numpy(float)
    out = {"games": int(len(m))}
    d = np.abs(y - c) - np.abs(y - b)
    out["mae"] = {"n": float(np.abs(y - b).mean()), "cand": float(np.abs(y - c).mean()), "diff": float(d.mean()), "se": cluster_se(d, key)}
    d2 = (y - c) ** 2 - (y - b) ** 2
    out["rmse"] = {"n": float(np.sqrt(((y - b) ** 2).mean())), "cand": float(np.sqrt(((y - c) ** 2).mean())),
                   "diff_mse": float(d2.mean()), "se_mse": cluster_se(d2, key)}
    early = m.date.dt.month.isin([11, 12]).to_numpy()
    out["mae_nov_dec"] = {"games": int(early.sum()), "n": float(np.abs(y - b)[early].mean()), "cand": float(np.abs(y - c)[early].mean()),
                          "diff": float(d[early].mean()), "se": cluster_se(d[early], key[early])}
    if with_lines:
        x = m[early & ~m.neutral.to_numpy(bool) & m.close_spread.notna().to_numpy()]
        kx = x.date.dt.strftime("%Y-%m-%d").to_numpy()
        line, yy = x.close_spread.to_numpy(float), x.margin.to_numpy(float)

        def units(proj):
            sel = np.abs(proj - line) >= GAP
            res = np.sign(yy - line) * np.sign(proj - line)
            return np.where(sel, np.where(res > 0, 100 / 110, np.where(res < 0, -1.0, 0.0)), 0.0), sel

        uc, sc = units(x.m_margin.to_numpy(float))
        ub, sb = units(x.b.to_numpy(float))
        roi = lambda u, s: float(u[s].mean()) if s.any() else float("nan")
        # paired on every game either version bets: units per game, zero when a version passes
        either = sc | sb
        dd = (uc - ub)[either]
        out["bets"] = {"lined_games": int(len(x)), "n_cand": int(sc.sum()), "n_n": int(sb.sum()),
                       "roi_cand": roi(uc, sc), "roi_n": roi(ub, sb), "se_cand": cluster_se(uc[sc], kx[sc]) if sc.sum() > 1 else float("nan"),
                       "diff_units_per_game": float(dd.mean()) if either.any() else float("nan"),
                       "se_diff": cluster_se(dd, kx[either]) if either.sum() > 1 else float("nan")}
    return out


def better(ms, by_se):
    k = 1.0 if by_se else 0.0
    return {"mae": ms["mae"]["diff"] < -k * ms["mae"]["se"],
            "rmse": ms["rmse"]["diff_mse"] < -k * ms["rmse"]["se_mse"],
            "mae_nov_dec": ms["mae_nov_dec"]["diff"] < -k * ms["mae_nov_dec"]["se"],
            "bets": ms["bets"]["diff_units_per_game"] > k * ms["bets"]["se_diff"]}


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    g = data.all_games(LAST, refresh_current=False)
    print("seasons printed before any scoring: tuning", TUNE, "holdout", HOLD, "reported only", LATER, flush=True)
    seasons = list(range(backtest.FIRST_RATED, LAST + 1))
    res = {"plan": "claude/plan-cbb-roster-prior-bet-time-test-2026-12-03.md", "tuning": TUNE, "holdout": HOLD, "later": LATER}

    # harness check: the day-by-day code with the whole season visible must reproduce the board's ratings
    cur = run_version(g, backtest.SETTINGS)
    chk = run_version(g, backtest.SETTINGS, day_shifts={s: SeenSoFar(s, 0, hindsight=True) for s in seasons})
    mm = cur.merge(chk[["game_id", "m_margin"]], on="game_id", suffixes=("", "_chk"))
    res["harness_max_diff"] = float((mm.m_margin - mm.m_margin_chk).abs().max())
    print("harness check, largest difference:", res["harness_max_diff"], flush=True)

    base = run_version(g, ratings.Settings(half_life=backtest.SETTINGS.half_life, ridge_eff=backtest.SETTINGS.ridge_eff,
                                           carry=backtest.SETTINGS.carry, roster_k=0.0), use_shifts=False)
    frames = {"current": cur, "N": base}
    res["versions"] = {"current": {"settings": {"carry": backtest.SETTINGS.carry, "roster_k": backtest.SETTINGS.roster_k}}}
    acct = []
    for name, mg in (("A", 1), ("B", 3)):
        grid = pick_settings(g, mg)
        best = grid[0]
        st = ratings.Settings(half_life=backtest.SETTINGS.half_life, ridge_eff=backtest.SETTINGS.ridge_eff, carry=best["carry"], roster_k=best["roster_k"])
        ds = {s: SeenSoFar(s, mg) for s in seasons}
        frames[name] = run_version(g, st, day_shifts=ds)
        res["versions"][name] = {"settings": {"carry": best["carry"], "roster_k": best["roster_k"]}, "grid": grid}
        print(name, "settings", best, flush=True)
        if name == "A":
            for s in seasons:
                full = SeenSoFar(s, 0, hindsight=True)
                sg = g[g.season == s]
                tg = pd.concat([sg[["game_id", "date", "home_id"]].rename(columns={"home_id": "t"}),
                                sg[["game_id", "date", "away_id"]].rename(columns={"away_id": "t"})])
                kk = np.array([(ds[s].raw(d, int(t))[1], full.raw(None, int(t))[1], ds[s].raw(d, int(t))[2]) for d, t in zip(tg.date, tg.t)])
                valued = {int(t): int((np.diff(np.concatenate([[0.0], full.first[int(t)][1]])) != 0).sum()) for t in full.first}
                acct.append({"season": s, "d1_games": int(len(sg)), "with_espn_spread": int(sg.close_spread.notna().sum()),
                             "team_games": int(len(tg)),
                             "team_games_5plus_valued_players": int(sum(valued.get(int(t), 0) >= 5 for t in tg.t)),
                             "team_games_roster_differs_A": int((kk[:, 0] < kk[:, 1]).sum()),
                             "mean_players_missing_A": float((kk[:, 1] - kk[:, 0]).mean()),
                             "team_games_before_4th_game_B": int((kk[:, 2] < 3).sum())})
    for name in ("current", "A", "B"):
        v = res["versions"][name]
        mt = measures(frames[name], frames["N"], TUNE)
        bt_ = better(mt, False)
        v["tuning"], v["tuning_better"], v["to_holdout"] = mt, bt_, bool(all(bt_.values()))
        if v["to_holdout"] or name == "current":
            mh = measures(frames[name], frames["N"], HOLD)
            v["holdout"], v["holdout_better_by_1se"] = mh, better(mh, True)
            v["later"] = measures(frames[name], frames["N"], LATER, with_lines=False)
            v["kept"] = bool(name != "current" and v["to_holdout"] and all(v["holdout_better_by_1se"].values()))
        else:
            v["kept"] = False
        t = v["tuning"]
        print(f"{name:8s} tuning: mae {t['mae']['diff']:+.4f} mse {t['rmse']['diff_mse']:+.3f} nov-dec {t['mae_nov_dec']['diff']:+.4f} "
              f"bets {t['bets']['n_cand']} roi {t['bets']['roi_cand']:+.3f} (N {t['bets']['n_n']} {t['bets']['roi_n']:+.3f}) "
              f"diff {t['bets']['diff_units_per_game']:+.4f} -> {'holdout' if v['to_holdout'] else 'stops'} kept {v['kept']}")
        if "holdout" in v:
            h = v["holdout"]
            print(f"{'':8s} holdout: mae {h['mae']['diff']:+.4f} ({h['mae']['se']:.4f}) mse {h['rmse']['diff_mse']:+.3f} ({h['rmse']['se_mse']:.3f}) "
                  f"nov-dec {h['mae_nov_dec']['diff']:+.4f} ({h['mae_nov_dec']['se']:.4f}) bets {h['bets']['n_cand']} roi {h['bets']['roi_cand']:+.3f} "
                  f"(N {h['bets']['n_n']} {h['bets']['roi_n']:+.3f}) diff {h['bets']['diff_units_per_game']:+.4f} ({h['bets']['se_diff']:.4f})")
    res["accounting"] = acct
    (OUT / "results.json").write_text(json.dumps(res, indent=1, default=lambda o: o.item() if hasattr(o, "item") else str(o)))


def extras():
    """After the fact (Dec 3), not part of the rule: A and B took carry 0.95 from the grid while N kept
    0.85, so their gain over N mixes the roster with the carry. This scores them against a no-roster
    version at their own carry. Written to extras.json."""
    g = data.all_games(LAST, refresh_current=False)
    seasons = list(range(backtest.FIRST_RATED, LAST + 1))
    res = json.loads((OUT / "results.json").read_text())
    out = {}
    mk = lambda c, k: ratings.Settings(half_life=backtest.SETTINGS.half_life, ridge_eff=backtest.SETTINGS.ridge_eff, carry=c, roster_k=k)
    for name, mg in (("A", 1), ("B", 3)):
        st = res["versions"][name]["settings"]
        n_same = run_version(g, mk(st["carry"], 0.0), use_shifts=False)
        cand = run_version(g, mk(st["carry"], st["roster_k"]), day_shifts={s: SeenSoFar(s, mg) for s in seasons})
        out[name] = {"against": f"no roster prior at carry {st['carry']}", "tuning": measures(cand, n_same, TUNE)}
        if res["versions"][name]["to_holdout"]:
            out[name]["holdout"] = measures(cand, n_same, HOLD)
            out[name]["later"] = measures(cand, n_same, LATER, with_lines=False)
    (OUT / "extras.json").write_text(json.dumps(out, indent=1, default=lambda o: o.item() if hasattr(o, "item") else str(o)))
    for k, v in out.items():
        for part in ("tuning", "holdout", "later"):
            if part in v:
                m = v[part]
                print(k, part, f"mae {m['mae']['diff']:+.4f} ({m['mae']['se']:.4f}) mse {m['rmse']['diff_mse']:+.3f} ({m['rmse']['se_mse']:.3f}) "
                      f"nov-dec {m['mae_nov_dec']['diff']:+.4f} ({m['mae_nov_dec']['se']:.4f})",
                      (f"bets diff {m['bets']['diff_units_per_game']:+.4f} ({m['bets']['se_diff']:.4f})" if "bets" in m else ""))


if __name__ == "__main__":
    import sys
    extras() if sys.argv[1:] == ["extras"] else main()
