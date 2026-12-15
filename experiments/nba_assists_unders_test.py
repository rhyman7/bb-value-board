"""Pre-set test: NBA assists unders on tough matchups (plan written Dec 10, 2026, before any result
was read; Project doc `claude/plan-nba-assists-unders-tough-matchups-2026-12-10.md`; recheck row
`claude/january-recheck-additions-dec10-nba-assists-unders.md`).

Committed Dec 15, 2026 (open item A14), before the April run, and NOT run on the judging window
when committed. The rule below is copied from the plan and is not to be changed. The only
difference from the Dec 10 interim script is plumbing: matchups.json versions are read from the
repo's own git history (`git log` / `git show`) instead of a commit list in /tmp and raw GitHub URLs,
and the window has explicit --start / --end dates. The selection, pricing, grading and standard
error are the interim script's, line for line.

THE BET (fixed Dec 10, 2026)
  The under on a player's NBA assists main line when that day's Matchup grades page posted his
  assists grade at -1.0 SD or lower (stats.assists.sd <= -1.0) with evidence not "Thin".
  One $10 unit at the logged price. No other filter. The board's own assists projection is not
  part of the rule.

DATA
  Grades:  docs/nba/matchups.json, the last version committed at or before 6:00 PM ET that day
           (before the first evening tip, so nothing after tip is used), and only if its `date`
           is that day. Days with no such version are skipped (count reported).
  Lines:   docs/players/nba_log.csv: consensus line_assists, median price over_/under_assists.
           Rows with either price inside +/-100 are left out, as the board's prop record does.
  Results: hoopR box scores (player_box_2027, regular season), players with minutes > 0.
           Pushes (assists == line) and players who didn't play are left out.

JUDGED ON
  Every 2026-27 regular-season game from Nov 30, 2026 to the season's end. Final read at the
  "Basketball end-of-season rechecks" (Apr 19, 2027). The January run skips it.

BAR (the Recommended list's bar)
  Return per bet above 0 by at least 1 standard error (clustered by game) = PROVISIONAL;
  by at least 2 SE = PROVEN. Below 1 SE it isn't a strategy: CLOSED, listed under
  "Not for recheck". Anything that passes comes to Ryan as a plan (a tag on the prop picks,
  no stake) before anything shows on a board.

REPORTED, NOT JUDGED
  Every assists under (baseline); unders at -0.4 SD or lower ("Tough"), not Thin; overs at
  +1.0 SD or higher, not Thin; the interim stretch (Nov 30 - Dec 8, read Dec 10) apart from the
  rest. If the log carries Ryan's-books prices by April (columns my_over_assists /
  my_under_assists), the bet is also reported at those prices, not judged.

DISCLOSURES
  The median price is not the price Ryan would take. No Odds API credits.

    python experiments/nba_assists_unders_test.py --end 2027-04-12

Needs the full git history of docs/nba/matchups.json (on a runner: actions/checkout fetch-depth 0).
Prints the result and writes experiments/out/nba_assists_unders_test.json. Changes nothing on any board.
"""
from __future__ import annotations

import argparse
import collections
import json
import subprocess
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

MATCHUPS = "docs/nba/matchups.json"
LOG = ROOT / "docs" / "players" / "nba_log.csv"
OUT = ROOT / "experiments" / "out" / "nba_assists_unders_test.json"
ET = "America/New_York"

START = date(2026, 11, 30)          # grades live from Nov 30, 2026
INTERIM_END = date(2026, 12, 8)     # the stretch read on Dec 10, reported apart
SD_BET = -1.0                       # the bet
SD_TOUGH = -0.4                     # reported only
SD_OVER = 1.0                       # reported only


# ---------------------------------------------------------------- grades
def commits(path: str = MATCHUPS) -> list[tuple[str, str]]:
    """(sha, committer ISO time) for every commit that touched `path`."""
    if subprocess.run(["git", "rev-parse", "--is-shallow-repository"], cwd=ROOT, capture_output=True,
                      text=True).stdout.strip() == "true":
        sys.exit("Shallow clone: the grades need the full history of " + path + " (fetch-depth 0).")
    out = subprocess.run(["git", "log", "--format=%H %cI", "--", path], cwd=ROOT, capture_output=True,
                         text=True, check=True).stdout
    return [tuple(l.split()) for l in out.splitlines() if l.strip()]


def pick_versions(rows: list[tuple[str, str]], start: date, end: date) -> dict[date, str]:
    """For each ET day, the last version committed at or before 6:00 PM ET that day."""
    by_day = collections.defaultdict(list)
    for sha, ts in rows:
        t = pd.Timestamp(ts)
        by_day[t.tz_convert(ET).date()].append((t, sha))
    picked = {}
    for day, lst in by_day.items():
        if not (start <= day <= end):
            continue
        cut = pd.Timestamp(str(day) + " 18:00", tz=ET)       # before the first evening tip
        pre = sorted([x for x in lst if x[0] <= cut])
        if pre:
            picked[day] = pre[-1][1]
    return picked


def read_version(sha: str, path: str = MATCHUPS) -> dict:
    return json.loads(subprocess.run(["git", "show", f"{sha}:{path}"], cwd=ROOT, capture_output=True,
                                     text=True, check=True).stdout)


