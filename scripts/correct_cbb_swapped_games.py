"""One-time correction (N4 part 1): college Past nights games graded on the wrong team's score or line.

    python scripts/correct_cbb_swapped_games.py            # dry run: prints every game before and after
    python scripts/correct_cbb_swapped_games.py --write    # rewrites the nights and adds the correction marker

Run once, after the match-by-team fix is merged and with Ryan's OK of the list.
1. Score: a game whose home and away teams were swapped after it was frozen had the final put on the wrong
   team. The final is taken again from hoopR's box scores, by team.
2. Market line: until the fix, ESPN's scoreboard line was joined by game id, so a game our schedule listed
   the other way round was frozen with the other team's line. From Dec 1, 2026 Pinnacle's last line before
   tip is on file (docs/lines/circa/, matched by team name): a frozen line with the opposite favourite, and
   within 3 points of Pinnacle's once turned round, is turned round (both must be 2 or more from zero).
   Moneylines swap with it. Games before Dec 1 have no second book on file and are not touched.
The model's own numbers and the totals never change.
"""
from __future__ import annotations

import argparse
import copy
import json
import re
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from cbbmodel import data  # noqa: E402
from experiments.opening_lines import _norm  # noqa: E402
from nbamodel import archive  # noqa: E402

MARKER = ROOT / "data" / "corrections" / "cbb-swapped-games.json"
SEASON = 2027


def pinnacle():
    """{(ET date, team name): that team's expected margin} from the last pre-tip Pinnacle spread."""
    out = {}
    for f in sorted((ROOT / "docs" / "lines" / "circa").glob("cbb_*.csv")):
        c = pd.read_csv(f)
        c = c[(c.book == "pinnacle") & (c.market == "spreads") & (c.side == "home")]
        c = c.assign(com=pd.to_datetime(c.commence, utc=True), sn=pd.to_datetime(c.snapshot, utc=True))
        c = c[c.sn < c.com].sort_values("sn").groupby("event_id").last()
        for r in c.itertuples():
            day = r.com.tz_convert("America/New_York").date().isoformat()
            out[(day, _norm(r.home))], out[(day, _norm(r.away))] = -r.line, r.line
    return out


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--write", action="store_true")
    a = a.parse_args()
    if a.write and MARKER.exists():
        raise SystemExit("already done: " + MARKER.name)
    res = {r.game_id: r for r in data.games(SEASON, refresh=True).itertuples()}
    sched = data.schedule(SEASON)
    name = {}
    for r in sched.itertuples():
        name[r.home_abbreviation], name[r.away_abbreviation] = _norm(r.home_display_name), _norm(r.away_display_name)
    pin, rows, files, before, after = pinnacle(), [], [], [], []
    for p in sorted((archive.ROOT / "cbb").glob("????-??-??.json")):
        night = json.loads(p.read_text())
        hit = False
        for gid, g in night["games"].items():
            old = copy.deepcopy(g)
            v = pin.get((g["date"], name.get(g["home"])))
            if v is None and (w := pin.get((g["date"], name.get(g["away"])))) is not None:
                v = -w
            sp, why = g.get("mkt_spread"), []
            if v is not None and sp is not None and min(abs(v), abs(sp)) >= 2 and v * sp < 0 and abs(v + sp) <= 3:
                g["mkt_spread"], g["mkt_ml_home"], g["mkt_ml_away"] = 0.0 - sp, g.get("mkt_ml_away"), g.get("mkt_ml_home")
                why.append("line")
            if g.get("final") and gid in res:
                r = res[gid]
                pts = archive.points_for(g, int(r.pts_h), int(r.pts_a), r.home, r.away)
                if pts != (g["final"]["home"], g["final"]["away"]):
                    if pts != (g["final"]["away"], g["final"]["home"]):
                        print("score differs, not a swap; left alone:", p.stem, g["away"], g["home"], g["final"], pts)
                        pts = (g["final"]["home"], g["final"]["away"])
                    else:
                        why.append("score")
                if why:
                    archive.grade_game(g, *pts, league="cbb")
            before.append(old)
            after.append(g)
            if why:
                hit = True
                f = lambda x: f"{x['away']} {x['final']['away']}, {x['home']} {x['final']['home']}" if x.get("final") else "not final"
                rows.append({"date": g["date"], "game": f"{g['away']} at {g['home']}", "fixed": "+".join(why), "score_before": f(old), "score_after": f(g),
                             "home_line_before": sp, "home_line_after": g["mkt_spread"], "model": g["margin"],
                             "ats": f"{old.get('ats')} > {g.get('ats')}", "su": f"{old.get('su')} > {g.get('su')}"})
        if hit:
            files.append(p.relative_to(ROOT).as_posix())
            if a.write:
                p.write_text(json.dumps(night, indent=1, allow_nan=False))
    print(pd.DataFrame(rows).to_string())
    s = {"games_changed": len(rows), "scores": sum("score" in r["fixed"] for r in rows), "lines": sum("line" in r["fixed"] for r in rows),
         "before": archive.summarize(before), "after": archive.summarize(after)}
    print(json.dumps(s, indent=1))
    if a.write:
        MARKER.parent.mkdir(parents=True, exist_ok=True)
        MARKER.write_text(json.dumps({"decision": "N4 part 1, claude/fix-decisions.md", "date": pd.Timestamp.now("America/New_York").date().isoformat(),
                                      "files": files, **s, "games": rows}, indent=1))


if __name__ == "__main__":
    main()
