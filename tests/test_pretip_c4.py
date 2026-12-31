"""Fix C4 (Dec 4, 2026): the pre-tip loop freezes Past nights and reads props the build missed."""
import json
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pandas as pd

from nbamodel import archive, pretip, pretip_props

ET = ZoneInfo("America/New_York")
NOW = datetime(2026, 12, 4, 18, 40, tzinfo=ET)


def _game(gid="1", tip_h=19, **k):
    g = {"id": gid, "date": "2026-12-04", "tip": datetime(2026, 12, 4, tip_h, 0, tzinfo=ET).isoformat(),
         "away": "A", "home": "H", "margin": 3.0, "total": 230.0, "projection": -2.5, "win_prob": 0.41,
         "model_win_prob": 0.6, "win_prob_from": "market", "mkt_spread": -2.5, "mkt_total": 228.5,
         "mkt_ml_home": 120.0, "mkt_ml_away": -140.0}
    g.update(k)
    return g


def test_freeze_keeps_the_newer_snapshot_and_never_writes_after_tip(tmp_path, monkeypatch):
    monkeypatch.setattr(archive, "ROOT", tmp_path)
    assert archive.freeze("nba", [_game(margin=1.0)], NOW, by="pretip", built_at="b1") == 1
    # an older build commit arriving later does not replace it
    assert archive.freeze("nba", [_game(margin=9.0)], NOW - timedelta(minutes=20)) == 0
    night = json.loads((tmp_path / "nba" / "2026-12-04.json").read_text())
    g = night["games"]["1"]
    assert g["margin"] == 1.0 and g["frozenBy"] == "pretip" and g["builtAt"] == "b1"
    # a newer run replaces it; after tip nothing does
    assert archive.freeze("nba", [_game(margin=2.0)], NOW + timedelta(minutes=10)) == 1
    assert archive.freeze("nba", [_game(margin=5.0)], NOW + timedelta(minutes=30)) == 0
    g = json.loads((tmp_path / "nba" / "2026-12-04.json").read_text())["games"]["1"]
    assert g["margin"] == 2.0 and g["frozenBy"] == "build"


def test_merge_nights_keeps_the_newer_snapshot_per_game_and_any_grade():
    a = {"date": "d", "games": {"1": {"margin": 1, "frozenAt": "2026-12-04T18:00-05:00"},
                                "2": {"margin": 1, "frozenAt": "2026-12-04T18:30-05:00", "final": {"home": 1, "away": 0},
                                      "su": "W", "ats": "L", "ou": None, "err": {}}}}
    b = {"date": "d", "games": {"1": {"margin": 2, "frozenAt": "2026-12-04T18:35-05:00"},
                                "2": {"margin": 2, "frozenAt": "2026-12-04T18:40-05:00"},
                                "3": {"margin": 3, "frozenAt": "2026-12-04T18:40-05:00"}}}
    m = archive.merge_nights(a, b)["games"]
    assert m["1"]["margin"] == 2 and m["3"]["margin"] == 3
    assert m["2"]["margin"] == 2 and m["2"]["final"] == {"home": 1, "away": 0} and m["2"]["su"] == "W"


def test_snapshot_takes_espn_line_now_and_redoes_projection_and_win_chance():
    g = _game()
    s = pretip.snapshot(g, (-4.0, 227.0, None, None), margin=5.04, weight=0.0)
    assert s["mkt_spread"] == -4.0 and s["mkt_total"] == 227.0
    assert s["mkt_ml_home"] == 120.0                       # ESPN had none: the feed's is kept
    assert s["margin"] == 5.0 and s["projection"] == -4.0   # weight 0: the projection is the line
    assert s["win_prob_from"] == "market" and s["win_prob"] < 0.5 < s["model_win_prob"]
    assert s["total"] == 230.0                             # the build's total is kept
    s2 = pretip.snapshot(g, None)                          # no ESPN line, no new margin: the feed's numbers
    assert s2["mkt_spread"] == -2.5 and s2["margin"] == 3.0


def test_college_freeze_uses_espn_line_now_and_the_builds_numbers(tmp_path, monkeypatch):
    feed = tmp_path / "cbb.json"
    feed.write_text(json.dumps({"generatedAt": "2026-12-04T16:20:00+00:00",
                                "games": [_game("7", tip_h=20), _game("8", tip_h=23)]}))
    monkeypatch.setattr(pretip, "CBB_FEED", feed)
    monkeypatch.setattr(archive, "ROOT", tmp_path)
    monkeypatch.setattr(pretip.line_log, "espn_lines", lambda lg, days, teams=None: {"7": (-6.0, 140.5, None, None)})
    assert pretip.freeze_cbb(NOW) == 1                     # 8 tips outside the window
    g = json.loads((tmp_path / "cbb" / "2026-12-04.json").read_text())["games"]["7"]
    assert g["mkt_spread"] == -6.0 and g["margin"] == 3.0 and g["frozenBy"] == "pretip"


