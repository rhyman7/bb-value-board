"""One-time (N4, Dec 30, 2026): which team each college line-log row's numbers belong to, for rows logged
before the log had a "home" column. Writes data/refs/cbb_line_homes.csv (game_id, fetched_at, home).

    python scripts/backfill_line_homes.py        # needs the full git history (git fetch --unshallow)

Each board build writes the log and the feed (docs/feed/cbb.json) in the same commit, and the feed names
the home team. A row takes its team from the feed of the build that logged it: same game, same spread and
same model margin. A row with no such feed is left out and counted; the readers leave it as it is.
"""
import json
import subprocess
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from nbamodel import lines  # noqa: E402

FEED = "docs/feed/cbb.json"


def main():
    log = pd.read_csv(lines.LOG["cbb"], dtype={"game_id": str})
    commits = subprocess.run(["git", "log", "--format=%H", "--", FEED], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split()
    seen = {}
    for c in commits:
        r = subprocess.run(["git", "show", f"{c}:{FEED}"], cwd=ROOT, capture_output=True, text=True)
        try:
            feed = json.loads(r.stdout)
        except ValueError:
            continue
        for g in feed.get("games", []):
            seen.setdefault((str(g["id"]), g.get("mkt_spread"), g.get("margin")), {})[pd.Timestamp(feed["generatedAt"])] = g["home"]
    rows, lost = [], 0
    for r in log.itertuples():
        t = pd.Timestamp(r.fetched_at)
        near = {abs(t - k): h for k, h in seen.get((r.game_id, r.close_spread, r.model_margin), {}).items()}
        if near and min(near) <= pd.Timedelta(minutes=30):
            rows.append((r.game_id, r.fetched_at, near[min(near)]))
        else:
            lost += 1
    out = pd.DataFrame(rows, columns=["game_id", "fetched_at", "home"])
    out.to_csv(lines.HOMES["cbb"], index=False)
    print(f"{len(log)} rows, {len(out)} with a team, {lost} without")


if __name__ == "__main__":
    main()
