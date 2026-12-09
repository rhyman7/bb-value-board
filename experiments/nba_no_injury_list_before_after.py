"""Before-and-after for the NBA build when no injury list can be read (Dec 9, 2026; Ryan's option C;
plan: CFB/NFL Model doc claude/plan-nba-no-injury-list-2026-12-09.md).

No real failed night is on record, so the case is staged. One slate is built three ways from the
same downloads (scripts/reach_net.py records the first build and replays it for the others):

  read    the list as ESPN gives it now (the truth for this build)
  none    no list can be read and none is saved: full rosters (what the board did before, and
          still does when nothing was read in the last 18 hours)
  carry   no list can be read; the last committed build's list (the feed's outIds) is carried

    python experiments/nba_no_injury_list_before_after.py

Prints the comparison and writes experiments/out/nba_no_injury_list_before_after.json. Commits
nothing, changes nothing on the board (it restores docs/ and data/ with git after each build), and
makes no Odds API call (reach_net refuses them), so no prop lines are read and no pick is logged
in any of the three. Needs a clean git tree.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import whats_live_reach as W  # noqa: E402

FEED = ROOT / "docs" / "feed" / "nba.json"
OUT = ROOT / "experiments" / "out" / "nba_no_injury_list_before_after.json"
NET = Path(os.environ.get("RUNNER_TEMP", "/tmp")) / "no_injury_list_net"
TMP = Path(os.environ.get("RUNNER_TEMP", "/tmp")) / "no_injury_list_tmp"
ET = ZoneInfo("America/New_York")
STATS = ("minutes", "points", "rebounds", "assists", "threes")


def build(mode: str, net_mode: str) -> tuple[dict | None, str]:
    """One board build. The injury reader is patched in the build's own process; nothing in the
    repo is edited."""
    last = TMP / f"last_{mode}.json"
    pre = ["import sys; sys.path.insert(0, 'scripts'); import reach_net", "from pathlib import Path",
           "import nbamodel.injuryreport as IR", f"IR.LAST = Path({str(last)!r})"]
    if mode in ("none", "carry"):
        pre.append("IR.read = lambda season=None: (None, None)")
    pre.append(f"reach_net.run({net_mode!r}, {str(NET)!r}, 'nbamodel.pipeline')")
    env = {k: v for k, v in os.environ.items() if k != "ODDS_API_KEY"}
    r = subprocess.run([sys.executable, "-c", "; ".join(pre)], cwd=ROOT, capture_output=True, text=True, env=env)
    log = r.stdout + r.stderr
    feed = json.loads(FEED.read_text()) if r.returncode == 0 and FEED.exists() else None
    W.restore()
    return feed, log


def players(feed: dict) -> dict:
    out = {}
    for g in feed["games"]:
        for side in ("home", "away"):
            for p in (g.get("players") or {}).get(side, []) or []:
                out[(g["id"], p["id"])] = p
    return out


def compare(a: dict, b: dict, label: str) -> dict:
    """b against a (a is the truth)."""
    pa, pb = players(a), players(b)
    moves = []
    for k in sorted(set(pa) & set(pb)):
        d = {s: round((pb[k].get(s) or 0) - (pa[k].get(s) or 0), 1) for s in STATS}
        if abs(d["minutes"]) >= 1 or abs(d["points"]) >= 1:
            moves.append({"name": pa[k]["name"], "team": pa[k]["team"], **d})
    only_b = [pb[k]["name"] + " (" + pb[k]["team"] + ")" for k in sorted(set(pb) - set(pa))]
    only_a = [pa[k]["name"] + " (" + pa[k]["team"] + ")" for k in sorted(set(pa) - set(pb))]
    ga, gb = {g["id"]: g for g in a["games"]}, {g["id"]: g for g in b["games"]}
    games = []
    for i in ga:
        if i in gb:
            games.append({"game": f"{ga[i]['away']} @ {ga[i]['home']}", "date": ga[i]["date"],
                          "model_margin": [ga[i].get("margin"), gb[i].get("margin")],
                          "model_win": [ga[i].get("model_win_prob"), gb[i].get("model_win_prob")],
                          "card_projection": [ga[i].get("projection"), gb[i].get("projection")],
                          "card_win": [ga[i].get("win_prob"), gb[i].get("win_prob")]})
    moves.sort(key=lambda m: -abs(m["points"]))
    return {"label": label, "players_compared": len(set(pa) & set(pb)), "players_moved": len(moves),
            "projected_here_but_out_in_truth": only_b, "out_here_but_projected_in_truth": only_a,
            "largest_moves": moves[:12], "games": games,
            "games_model_margin_moved": sum(1 for g in games if None not in g["model_margin"] and abs(g["model_margin"][1] - g["model_margin"][0]) >= 0.1),
            "games_card_projection_moved": sum(1 for g in games if g["card_projection"][0] != g["card_projection"][1])}


def main() -> int:
    if W._git("status", "--porcelain").strip():
        print("The git tree has changes. Commit or stash them first.")
        return 1
    for d in (NET, TMP):
        shutil.rmtree(d, ignore_errors=True)
        d.mkdir(parents=True)
    now = datetime.now(ET)
    prior = json.loads(FEED.read_text())
    ids = prior.get("outIds") or []
    read_at = datetime.fromisoformat(prior["generatedAt"]).astimezone(ET)
    age = (now - read_at).total_seconds() / 3600
    staged = not 0 <= age < 18
    if staged:            # the committed build is too old to carry: stage it as read 6 hours ago, and say so
        read_at = now - timedelta(hours=6)
    (TMP / "last_carry.json").write_text(json.dumps({"readAt": read_at.isoformat(timespec="seconds"), "source": prior.get("injurySource"),
                                                     "out": {str(a): "out" for a in ids}, "returns": {}, "misses": []}))
    res, feeds = {"run_at": now.isoformat(timespec="seconds"), "carried_list": {"players": len(ids), "read_at": read_at.isoformat(timespec="seconds"),
                  "age_hours": round(age, 1), "age_staged": staged, "note": "the last committed build's outIds; statuses and return dates are not in the feed, so every one counts as out with no return date"}}, {}
    for mode, net in (("read", "record"), ("none", "replay"), ("carry", "replay")):
        feed, log = build(mode, net)
        if feed is None:
            print(f"BUILD {mode} FAILED:\n{log[-3000:]}")
            return 1
        feeds[mode] = feed
        lines = [x for x in log.splitlines() if "injur" in x.lower() or "INJURY" in x or "prop picks" in x]
        res[mode] = {"injuryReport": feed.get("injuryReport"), "injurySource": feed.get("injurySource"), "injuryAsOf": feed.get("injuryAsOf"),
                     "listed": len(feed.get("outIds") or []), "games": len(feed["games"]), "players": len(players(feed)), "log": lines[-8:]}
    truth = set(feeds["read"].get("outIds") or [])
    res["carried_list"]["in_truth_too"] = len(truth & set(map(str, ids)))
    res["carried_list"]["truth_listed"] = len(truth)
    res["none_vs_read"] = compare(feeds["read"], feeds["none"], "full rosters against the list as read")
    res["carry_vs_read"] = compare(feeds["read"], feeds["carry"], "carried list against the list as read")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
