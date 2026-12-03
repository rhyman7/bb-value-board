"""Probe: does NBA.com answer from GitHub Actions? (Ryan, Dec 1, 2026)

Step 3 of the NBA matchup page (`claude/plan-nba-matchup-grades-2026-11-30.md`: play types, shot types
and defenders from NBA.com) needs data that only NBA.com publishes. stats.nba.com is known to refuse or
hang on requests from cloud servers, so before planning anything, check what answers from a GitHub runner.

    python experiments/nbacom_probe.py

For each endpoint: HTTP status, seconds taken, bytes, and the first part of the answer (headers and the
first rows), tried twice (plain, then with the browser headers NBA.com expects). Endpoints:
- stats.nba.com: synergy play types (offence and defence), player tracking defence, season matchups
  (who guarded whom), shot locations, and a plain league-leaders call as a control.
- cdn.nba.com: today's scoreboard and one game's play-by-play and box score (the static live-data feed).

Writes experiments/out/nbacom_probe/summary.json. Research only: no Odds API credits, nothing on the
board changes.
"""
from __future__ import annotations

import datetime as dt
import json
import time
import urllib.error
import urllib.request
from pathlib import Path

OUT = Path(__file__).resolve().parent / "out" / "nbacom_probe"
SEASON = "2025-26"
S = "https://stats.nba.com/stats/"
STATS = {
    "control_league_leaders": S + f"leagueleaders?LeagueID=00&PerMode=PerGame&Scope=S&Season={SEASON}&SeasonType=Regular%20Season&StatCategory=PTS",
    "playtypes_offense_isolation": S + f"synergyplaytypes?LeagueID=00&PerMode=PerGame&PlayType=Isolation&PlayerOrTeam=P&SeasonType=Regular%20Season&SeasonYear={SEASON}&TypeGrouping=offensive",
    "playtypes_defense_team_pnr": S + f"synergyplaytypes?LeagueID=00&PerMode=PerGame&PlayType=PRBallHandler&PlayerOrTeam=T&SeasonType=Regular%20Season&SeasonYear={SEASON}&TypeGrouping=defensive",
    "tracking_defense": S + f"leaguedashptdefend?DefenseCategory=Overall&LeagueID=00&PerMode=PerGame&Season={SEASON}&SeasonType=Regular%20Season",
    "season_matchups": S + f"leagueseasonmatchups?LeagueID=00&PerMode=Totals&Season={SEASON}&SeasonType=Regular%20Season&OffPlayerID=1628983",
    "shot_locations": S + f"leaguedashplayershotlocations?DistanceRange=By%20Zone&LeagueID=00&MeasureType=Base&PerMode=PerGame&Season={SEASON}&SeasonType=Regular%20Season",
}
CDN = {
    "cdn_scoreboard_today": "https://cdn.nba.com/static/json/liveData/scoreboard/todaysScoreboard_00.json",
}
BROWSER = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://www.nba.com/",
    "Origin": "https://www.nba.com",
    "x-nba-stats-origin": "stats",
    "x-nba-stats-token": "true",
    "Connection": "keep-alive",
}


def fetch(url: str, headers: dict, timeout: int = 25) -> dict:
    t0 = time.time()
    req = urllib.request.Request(url, headers=headers or {"User-Agent": "bb-value-board"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read()
            status = r.status
    except urllib.error.HTTPError as e:
        return {"status": e.code, "secs": round(time.time() - t0, 1), "start": e.read()[:300].decode("utf-8", "replace")}
    except Exception as e:                                # timeout, reset: the usual cloud block
        return {"status": -1, "secs": round(time.time() - t0, 1), "error": repr(e)[:300]}
    out = {"status": status, "secs": round(time.time() - t0, 1), "bytes": len(body)}
    try:
        j = json.loads(body)
        rs = j.get("resultSets") or ([j["resultSet"]] if isinstance(j.get("resultSet"), dict) else None)
        if rs:
            out["sets"] = [{"name": s.get("name"), "headers": s.get("headers"), "rows": len(s.get("rowSet") or []),
                            "first": (s.get("rowSet") or [None])[0]} for s in rs][:4]
        else:
            out["keys"] = list(j)[:20]
            out["start"] = json.dumps(j)[:600]
    except ValueError:
        out["start"] = body[:300].decode("utf-8", "replace")
    return out


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    res = {"run_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "season": SEASON}
    for name, url in STATS.items():
        res[name] = {"plain": fetch(url, {}), "browser": fetch(url, BROWSER)}
        time.sleep(1.5)
    for name, url in CDN.items():
        res[name] = {"plain": fetch(url, {}), "browser": fetch(url, BROWSER)}
    # one finished game's play-by-play and box score from the static feed (does it say who was guarding?)
    try:
        games = json.loads(urllib.request.urlopen(urllib.request.Request(CDN["cdn_scoreboard_today"], headers=BROWSER), timeout=25).read())["scoreboard"]["games"]
        done = [g for g in games if g.get("gameStatus") == 3] or games
        if done:
            gid = done[0]["gameId"]
            for kind in ("playbyplay", "boxscore"):
                r = fetch(f"https://cdn.nba.com/static/json/liveData/{kind}/{kind}_{gid}.json", BROWSER)
                res[f"cdn_{kind}"] = r
                if r.get("status") == 200 and kind == "playbyplay":
                    j = json.loads(urllib.request.urlopen(urllib.request.Request(
                        f"https://cdn.nba.com/static/json/liveData/playbyplay/playbyplay_{gid}.json", headers=BROWSER), timeout=25).read())
                    acts = j["game"]["actions"]
                    res["cdn_playbyplay"]["action_keys"] = sorted({k for a in acts[:200] for k in a})
                    res["cdn_playbyplay"]["sample_shot"] = next((a for a in acts if a.get("isFieldGoal") == 1), None)
    except Exception as e:
        res["cdn_game_error"] = repr(e)[:300]
    (OUT / "summary.json").write_text(json.dumps(res, indent=1, default=str))
    print(json.dumps({k: {kk: (vv.get("status"), vv.get("secs")) for kk, vv in v.items()} if isinstance(v, dict) and "plain" in v
                      else (v.get("status") if isinstance(v, dict) else v) for k, v in res.items()}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
