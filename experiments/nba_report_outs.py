"""P1, version B inputs: who the league's official injury report listed Out or Doubtful before each
past game, turned into the two game-level inputs the board would have had.

Runs on a GitHub runner (the cloud workspace cannot reach NBA.com), one season per run:

    python -m experiments.nba_report_outs 2024

For each regular-season game: the last report labelled at least an hour before tip (stepping back if
that one is missing), the rows for the two teams on that game date with status Out or Doubtful, and
their names matched to box-score player ids. Then, with the same code the test uses:
  lineup strength   experiments.nba_bettime_test.known_strength with those players taken out
  missing players   availability.missing_value(listed=...): the value of the listed regulars

Writes only game-level numbers (experiments/out/nba_bettime/b_features_<season>.csv) and counts
(b_accounting_<season>.json). No player-level table is saved. No Odds API credits.
"""
from __future__ import annotations

import json
import re
import sys
import time
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd

from nbamodel import availability, data, impact

from .nba_bettime_test import OUT, known_strength

LEAD_MIN = 60
NEW_FMT = datetime(2025, 12, 22, 9, 0)        # reports every 15 minutes from here; hourly before
SUFFIX = {"jr", "sr", "ii", "iii", "iv", "v"}
OUT_STATUS = {"out", "doubtful"}


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower()
    parts = [p for p in re.sub(r"[^a-z ]", "", s.replace("-", " ")).split() if p not in SUFFIX]
    return " ".join(parts)


def first_last(name: str) -> str:
    """'Porter Jr., Michael' -> 'michael porter'."""
    if "," in str(name):
        last, first = str(name).split(",", 1)
        return norm(first + " " + last)
    return norm(name)


