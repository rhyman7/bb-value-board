"""NBA arena scorekeepers, the lines step: do assists lines already allow for the arena? (pre-set, Dec 29, 2026)

    python experiments/nba_arena_assists_lines_check.py --stage tuning  --hist /path/to/prop-ladder/data/history
    python experiments/nba_arena_assists_lines_check.py --stage holdout --hist ...   # only after the tuning gate

Plan (saved before any assists line was read by arena): Project doc
claude/plan-nba-arena-assists-lines-check-2026-12-29.md. Read-only: no board, model, stake or task
change, no Odds API credits. NBA_2027 lines are never opened (reserved for the April 2027 test).

ARENA NUMBER (fixed by experiments/nba_arena_scorekeepers_check.py, version C, K 41; not refit)
  For a game in season S: the arena's effect over seasons S-1 and S-2 (visitors' assists per made
  field goal against their own other road games), sum / (n + 41), times 41.4. Units: assists per
  visiting team-game.

PROPS  assists, standard market, regular season, not a neutral site, visiting players. Last
  snapshot before tip. Main line = closest to even at DraftKings/FanDuel. DraftKings December 2023
  blanked; DK and FD more than 15 implied points apart dropped; pushes out; did-not-play dropped.
  No-vig by the power method.

SEASONS  tuning 2024, 2025 (season = the year it ends). Holdout 2026.

MEASURES (SE clustered by arena-season)
  1 slope of (over - median no-vig over chance) on the arena number
  2 slope of (assists - line) on the arena number
  3 return per $1: under where the number <= -T, over where >= +T, better of DK/FD.
    T chosen on tuning from 0.25, 0.50, 0.75 by return.
RULE  tuning gate: 1, 2 and 3 above zero. Holdout: all three above zero by 1 SE, with 100+ bets
  in measure 3 (fewer = too small to judge). Mixed = a trade-off for Ryan. Nothing goes live.

Writes experiments/out/nba_arena_assists_lines_check_<stage>.json.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
from nbamodel import data as D  # noqa: E402
import nba_arena_scorekeepers_check as S1  # noqa: E402

OUT = HERE / "out"
TUNING, HOLDOUT = (2024, 2025), (2026,)
K, FGM, TS = 41, 41.4, (0.25, 0.50, 0.75)
BOOKS = ["draftkings", "fanduel", "caesars", "betmgm", "bovada", "espnbet", "betrivers", "fanatics", "betonline", "pinnacle"]
ALIAS = {"Los Angeles Clippers": "LA Clippers"}


def norm(name):
    n = re.sub(r"\s*\([^)]*\)\s*$", "", str(name))
    n = unicodedata.normalize("NFKD", n).encode("ascii", "ignore").decode().lower()
    n = re.sub(r"[^a-z ]", "", n)
    return " ".join(w for w in n.split() if w not in {"jr", "sr", "ii", "iii", "iv"})


def amer_dec(a):
    a = np.asarray(a, float)
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(a > 0, 1 + a / 100, 1 + 100 / np.abs(a))


def power_novig(po, pu):
    po, pu = np.asarray(po, float), np.asarray(pu, float)
    lo, hi = np.full_like(po, 0.2), np.full_like(po, 5.0)
    for _ in range(60):
        k = (lo + hi) / 2
        f = po ** k + pu ** k - 1
        lo = np.where(f > 0, k, lo)
        hi = np.where(f > 0, hi, k)
    return np.where(np.isnan(po) | np.isnan(pu), np.nan, po ** ((lo + hi) / 2))


def arena_numbers() -> pd.DataFrame:
    """season, arena -> the stage-1 C41 number, in assists per visiting team-game."""
    x, _ = S1.load()
    v = S1.add_resid(x[x.side == "away"], "ast_rate")
    p = S1.prior(v, 2)
    p["arena_num"] = p["sum"] / (p["count"] + K) * FGM
    return p[["season", "arena", "arena_num"]]


def games(season: int) -> pd.DataFrame:
    """Regular-season, non-neutral games: game_id, ET date, home display name, arena."""
    x, _ = S1.load()
    g = x[(x.season == season) & (x.side == "home")][["game_id", "arena"]].drop_duplicates("game_id")
    g["game_id"] = g.game_id.astype(str)
    return g


def player_box(season: int) -> pd.DataFrame:
    p = pd.read_parquet(D._get(f"player_box/parquet/player_box_{season}.parquet", D.CACHE / f"player_box_{season}.parquet", False))
    p = p[p.season_type == 2].copy()
    p["game_id"] = p.game_id.astype(str)
    p["date"] = pd.to_datetime(p.game_date)
    p["key"] = p.athlete_display_name.map(norm)
    p["minutes"] = pd.to_numeric(p.minutes, errors="coerce")
    p["assists"] = pd.to_numeric(p.assists, errors="coerce")
    p["played"] = (p.did_not_play != True) & (p.minutes.fillna(0) > 0)  # noqa: E712
    return p


def load(season: int, hist: Path, nums: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    a = {"season": season}
    use = ["event_id", "commence", "snapshot", "home", "away", "market", "player", "line"] + [f"{b}_{s}" for b in BOOKS for s in "ou"]
    d = pd.read_csv(hist / f"NBA_{season}.csv.gz", usecols=use)
    d = d[d.market == "player_assists"].copy()
    a["assists_rows_read"] = len(d)
    tip, snap = pd.to_datetime(d.commence, utc=True), pd.to_datetime(d.snapshot, utc=True)
    d = d[snap < tip]
    d = d[d.snapshot == d.groupby("event_id").snapshot.transform("max")].copy()
    d["date"] = pd.to_datetime(d.commence, utc=True).dt.tz_convert("America/New_York").dt.tz_localize(None).dt.normalize()
    d["key"] = d.player.map(norm)
    dec23 = (d.date >= "2023-12-01") & (d.date <= "2023-12-31")
    d.loc[dec23, ["draftkings_o", "draftkings_u"]] = np.nan
    for b in BOOKS:
        po, pu = 1 / amer_dec(d[f"{b}_o"]), 1 / amer_dec(d[f"{b}_u"])
        d[f"{b}_io"], d[f"{b}_iu"] = po, pu
        d[f"{b}_nv"] = power_novig(po, pu)
    far = ((d.draftkings_io - d.fanduel_io).abs() > 0.15) | ((d.draftkings_iu - d.fanduel_iu).abs() > 0.15)
    a["dk_fd_15pt_apart_dropped"] = int(far.sum())
    d = d[~far]
    d["n_dkfd"] = d.draftkings_nv.notna().astype(int) + d.fanduel_nv.notna().astype(int)
    d = d[d.n_dkfd > 0].copy()
    d["bal"] = d[["draftkings_nv", "fanduel_nv"]].sub(0.5).abs().mean(axis=1).round(6)
    d = d.sort_values(["event_id", "key", "bal", "n_dkfd", "line"], ascending=[True, True, True, False, True]).drop_duplicates(["event_id", "key"])
    a["main_line_props"] = len(d)

    pb = player_box(season)
    reg = set(zip(pb.date, pb.team_display_name))
    d["home_b"], d["away_b"] = d.home.map(lambda t: ALIAS.get(t, t)), d.away.map(lambda t: ALIAS.get(t, t))
    is_reg = np.array([(dt, h) in reg for dt, h in zip(d.date, d.home_b)])
    a["not_regular_season_dropped"] = int((~is_reg).sum())
    d = d[is_reg]
    known = d.key.isin(set(pb.key))
    a["name_not_in_box_scores"] = int((~known).sum())
    d = d[known]
    cols = ["date", "key", "game_id", "team_display_name", "home_away", "minutes", "assists"]
    pl = pb[pb.played].sort_values("minutes", ascending=False).drop_duplicates(["date", "key"])[cols]
    m = d.merge(pl, on=["date", "key"], how="left")
    a["did_not_play_dropped"] = int(m.game_id.isna().sum())
    m = m[m.game_id.notna()]
    ok = (m.team_display_name == m.home_b) | (m.team_display_name == m.away_b)
    a["box_team_not_in_event_dropped"] = int((~ok).sum())
    m = m[ok].copy()
    a["matched_to_box"] = len(m)
    m["is_home"] = m.team_display_name == m.home_b
    a["home_players"] = int(m.is_home.sum())
    a["visiting_players"] = int((~m.is_home).sum())
    m = m.merge(games(season), on="game_id", how="left")
    a["neutral_site_or_no_game_dropped"] = int(m.arena.isna().sum())
    m = m[m.arena.notna()].copy()
    m["season"] = season
    m = m.merge(nums, on=["season", "arena"], how="left")
    a["no_arena_number_dropped"] = int(m.arena_num.isna().sum())
    m = m[m.arena_num.notna()].copy()
    push = m.assists == m.line
    a["pushes_dropped"] = int(push.sum())
    m = m[~push].copy()
    a["graded_visiting"] = int((~m.is_home).sum())
    a["graded_home"] = int(m.is_home.sum())
    a["games"] = int(m.event_id.nunique())

    m["over"] = (m.assists > m.line).astype(float)
    m["med_nv"] = m[[f"{b}_nv" for b in BOOKS]].median(axis=1)
    m["diff"] = m.assists - m.line
    two_dk, two_fd = m.draftkings_nv.notna().to_numpy(), m.fanduel_nv.notna().to_numpy()
    dko, dku = np.where(two_dk, amer_dec(m.draftkings_o), np.nan), np.where(two_dk, amer_dec(m.draftkings_u), np.nan)
    fdo, fdu = np.where(two_fd, amer_dec(m.fanduel_o), np.nan), np.where(two_fd, amer_dec(m.fanduel_u), np.nan)
    w = m.over.to_numpy()
    m["ro"] = w * (np.fmax(dko, fdo) - 1) - (1 - w)
    m["ru"] = (1 - w) * (np.fmax(dku, fdu) - 1) - w
    m["cl"] = m.season.astype(str) + "_" + m.arena
    return m, a


def mean_se(v, g):
    v, g = np.asarray(v, float), np.asarray(g)
    if not len(v):
        return None, None
    mu = v.mean()
    s = pd.Series(v - mu).groupby(g).sum()
    return float(mu), float(np.sqrt((s ** 2).sum()) / len(v))


def slope_se(x, y, g):
    x, y = np.asarray(x, float), np.asarray(y, float)
    xc = x - x.mean()
    sxx = (xc ** 2).sum()
    b = float((xc * (y - y.mean())).sum() / sxx)
    infl = xc * (y - y.mean() - b * xc) / sxx
    return b, float(np.sqrt((pd.Series(infl).groupby(np.asarray(g)).sum() ** 2).sum()))


def r(x, k=5):
    return None if x is None or not np.isfinite(x) else round(float(x), k)


def bets(q, t):
    lo, hi = q[q.arena_num <= -t], q[q.arena_num >= t]
    ret = np.concatenate([lo.ru.to_numpy(), hi.ro.to_numpy()])
    cl = np.concatenate([lo.cl.to_numpy(), hi.cl.to_numpy()])
    m, se = mean_se(ret, cl)
    mu, seu = mean_se(lo.ru, lo.cl)
    mo, seo = mean_se(hi.ro, hi.cl)
    wins = int((lo.over == 0).sum() + (hi.over == 1).sum())
    return {"T": t, "bets": int(len(ret)), "wins": wins, "ret": r(m), "se": r(se),
            "unders_low": {"n": int(len(lo)), "ret": r(mu), "se": r(seu), "arena_seasons": int(lo.cl.nunique())},
            "overs_high": {"n": int(len(hi)), "ret": r(mo), "se": r(seo), "arena_seasons": int(hi.cl.nunique())}}


def measures(q):
    o = {"n": int(len(q)), "arena_seasons": int(q.cl.nunique()), "games": int(q.event_id.nunique()),
         "over_hit": r(q.over.mean()), "novig_median": r(q.med_nv.mean()),
         "arena_num_sd": r(q.arena_num.std()), "arena_num_min": r(q.arena_num.min()), "arena_num_max": r(q.arena_num.max())}
    b, se = slope_se(q.arena_num, q.over - q.med_nv, q.cl)
    o["m1_slope_hit_vs_price"] = {"slope": r(b), "se": r(se)}
    b, se = slope_se(q.arena_num, q["diff"], q.cl)
    o["m2_slope_stat_vs_line"] = {"slope": r(b), "se": r(se)}
    o["m3"] = [bets(q, t) for t in TS]
    for nm, col in (("pinnacle", "pinnacle_nv"), ("draftkings", "draftkings_nv"), ("fanduel", "fanduel_nv")):
        s = q[q[col].notna()]
        if len(s) > 50:
            b, se = slope_se(s.arena_num, s.over - s[col], s.cl)
            o[f"slope_vs_{nm}"] = {"n": int(len(s)), "slope": r(b), "se": r(se)}
    return o


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", choices=["tuning", "holdout"], required=True)
    ap.add_argument("--hist", required=True)
    a = ap.parse_args(argv)
    hist = Path(a.hist)
    nums = arena_numbers()
    tun_file = OUT / "nba_arena_assists_lines_check_tuning.json"
    seasons = TUNING if a.stage == "tuning" else HOLDOUT
    if a.stage == "holdout":
        tun = json.loads(tun_file.read_text())
        if not tun["gate"]["met"]:
            raise SystemExit("tuning gate not met: the holdout is not read")
        t_star = tun["gate"]["T"]
    parts, acct = [], []
    for s in seasons:
        m, ac = load(s, hist, nums)
        parts.append(m)
        acct.append(ac)
    p = pd.concat(parts, ignore_index=True)
    vis, home = p[~p.is_home], p[p.is_home]
    res = {"stage": a.stage, "seasons": list(seasons), "accounting": acct, "visiting": measures(vis),
           "visiting_by_season": {str(s): measures(vis[vis.season == s]) for s in seasons},
           "home_reported_only": measures(home)}
    v = res["visiting"]
    if a.stage == "tuning":
        best = max(v["m3"], key=lambda b: (b["ret"], -b["T"]))
        met = bool(v["m1_slope_hit_vs_price"]["slope"] > 0 and v["m2_slope_stat_vs_line"]["slope"] > 0 and best["ret"] > 0)
        res["gate"] = {"T": best["T"], "m3_ret": best["ret"], "met": met}
    else:
        b3 = next(b for b in v["m3"] if b["T"] == t_star)
        m1, m2 = v["m1_slope_hit_vs_price"], v["m2_slope_stat_vs_line"]
        each = {"m1": bool(m1["slope"] > m1["se"]), "m2": bool(m2["slope"] > m2["se"]), "m3": bool(b3["ret"] > b3["se"])}
        res["verdict"] = {"T": t_star, "m3": b3, "each_by_1se": each, "enough_bets": bool(b3["bets"] >= 100),
                          "result": ("too small to judge" if b3["bets"] < 100 else "passes" if all(each.values())
                                     else "not kept" if not any(each.values()) else "trade-off")}
    OUT.mkdir(exist_ok=True)
    f = OUT / f"nba_arena_assists_lines_check_{a.stage}.json"
    f.write_text(json.dumps(res, indent=1) + "\n")
    print(json.dumps({k: res[k] for k in res if k not in ("accounting",)}, indent=1))
    print(json.dumps(acct))


if __name__ == "__main__":
    main()