def grades_from(d: dict, day: date) -> list[dict]:
    """Assists grades from one matchups.json version; none if it isn't that day's page."""
    if d.get("date") != str(day):
        return []
    out = []
    for p in d["players"]:
        x = p["stats"]["assists"]
        out.append(dict(date=str(day), athlete_id=int(p["id"]), name=p["name"], sd=x["sd"], ev=x["evidence"]))
    return out


# ---------------------------------------------------------------- lines and results
def load_log(path: Path = LOG) -> pd.DataFrame:
    log = pd.read_csv(path)
    log = log[log.line_assists.notna() & (log.over_assists.abs() >= 100) & (log.under_assists.abs() >= 100)].copy()
    log["athlete_id"] = log.athlete_id.astype(int)
    return log


def load_box() -> pd.DataFrame:
    from nbamodel.data import _get, CACHE
    b = pd.read_parquet(_get("player_box/parquet/player_box_2027.parquet", CACHE / "player_box_2027.parquet", True))
    b = b[b.season_type == 2].copy()
    b["mins"] = pd.to_numeric(b.minutes, errors="coerce").fillna(0)
    b = b[b.mins > 0]
    b["athlete_id"] = b.athlete_id.astype(int)
    b["game_id"] = b.game_id.astype(str)
    b["ast"] = pd.to_numeric(b.assists, errors="coerce")
    return b[["game_id", "athlete_id", "ast"]]


def join(g: pd.DataFrame, log: pd.DataFrame, box: pd.DataFrame) -> pd.DataFrame:
    extra = [c for c in ("my_over_assists", "my_under_assists") if c in log]
    m = g.merge(log[["date", "game_id", "athlete_id", "line_assists", "over_assists", "under_assists"] + extra],
                on=["date", "athlete_id"])
    m["game_id"] = m.game_id.astype(str)
    m = m.merge(box, on=["game_id", "athlete_id"])
    return m[m.ast != m.line_assists]                       # pushes out


# ---------------------------------------------------------------- grading (the interim script's)
def dec(a):
    a = np.asarray(a, dtype=float)
    return np.where(a > 0, 1 + a / 100, 1 + 100 / np.abs(a))


def rec(df: pd.DataFrame, side: str, price_col: str | None = None) -> dict:
    """Flat $10 record. side 'u' or 'o'. SE of return per bet, clustered by game."""
    df = df if price_col is None else df[df[price_col].notna() & (df[price_col].abs() >= 100)]
    if not len(df):
        return {"n": 0}
    win = (df.ast < df.line_assists) if side == "u" else (df.ast > df.line_assists)
    pr = dec(df[price_col or f"{'under' if side == 'u' else 'over'}_assists"])
    ret = np.where(win, pr - 1, -1.0)
    s = pd.DataFrame({"r": ret, "g": df.game_id.values}).groupby("g").r.sum()
    se = float(np.sqrt(((s - ret.mean() * df.groupby("game_id").size().reindex(s.index)) ** 2).sum()) / len(df))
    return {"n": int(len(df)), "won": int(win.sum()), "return": round(float(ret.mean()), 3), "se": round(se, 3),
            "profit_10": round(float(ret.sum()) * 10, 2)}


def verdict(r: dict) -> str:
    if not r.get("n") or not r.get("se"):
        return "CLOSED (no bets)"
    z = r["return"] / r["se"]
    if z >= 2:
        return f"PROVEN ({z:.2f} SE)"
    if z >= 1:
        return f"PROVISIONAL ({z:.2f} SE)"
    return f"CLOSED: not a strategy ({z:.2f} SE)"


def report(m: pd.DataFrame) -> dict:
    ok = m[m.ev != "Thin"]
    bet = ok[ok.sd <= SD_BET]
    r = rec(bet, "u")
    out = {
        "lines_matched": int(len(m)),
        "THE BET (under, sd <= -1, not Thin)": r,
        "verdict": verdict(r),
        "reported, not judged": {
            "every assists under": rec(m, "u"),
            "under, sd <= -0.4 (Tough), not Thin": rec(ok[ok.sd <= SD_TOUGH], "u"),
            "over, sd >= +1, not Thin": rec(ok[ok.sd >= SD_OVER], "o"),
            "the bet, interim stretch (Nov 30 - Dec 8)": rec(bet[bet.date <= str(INTERIM_END)], "u"),
            "the bet, after the interim (Dec 9 on)": rec(bet[bet.date > str(INTERIM_END)], "u"),
            "thin share of sd <= -1": round(float((m[m.sd <= SD_BET].ev == "Thin").mean()), 3)
            if (m.sd <= SD_BET).any() else None,
        },
    }
    if "my_under_assists" in m:
        out["reported, not judged"]["the bet at Ryan's books' price"] = rec(bet, "u", "my_under_assists")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--start", type=date.fromisoformat, default=START)
    ap.add_argument("--end", type=date.fromisoformat, required=True,
                    help="last regular-season date (ET) to grade; every game must be final")
    a = ap.parse_args(argv)
    picked = pick_versions(commits(), a.start, a.end)
    grades = []
    for day, sha in sorted(picked.items()):
        grades += grades_from(read_version(sha), day)
    m = join(pd.DataFrame(grades), load_log(), load_box())
    out = {"window": [str(a.start), str(a.end)], "days_with_grades": len({x["date"] for x in grades}), **report(m)}
    print(json.dumps(out, indent=1, default=str))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    json.dump(out, open(OUT, "w"), indent=1, default=str)


if __name__ == "__main__":
    main()
