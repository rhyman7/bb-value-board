from datetime import datetime, timezone

from oddsapi import circa_log as CL

EV = [{"id": "e1", "commence_time": "2026-12-02T00:10:00Z", "home_team": "Cleveland Cavaliers", "away_team": "Indiana Pacers",
       "bookmakers": [{"key": "circasports", "markets": [
           {"key": "spreads", "outcomes": [{"name": "Cleveland Cavaliers", "price": -110, "point": -6.5},
                                           {"name": "Indiana Pacers", "price": -110, "point": 6.5}]},
           {"key": "totals", "outcomes": [{"name": "Over", "price": -110, "point": 228.5},
                                          {"name": "Under", "price": -110, "point": 228.5}]}]}]}]


def test_flatten_and_store_only_changes(tmp_path):
    rows = CL.flatten(EV, "nba", "2026-12-01 20:00")
    assert {(r["market"], r["side"]) for r in rows} == {("spreads", "home"), ("spreads", "away"), ("totals", "over"), ("totals", "under")}
    assert next(r for r in rows if r["side"] == "home")["line"] == -6.5
    now = datetime(2026, 12, 1, 20, tzinfo=timezone.utc)
    assert CL.store(rows, "nba", tmp_path, now) == 4
    assert CL.store(CL.flatten(EV, "nba", "2026-12-01 20:30"), "nba", tmp_path, now) == 0      # unchanged
    EV[0]["bookmakers"][0]["markets"][0]["outcomes"][0]["point"] = -7.0
    assert CL.store(CL.flatten(EV, "nba", "2026-12-01 21:00"), "nba", tmp_path, now) == 1      # the home spread moved
    assert (tmp_path / "nba_2026-12.csv").read_text().count("\n") == 6