def test_props_read_only_games_without_lines_and_at_most_once_an_hour(tmp_path):
    log = tmp_path / "log.csv"
    pd.DataFrame({"date": ["2026-12-04"] * 2, "game_id": ["1", "2"], "line_points": [20.5, None],
                  "line_rebounds": [None, None], "line_assists": [None, None], "line_threes": [None, None]}).to_csv(log, index=False)
    logged = pretip_props.logged_games(log, "2026-12-04")
    assert logged == {"1"}
    reads = tmp_path / "reads.csv"
    pd.DataFrame([{"fetched_at": "2026-12-04T23:20:00+00:00", "date": "2026-12-04", "game_id": "3", "minutes_to_tip": 90,
                   "players_with_lines": 0, "picks": 0, "held": ""},
                  {"fetched_at": "2026-12-04T21:00:00+00:00", "date": "2026-12-04", "game_id": "4", "minutes_to_tip": 200,
                   "players_with_lines": 0, "picks": 0, "held": ""}]).to_csv(reads, index=False)
    recent = pretip_props.recent_reads(NOW, reads)          # NOW is 23:40 UTC
    assert recent == {"3"}
    assert pretip_props.to_read(["1", "2", "3", "4"], logged, recent) == ["2", "4"]


def test_picks_held_when_a_teams_injury_list_changed_since_the_build():
    last_team = {"10": 1, "11": 2, "12": 3}
    assert pretip_props.news_since_build(["10"], ["10"], last_team, (1, 2)) is None
    assert pretip_props.news_since_build(["10"], ["10", "12"], last_team, (1, 2)) is None     # another team's news
    assert "changed" in pretip_props.news_since_build(["10"], ["10", "11"], last_team, (1, 2))
    assert "changed" in pretip_props.news_since_build(["10"], [], last_team, (1, 2))          # back from injury
    assert pretip_props.news_since_build(["10"], None, last_team, (1, 2)) == "injury report not read"
    assert pretip_props.news_since_build(None, ["10"], last_team, (1, 2)) == "build's injury list not in the feed"


def test_pretip_props_run_logs_lines_and_holds_picks_on_news(tmp_path, monkeypatch):
    from nbamodel import players, proppicks, soft
    from oddsapi import props as oprops
    monkeypatch.setenv("ODDS_API_KEY", "x")
    monkeypatch.setattr(pretip_props, "READS", tmp_path / "reads.csv")
    monkeypatch.setattr(players.NBA, "docs", tmp_path / "nba")
    monkeypatch.setattr(proppicks, "LOG", tmp_path / "picks.csv")
    monkeypatch.setattr(soft, "LOG", tmp_path / "soft.csv")
    row = {"id": 10, "name": "Pat Doe", "team": "H", "opp": "A", "minutes": 30, "points": 20, "rebounds": 5,
           "assists": 4, "threes": 2, "avg": {"minutes": 30, "points": 20, "rebounds": 5, "assists": 4, "threes": 2}}
    feed = tmp_path / "nba.json"
    games = [{**_game("1"), "players": {"out": {"home": [], "away": []}, "home": [dict(row)], "away": []}},
             {**_game("2"), "players": {"out": {"home": [], "away": []}, "home": [dict(row, id=11, name="Lee Roe")], "away": []}}]
    feed.write_text(json.dumps({"generatedAt": "g", "outIds": ["99"], "games": games}))
    soon = pd.DataFrame({"game_id": ["1", "2"], "home_id": [1, 3], "away_id": [2, 4], "home_abbreviation": ["H", "H2"],
                         "away_abbreviation": ["A", "A2"], "home_display_name": ["Home", "Home2"],
                         "away_display_name": ["Away", "Away2"], "et": [pd.Timestamp(NOW + timedelta(minutes=50))] * 2})
    line = {"line": 19.5, "over": -110, "under": -110, "books": 5}
    monkeypatch.setattr(oprops, "today_props", lambda teams, day: {"1": {"patdoe": {"points": line}}, "2": {"leeroe": {"points": line}}})
    monkeypatch.setattr(pretip_props, "_last_team", lambda season: {"99": 1, "98": 3})
    made = []
    monkeypatch.setattr(proppicks, "picks", lambda day, todays: made.append(set(todays)) or [])
    monkeypatch.setattr(proppicks, "grade", lambda *a, **k: None)
    # now: player 98 (game 2's home team) is newly out; game 1 unchanged
    assert pretip_props.run(NOW, soon, feed, {"99": "out", "98": "out"}, 2027) == 2
    assert made == [{"1"}]                                   # picks only for the game with no news
    r = pd.read_csv(tmp_path / "reads.csv", dtype={"game_id": str}).fillna("")
    assert list(r.players_with_lines) == [1, 1] and r.held[0] == "" and "changed" in r.held[1]
    out = json.loads(feed.read_text())
    assert out["games"][0]["players"]["home"][0]["props"]["points"]["line"] == 19.5
    lg = pd.read_csv(players.NBA.log_file)
    assert sorted(lg.line_points) == [19.5, 19.5]
    # read inside the hour: not read again
    assert pretip_props.run(NOW + timedelta(minutes=30), soon, feed, {}, 2027) == 0
