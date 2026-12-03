"""Probe: does The Odds API carry Kalshi's NBA player props, and what does reading them cost?

    python -m experiments.kalshi_props_probe        (GitHub Actions only: needs ODDS_API_KEY)

Research only (Dec 3, 2026; Ryan asked for it). Reads one upcoming NBA game three ways and prints
what came back and the credits each call cost. Writes nothing and changes nothing on the boards.
"""
from __future__ import annotations

import json
from collections import Counter, defaultdict

from oddsapi import client

MAIN = ["player_points", "player_rebounds", "player_assists", "player_threes"]
ALT = [m + "_alternate" for m in MAIN]


def summarize(ev: dict) -> dict:
    out = {}
    for bk in ev.get("bookmakers", []):
        per = {}
        for m in bk.get("markets", []):
            oc = m.get("outcomes", [])
            players = {o.get("description") for o in oc if o.get("description")}
            sides = Counter(str(o.get("name")) for o in oc)
            pts = sorted({o.get("point") for o in oc if o.get("point") is not None})
            per[m.get("key")] = {"outcomes": len(oc), "players": len(players), "sides": dict(sides),
                                 "points_sample": pts[:8], "last_update": m.get("last_update")}
        out[bk.get("key")] = per
    return out


def sample(ev: dict, book: str, n: int = 12) -> list:
    rows = []
    for bk in ev.get("bookmakers", []):
        if bk.get("key") != book:
            continue
        for m in bk.get("markets", []):
            for o in m.get("outcomes", [])[:n]:
                rows.append((m.get("key"), o.get("description"), o.get("name"), o.get("point"), o.get("price")))
    return rows[: n * 2]


def call(label, eid, **params):
    before = client.used_total
    try:
        ev, _ = client.get(f"/sports/basketball_nba/events/{eid}/odds", oddsFormat="american", **params)
    except Exception as e:  # noqa: BLE001
        print(f"== {label}: FAILED {e!r}")
        return None
    s = summarize(ev)
    print(f"== {label}: cost {client.used_total - before} credits; books returned: {sorted(s)}")
    print(json.dumps(s, indent=1, default=str)[:6000])
    return ev


if __name__ == "__main__":
    sports, h = client.get("/sports", all="true")
    print("remaining before:", h.get("x-requests-remaining"))
    events, _ = client.get("/sports/basketball_nba/events")
    events = sorted(events, key=lambda e: e["commence_time"])
    print("upcoming NBA events:", len(events), [(e["commence_time"], e["away_team"], "@", e["home_team"]) for e in events[:6]])
    if not events:
        raise SystemExit("no upcoming NBA events")
    e = events[0]
    print("probing:", e["away_team"], "@", e["home_team"], e["commence_time"], e["id"])
    a = call("1. named books (kalshi, draftkings, fanduel), main prop markets", e["id"], bookmakers="kalshi,draftkings,fanduel", markets=",".join(MAIN))
    b = call("2. named books (kalshi, draftkings, fanduel), alternate prop markets", e["id"], bookmakers="kalshi,draftkings,fanduel", markets=",".join(ALT))
    c = call("3. exchange region (us_ex), main and alternate prop markets", e["id"], regions="us_ex", markets=",".join(MAIN + ALT))
    for label, ev in (("main", a), ("alternate", b), ("us_ex", c)):
        if ev:
            rows = sample(ev, "kalshi")
            print(f"-- kalshi sample, {label}: {len(rows)} rows shown")
            for r in rows:
                print("   ", r)
    # the same player and stat at Kalshi and at DraftKings/FanDuel, where both exist (alternate ladders)
    if b:
        by = defaultdict(dict)
        for bk in b.get("bookmakers", []):
            for m in bk.get("markets", []):
                for o in m.get("outcomes", []):
                    if str(o.get("name")).lower() == "over":
                        by[(m["key"], o.get("description"), o.get("point"))][bk["key"]] = o.get("price")
        both = {k: v for k, v in by.items() if "kalshi" in v and len(v) > 1}
        print(f"-- alternate rungs priced at Kalshi and at DraftKings or FanDuel: {len(both)} of {len(by)}")
        for k, v in list(both.items())[:15]:
            print("   ", k, v)
    print("credits used by this probe:", client.used_total)
