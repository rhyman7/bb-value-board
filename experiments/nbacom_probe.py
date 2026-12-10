"""Probe (Ryan, Dec 10, 2026; step 3 of the NBA matchup page): does NBA.com's stats site answer from a
GitHub runner for play types, shot types and defender matchups? Prints status, size and a sample of each
answer. No Odds API credits. Nothing here feeds the board."""
import json, time, urllib.request, urllib.parse

H = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
     "Referer": "https://www.nba.com/", "Origin": "https://www.nba.com", "Accept": "application/json, text/plain, */*",
     "Accept-Language": "en-US,en;q=0.9", "x-nba-stats-origin": "stats", "x-nba-stats-token": "true", "Connection": "keep-alive"}
S = "2026-27"
Q = {
 "play types (spot up, players, offence)": ("synergyplaytypes", dict(LeagueID="00", PerMode="Totals", PlayType="Spotup", PlayerOrTeam="P", SeasonType="Regular Season", SeasonYear=S, TypeGrouping="offensive")),
 "play types (transition, teams, defence)": ("synergyplaytypes", dict(LeagueID="00", PerMode="Totals", PlayType="Transition", PlayerOrTeam="T", SeasonType="Regular Season", SeasonYear=S, TypeGrouping="defensive")),
 "shot types (catch and shoot, players)": ("leaguedashplayerptshot", dict(LeagueID="00", PerMode="Totals", Season=S, SeasonType="Regular Season", GeneralRange="Catch and Shoot", CloseDefDistRange="", DribbleRange="", ShotClockRange="", ShotDistRange="", TouchTimeRange="", DateFrom="", DateTo="", GameSegment="", LastNGames="0", Location="", Month="0", OpponentTeamID="0", Outcome="", PORound="0", Period="0", SeasonSegment="", TeamID="0", VsConference="", VsDivision="")),
 "shot types allowed (pull ups, teams)": ("leaguedashoppptshot", dict(LeagueID="00", PerMode="Totals", Season=S, SeasonType="Regular Season", GeneralRange="Pull Ups", CloseDefDistRange="", DribbleRange="", ShotClockRange="", ShotDistRange="", TouchTimeRange="", DateFrom="", DateTo="", GameSegment="", LastNGames="0", Location="", Month="0", OpponentTeamID="0", Outcome="", PORound="0", Period="0", SeasonSegment="", TeamID="0", VsConference="", VsDivision="")),
 "defender matchups (season, all)": ("leagueseasonmatchups", dict(LeagueID="00", PerMode="Totals", Season=S, SeasonType="Regular Season")),
}

def get(url):
    t = time.time()
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=H), timeout=40) as r:
            b = r.read(); return r.status, len(b), round(time.time() - t, 1), b
    except Exception as e:
        return getattr(e, "code", repr(e)[:80]), 0, round(time.time() - t, 1), b""

out = {}
for name, (ep, p) in Q.items():
    st, n, sec, b = get(f"https://stats.nba.com/stats/{ep}?" + urllib.parse.urlencode(p))
    rows, head = None, None
    try:
        j = json.loads(b); rs = j["resultSets"][0] if isinstance(j["resultSets"], list) else j["resultSets"]
        rows, head = len(rs["rowSet"]), rs["headers"][:14]
    except Exception:
        pass
    out[name] = {"status": st, "bytes": n, "seconds": sec, "rows": rows, "headers": head}
    print(f"{name}: status {st}, {n} bytes, {sec}s, rows {rows}\n  headers {head}", flush=True)
    time.sleep(2)
# the box-score matchup endpoint for one game, via the CDN schedule
st, n, sec, b = get("https://cdn.nba.com/static/json/staticData/scheduleLeagueV2.json")
gid = None
try:
    g = [x for d in json.loads(b)["leagueSchedule"]["gameDates"] for x in d["games"] if x.get("gameStatus") == 3]
    gid = g[-1]["gameId"]
except Exception:
    pass
print("CDN schedule:", st, n, "last final game", gid, flush=True)
if gid:
    st, n, sec, b = get(f"https://stats.nba.com/stats/boxscorematchupsv3?GameID={gid}&LeagueID=00")
    print(f"box-score matchups {gid}: status {st}, {n} bytes, {sec}s", flush=True)
    print(b[:400].decode("utf-8", "ignore"))
