"""L24: the PDF's good and bad matchups work with the college dashboard's joined forwards-and-centers group."""
from reports.matchup_pdf import player_spots, spot_reason


def _spots(groups):
    rows = lambda i: {p: {"pts": 20.0 + i, "rank": 1} for p in groups}
    teams = {a: {"vsPos": rows(i), "players": [{"id": "7", "pos": "C", "l5pts": 15.0}] if a == "AAA" else []}
             for i, a in enumerate(["AAA", "BBB", "CCC"])}
    plist = {"home": [{"id": 7, "team": "AAA", "opp": "BBB", "minutes": 30, "points": 14.0, "avg": {"points": 12.0}}]}
    return player_spots({}, plist, {"teams": teams}, 20, 8)


def test_a_college_center_reads_the_joined_group():
    (s,) = _spots(["G", "F"])
    assert s["vp"]["rank"] == 2 and "points to forwards and centers (21.0/g)" in spot_reason(s, True)


def test_the_nba_keeps_three_groups():
    (s,) = _spots(["G", "F", "C"])
    assert s["pos"] == "C" and "points to centers (21.0/g)" in spot_reason(s, True)