def candidates(target: datetime):
    """Report labels to try, newest first: the one at or before `target`, then earlier ones."""
    t = target
    if t >= NEW_FMT:
        t = t.replace(minute=(t.minute // 15) * 15, second=0, microsecond=0)
        steps = [timedelta(minutes=15)] * 8 + [timedelta(hours=1)] * 10
    else:
        t = t.replace(minute=0, second=0, microsecond=0)
        steps = [timedelta(hours=1)] * 14
    yield t
    for st in steps:
        t = t - st
        yield t


def main(season: int):
    from nbainjuries import injury

    g = data.games(season)
    sched = data.schedule(season)
    tip = dict(zip(sched.game_id.astype(str), sched.game_date_time))
    tb = data.team_box(season)
    team_id = {norm(n): int(t) for t, n in zip(tb.team_id, tb.team_display_name)}
    # identity only: every name that appears in any season's box scores
    by_name = defaultdict(set)
    teams_of = defaultdict(set)
    for s in range(2016, 2028):
        try:
            pb = availability.player_box(s)
        except Exception:
            continue
        pb = pb.dropna(subset=["athlete_id", "team_id", "athlete_display_name"])
        for a, n, t in zip(pb.athlete_id, pb.athlete_display_name, pb.team_id):
            by_name[norm(n)].add(int(a))
            if s in (season - 1, season):
                teams_of[int(a)].add(int(t))

    cache = {}
    # parsed reports are kept on the runner's disk while the job runs (never committed), so a
    # restart after the PDF reader crashes picks up where it stopped
    tmp = Path("/tmp/nba_reports") / str(season)
    tmp.mkdir(parents=True, exist_ok=True)

    def report(ts: datetime):
        if ts not in cache:
            f = tmp / (ts.strftime("%Y%m%d_%H%M") + ".pkl")
            miss = f.with_suffix(".none")
            if f.exists():
                cache[ts] = pd.read_pickle(f)
            elif miss.exists():
                cache[ts] = None
            else:
                miss.write_text("trying")          # a crash on this report leaves it marked missing
                try:
                    df = injury.get_reportdata(ts, return_df=True)
                    cache[ts] = df if df is not None and len(df) else None
                except Exception as e:        # missing hour, 403, or a page the parser cannot read
                    cache[ts] = None
                    print("  no report", ts, type(e).__name__, flush=True)
                if cache[ts] is not None:
                    cache[ts].to_pickle(f)
                    miss.unlink()
                time.sleep(1.0)
        return cache[ts]

    listed, meta = {}, []
    cnt = Counter()
    unmatched = Counter()
    for x in g.itertuples():
        t = tip.get(x.game_id)
        row = {"game_id": x.game_id, "found": False, "label": None, "lag_min": None,
               "n_listed_h": 0, "n_listed_a": 0, "n_matched_h": 0, "n_matched_a": 0}
        cnt["games"] += 1
        if t is None or pd.isna(t):
            cnt["no_tip_time"] += 1
            meta.append(row)
            continue
        tip_et = t.tz_localize(None) if t.tzinfo is None else t.tz_convert("America/New_York").tz_localize(None)
        tip_et = tip_et.to_pydatetime()
        df = None
        for ts in candidates(tip_et - timedelta(minutes=LEAD_MIN)):
            df = report(ts)
            if df is not None:
                row.update(found=True, label=ts.strftime("%Y-%m-%d %H:%M"), lag_min=int((tip_et - ts).total_seconds() // 60))
                break
        if df is None:
            cnt["no_report"] += 1
            meta.append(row)
            continue
        cnt["with_report"] += 1
        gd = pd.to_datetime(df["Game Date"], errors="coerce").dt.date
        day = df[gd == tip_et.date()]
        if day.empty:
            cnt["report_without_this_date"] += 1
        for side, tid in (("h", int(x.home_id)), ("a", int(x.away_id))):
            rows = day[day["Team"].map(lambda v: team_id.get(norm(v))) == tid]
            if rows.empty:
                cnt["team_not_on_report"] += 1
            rows = rows[rows["Current Status"].astype(str).str.strip().str.lower().isin(OUT_STATUS)]
            ids = set()
            for nm in rows["Player Name"].dropna():
                cnt["listed_rows"] += 1
                cand = by_name.get(first_last(nm), set())
                here = [a for a in cand if tid in teams_of.get(a, ())]
                pick = here[0] if len(here) == 1 else (next(iter(cand)) if len(cand) == 1 else None)
                if pick is None:
                    cnt["listed_unmatched"] += 1
                    unmatched[first_last(nm)] += 1
                else:
                    cnt["listed_matched"] += 1
                    ids.add(pick)
            listed[(x.game_id, tid)] = ids
            row["n_listed_" + side] = int(len(rows))
            row["n_matched_" + side] = len(ids)
        meta.append(row)

    fits, index = impact.walk([season])
    st = known_strength([season], fits, index, listed)
    both = pd.concat([data.games(season - 1), g], ignore_index=True)
    mv = availability.missing_value(both, [season - 1, season], listed=listed)
    mv = mv[mv.game_id.isin(set(g.game_id))][["game_id", "miss_h", "miss_a"]]
    out = pd.DataFrame(meta).merge(st, on="game_id", how="left").merge(mv, on="game_id", how="left")
    OUT.mkdir(parents=True, exist_ok=True)
    out.to_csv(OUT / f"b_features_{season}.csv", index=False)
    acct = dict(cnt)
    acct.update(season=season, reports_fetched=sum(v is not None for v in cache.values()), reports_missing=sum(v is None for v in cache.values()),
                unmatched_distinct=len(unmatched), median_lag_min=float(pd.Series([m["lag_min"] for m in meta if m["lag_min"] is not None]).median()),
                games_with_someone_cut=int(((out.cut_h.fillna(0) + out.cut_a.fillna(0)) > 0).sum()))
    (OUT / f"b_accounting_{season}.json").write_text(json.dumps(acct, indent=1))
    print(json.dumps(acct, indent=1))
    print("most common unmatched (identity check, not saved):", unmatched.most_common(12))


if __name__ == "__main__":
    main(int(sys.argv[1]))
