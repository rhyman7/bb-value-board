"""Fix E10 (Dec 4, 2026): college basketball, bet the model's side at the first logged line.

Pre-set test. Plan written before the run: CFB/NFL Model project doc
`claude/plan-cbb-bet-model-at-open-2026-12-04.md`. Research only: changes no board.

Data: `docs/lines/cbb_lines.csv` (the live line log: ESPN's spread, + = home favored, and the board's
model margin from the same run) and hoopR results (`cbbmodel.data.games`).

Bet: the model's side of the FIRST logged spread for a game, one unit at -110. Edge = |model_margin -
first spread| from that same row. Versions: A 0+, B 2+, C 3+, D 4+. Exactly on the line = no bet.

Measures ("current" is no bet: 0 on each):
  M1 line move toward the model, pts: last logged spread - first, signed toward the bet (games with
     2+ logged lines);
  M2 CLV after vig: Phi(move / sigma) - 0.5238, sigma = sd(margin - last spread) on TUNING games,
     frozen (games with 2+ logged lines);
  M3 return at -110, pushes 0 (all bets).

Rule: a version must be > 0 on all 3 on tuning (games tipping on or before 2026-12-03). If none is,
the holdout is not read. Tie-break: highest tuning M2, then more bets. Kept only if > 0 on all 3 on
tuning and holdout, each holdout measure >= 1 SE. Holdout = games first logged and tipping
2026-12-04 .. 2027-01-10, graded on or after 2027-01-11 (pass --holdout then).

Totals and moneylines are reported only.

    python -m experiments.cbb_bet_at_open_test            # tuning only
    python -m experiments.cbb_bet_at_open_test --holdout  # only if a version passed tuning
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import norm

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from cbbmodel import data  # noqa: E402
from nbamodel import scoring  # noqa: E402

LOG = ROOT / "docs" / "lines" / "cbb_lines.csv"
OUT = ROOT / "experiments" / "out" / "cbb_bet_at_open_test.json"
TUNING_END = pd.Timestamp("2026-12-03")
HOLD_START, HOLD_END = pd.Timestamp("2026-12-04"), pd.Timestamp("2027-01-10")
VERSIONS = {"A": 0.0, "B": 2.0, "C": 3.0, "D": 4.0}
BREAK_EVEN = 110 / 210


def se(x):
    x = np.asarray(x, float)
    return float(x.std(ddof=1) / math.sqrt(len(x))) if len(x) > 1 else float("nan")


def se_cluster(x, groups):
    x = np.asarray(x, float)
    g = pd.Series(x - x.mean()).groupby(np.asarray(groups)).sum()
    n, k = len(x), len(g)
    return float(math.sqrt((g ** 2).sum() * k / max(1, k - 1)) / n) if k > 1 else float("nan")


def build(log, res):
    acc = {"log_rows": int(len(log)), "log_games": int(log.game_id.nunique())}
    log = log.copy()
    log["fetched_at"] = pd.to_datetime(log.fetched_at, utc=True)
    log = log.sort_values(["game_id", "fetched_at"])
    sp = log.dropna(subset=["close_spread"])
    acc["rows_no_spread"] = int(len(log) - len(sp))
    first = sp.groupby("game_id").first()
    last = sp.groupby("game_id").last()
    d = pd.DataFrame({
        "open": first.close_spread, "model": first.model_margin, "first_at": first.fetched_at,
        "close": last.close_spread, "n_lines": sp.groupby("game_id").size(),
        "open_total": first.close_total, "model_total": first.model_total, "close_total": last.close_total,
    }).reset_index()
    d["game_id"] = d.game_id.astype(str)
    acc["games_with_spread"] = int(len(d))
    m = d.merge(res, on="game_id", how="left")
    acc["no_result"] = int(m.margin.isna().sum())
    m = m.dropna(subset=["margin"])
    acc["matched_result"] = int(len(m))
    return m, acc


def bets(d, k):
    edge = d.model - d.open
    sel = (edge.abs() >= k) & (edge != 0)
    b = d[sel].copy()
    b["sgn"] = np.sign(edge[sel])
    b["move"] = (b.close - b.open) * b.sgn
    r = np.sign(b.margin - b.open) * b.sgn
    b["ret"] = np.where(r > 0, 100 / 110, np.where(r < 0, -1.0, 0.0))
    b["w"], b["l"], b["p"] = (r > 0).astype(int), (r < 0).astype(int), (r == 0).astype(int)
    return b


def measure(b, sigma):
    mv = b[b.n_lines >= 2]
    clv = norm.cdf(mv.move / sigma) - BREAK_EVEN
    date = b.date.dt.strftime("%Y-%m-%d")
    out = {
        "bets": int(len(b)), "record": f"{int(b.w.sum())}-{int(b.l.sum())}-{int(b.p.sum())}",
        "bets_2plus_lines": int(len(mv)),
        "M1_move_pts": [round(float(mv.move.mean()), 3), round(se(mv.move), 3)],
        "M1_moved_toward_pct": round(100 * float((mv.move > 0).sum()) / max(1, int((mv.move != 0).sum())), 1),
        "M2_clv_after_vig_pct": [round(100 * float(clv.mean()), 2), round(100 * se(clv), 2)],
        "M3_roi_pct": [round(100 * float(b.ret.mean()), 2), round(100 * se(b.ret), 2)],
        "M3_roi_se_by_date_pct": round(100 * se_cluster(b.ret, date), 2),
        "M1_se_by_date": round(se_cluster(mv.move, mv.date.dt.strftime("%Y-%m-%d")), 3),
    }
    out["passes_tuning_sign"] = all(out[m][0] > 0 for m in ("M1_move_pts", "M2_clv_after_vig_pct", "M3_roi_pct"))
    out["holdout_1se"] = all(out[m][0] >= out[m][1] for m in ("M1_move_pts", "M2_clv_after_vig_pct", "M3_roi_pct"))
    return out


def totals_report(d):
    out = {}
    d = d.dropna(subset=["open_total", "model_total", "close_total"])
    for k in (0, 3, 5):
        e = d.model_total - d.open_total
        s = d[(e.abs() >= k) & (e != 0)]
        sg = np.sign(s.model_total - s.open_total)
        r = np.sign(s.total - s.open_total) * sg
        ret = np.where(r > 0, 100 / 110, np.where(r < 0, -1.0, 0.0))
        mv = ((s.close_total - s.open_total) * sg)[s.n_lines >= 2]
        out[f"{k}+"] = {"bets": int(len(s)), "record": f"{int((r > 0).sum())}-{int((r < 0).sum())}-{int((r == 0).sum())}",
                        "roi_pct": [round(100 * float(ret.mean()), 2), round(100 * se(ret), 2)],
                        "move_pts": [round(float(mv.mean()), 3), round(se(mv), 3)]}
    return out


def main(holdout=False):
    log = pd.read_csv(LOG)
    res = data.games(2027, refresh=True)[["game_id", "date", "margin", "total", "neutral"]]
    res["game_id"] = res.game_id.astype(str)
    res["date"] = pd.to_datetime(res.date).dt.tz_localize(None).dt.normalize()
    d, acc = build(log, res)
    tune = d[d.date <= TUNING_END]
    acc["tuning_games"] = int(len(tune))
    acc["after_tuning_dropped"] = int((d.date > TUNING_END).sum())
    acc["tuning_one_line_games"] = int((tune.n_lines == 1).sum())
    acc["tuning_neutral_games"] = int(tune.neutral.fillna(False).sum())
    sigma = float((tune.margin - tune.close).std(ddof=1))
    out = {"sigma_frozen": round(sigma, 3), "sample": acc, "tuning": {}}
    for v, k in VERSIONS.items():
        out["tuning"][v] = measure(bets(tune, k), sigma)
    passing = [v for v in VERSIONS if out["tuning"][v]["passes_tuning_sign"]]
    if passing:
        chosen = max(passing, key=lambda v: (out["tuning"][v]["M2_clv_after_vig_pct"][0], out["tuning"][v]["bets"]))
    else:
        chosen = None
    out["chosen"] = chosen
    out["holdout"] = "not read: no version passed tuning" if chosen is None else "not yet due (games tipping 2026-12-04..2027-01-10)"
    if holdout and chosen:
        h = d[(d.date >= HOLD_START) & (d.date <= HOLD_END) & (d.first_at >= pd.Timestamp(HOLD_START, tz="America/New_York"))]
        out["holdout"] = measure(bets(h, VERSIONS[chosen]), sigma)
    # reported only
    out["totals_reported_only"] = totals_report(tune)
    a = bets(tune, 0.0)
    y = (np.sign(a.margin - a.open) * a.sgn > 0).astype(float)[a.margin != a.open]
    a = a[a.margin != a.open]
    p_model = norm.cdf((a.model - a.open).abs() / sigma)
    out["murphy_model_side_cover_vs_coinflip"] = scoring.murphy_pair(np.full(len(a), 0.5), np.asarray(p_model), np.asarray(y))
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(out, indent=1, default=str))
    print(json.dumps(out, indent=1, default=str))


if __name__ == "__main__":
    main(holdout="--holdout" in sys.argv)
