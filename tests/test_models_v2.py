import numpy as np
import pandas as pd

from cbbmodel import ratings as cbb_ratings
from nbamodel import market


def _games(season=2027, n_rounds=6):
    rows = []
    day = pd.Timestamp("2026-11-01")
    pairs = [("A", "B", 80, 65), ("B", "C", 75, 70), ("C", "A", 60, 82)] * n_rounds
    for i, (h, a, ph, pa) in enumerate(pairs):
        rows.append({"game_id": f"{season}-{i}", "season": season, "date": day + pd.Timedelta(days=i), "home_id": h, "away_id": a,
                     "pts_h": ph, "pts_a": pa, "poss": 68.0, "neutral": False})
    g = pd.DataFrame(rows)
    g["margin"] = g.pts_h - g.pts_a
    return g


def test_college_ratings_order_teams_and_carry_prior():
    g = pd.concat([_games(2026, 15), _games(2027, 12)], ignore_index=True)
    r, final = cbb_ratings.walk_forward(g, cbb_ratings.Settings(), seasons=[2027], return_final=True)
    net = {t: final[t][0] + final[t][1] for t in "ABC"}
    assert net["A"] > net["B"] > net["C"]
    # the first game of 2027 already knows A is good, from last season
    first = r.sort_values("date").iloc[0]
    assert (first.off_h + first.def_h) > (first.off_a + first.def_a)


def test_market_ratings_recover_spreads():
    g = _games(2027, 80)
    g["close_spread"] = np.where(g.home_id == "A", 12.0, np.where(g.home_id == "B", 4.0, -10.0))
    g["close_total"] = 140.0
    g["miss_h"] = g["miss_a"] = 0.0
    R, hca, mu, T = market.solve(g, g.date.max() + pd.Timedelta(days=1), 2027)
    assert R["A"] > R["B"] > R["C"]
    assert abs(mu - 140.0) < 1e-6


def test_openers_grades_line_movement(tmp_path, monkeypatch):
    from nbamodel import lines, openers
    log = tmp_path / "nba_lines.csv"
    rows = []
    for i in range(10):
        # model says home by 6, opener home by 2, close moves to home by 4; home wins by 8
        rows.append({"game_id": str(i), "fetched_at": "2026-11-17T10:00:00+00:00", "close_spread": 2.0, "close_total": 220.0, "model_margin": 6.0, "model_total": 225.0})
        rows.append({"game_id": str(i), "fetched_at": "2026-11-17T22:00:00+00:00", "close_spread": 4.0, "close_total": 222.0, "model_margin": 6.0, "model_total": 225.0})
    pd.DataFrame(rows).to_csv(log, index=False)
    monkeypatch.setitem(lines.LOG, "nba", log)
    monkeypatch.setattr(openers, "_results", lambda league, season: pd.DataFrame({"game_id": [str(i) for i in range(10)], "margin": 8.0, "total": 230.0}))
    out = openers.grade("nba", 2027)
    g = out["side"]["by_gap"]["3+"]
    assert g["record_at_open"]["w"] == 10 and g["line_moved_toward_model_pct"] == 100.0
    assert out["total"]["by_gap"]["5+"]["record_at_open"]["w"] == 10


def test_moneyline_parse_and_grade(tmp_path, monkeypatch):
    from nbamodel import lines, openers
    assert lines._ml({"moneyLine": -150}, {}, "home") == -150
    assert lines._ml(None, {"moneyline": {"away": {"close": {"odds": "+130"}}}}, "away") == 130
    assert lines._ml(None, {}, "home") is None
    log = tmp_path / "nba_lines.csv"
    # an old log without moneyline columns gets them added on the next write
    pd.DataFrame([{"game_id": "x", "fetched_at": "2026-11-16T10:00:00+00:00", "close_spread": 1.0, "close_total": 220.0,
                   "model_margin": 2.0, "model_total": 221.0}]).to_csv(log, index=False)
    monkeypatch.setitem(lines.LOG, "nba", log)
    games = [{"id": str(i), "mkt_spread": -3.0, "mkt_total": 220.0, "margin": 1.0, "total": 221.0,
              "mkt_ml_home": 140, "mkt_ml_away": -160, "win_prob": 0.55} for i in range(10)]
    assert lines.log("nba", games) == 10
    assert list(pd.read_csv(log).columns) == lines.COLUMNS
    # home dog at +140 (no-vig ~40%), model says 55%: bet home every game; home wins 6 of 10
    monkeypatch.setattr(openers, "_results", lambda league, season: pd.DataFrame(
        {"game_id": [str(i) for i in range(10)], "margin": [5.0] * 6 + [-5.0] * 4, "total": 220.0}))
    ml = openers.grade("nba", 2027)["moneyline"]
    e = ml["by_edge"]["4%+"]
    assert ml["games"] == 10 and e["bets"] == 10 and e["won"] == 6
    assert abs(e["roi_pct"] - 100 * (6 * 1.4 - 4) / 10) < 0.1


def test_player_projection_shape():
    """team_rows/project on a tiny made-up season: projections exist, are non-negative, minutes
    capped, and a missing regular shows up in the out list."""
    import pandas as pd
    from nbamodel import players as P
    st = P.State()
    rows = []
    for g in range(6):
        for tid, opp in ((1, 2), (2, 1)):
            for a in range(8):
                aid = tid * 100 + a
                rows.append({"game_id": f"g{g}", "team_id": tid, "opponent_team_id": opp, "athlete_id": aid,
                             "athlete_display_name": f"P{aid}", "minutes": 36 - 3 * a, "points": 20 - 2 * a,
                             "rebounds": 5, "assists": 3, "threes": 1})
    df = pd.DataFrame(rows)
    for _, gp in df.groupby("game_id"):
        st.add_game(gp)
    r = P.team_rows(st, 1, 2, {100})
    assert r and all(x["athlete_id"] != 100 for x in r)
    assert r[0]["out"] == ["P100"]
    params = {"minutes": {"const": 0.0, "ewm15": 0.0, "ewm30": 1.0, "role": 0.0, "season_avg": 0.0, "last_game": 0.0, "teammates_out": 1.0},
              "beta": {s: 1.0 for s in P.STATS}, "u": {s: 0.5 for s in P.STATS}}
    p = P.project(pd.DataFrame(r), params)
    assert (p.p_minutes <= P.NBA.max_min).all() and (p[[f"p_{s}" for s in P.STATS]] >= 0).all().all()
    assert p.p_minutes.iloc[0] > 33   # picks up some of the missing starter's minutes


def test_archive_freeze_and_grade(tmp_path):
    """Frozen before tip, not overwritten after, and graded from the model's side of the line."""
    from datetime import datetime, timezone
    import pandas as pd
    from nbamodel import archive
    archive.ROOT = tmp_path
    g = {"id": "1", "date": "2026-11-16", "tip": "2026-11-16T19:00:00-05:00", "away": "A", "home": "H", "neutral": False,
         "margin": 6.0, "total": 220.0, "win_prob": 0.7, "projection": 6.0, "mkt_spread": 3.0, "mkt_total": 225.0,
         "mkt_ml_home": None, "mkt_ml_away": None}
    before = datetime(2026, 11, 16, 15, 0, tzinfo=timezone.utc)
    from zoneinfo import ZoneInfo
    after = datetime(2026, 11, 16, 20, 0, tzinfo=ZoneInfo("America/New_York"))   # after the 7 PM tip
    assert archive.freeze("nba", [g], before) == 1
    assert archive.freeze("nba", [{**g, "margin": -9.0}], after) == 0
    idx = archive.grade("nba", pd.DataFrame([{"game_id": "1", "pts_h": 110, "pts_a": 100}]), "2026-10-01")
    s = idx["season"]
    assert s["ats"]["w"] == 1 and s["ou"]["w"] == 1 and s["su"]["w"] == 1   # won by 10: covered 3, under 225


def test_archive_nba_ou_stops_after_cutoff():
    """Decision 0.4: NBA games dated after OU_GRADED_THROUGH get no O/U grade; earlier ones keep it;
    college is not cut off; ATS still grades."""
    from nbamodel import archive
    base = {"margin": 6.0, "total": 220.0, "mkt_spread": 3.0, "mkt_total": 225.0}
    early = archive.grade_game({**base, "date": "2026-12-03"}, 110, 100, league="nba")
    late = archive.grade_game({**base, "date": "2026-12-04"}, 110, 100, league="nba")
    cbb = archive.grade_game({**base, "date": "2026-12-04"}, 110, 100, league="cbb")
    assert early["ou"] == "W" and late["ou"] is None and cbb["ou"] == "W"
    assert late["ats"] == "W"


def test_inferred_out_streak():
    """A regular who sat the team's last 2 games is flagged; one who sat only the last game is not."""
    import pandas as pd
    from nbamodel import players as P
    st = P.State(None, 200.0)
    for g in range(8):
        rows = []
        for tid, opp in ((1, 2), (2, 1)):
            for a in range(7):
                aid = tid * 100 + a
                if tid == 1 and ((a == 0 and g >= 6) or (a == 1 and g == 7)):
                    continue          # 100 sits games 7-8, 101 sits game 8
                rows.append({"game_id": f"g{g}", "team_id": tid, "opponent_team_id": opp, "athlete_id": aid,
                             "athlete_display_name": f"P{aid}", "minutes": 30 - 2 * a, "points": 10, "rebounds": 4,
                             "assists": 2, "threes": 1})
        st.add_game(pd.DataFrame(rows))
    assert st.streak(1)[100] == 2 and st.streak(1)[101] == 1
    assert P.inferred_out(st, 1, 2) == {100}


def test_win_chance_follows_the_cards_projection():
    """Dec 3, 2026: with a line and no model weight the card's win chance is the spread's, the raw
    model's is kept beside it, and the source is named; with no line it is the model's."""
    from nbamodel import pipeline as P
    proj = P.projection(4.1, -2.5, 0.0)                       # the PHI at ATL card that prompted this
    f = P.win_fields(4.1, proj, -2.5, 0.0)
    assert f["win_prob_from"] == "market" and f["win_prob"] < 0.5 < f["model_win_prob"]
    assert f["win_prob"] == round(P.win_chance(-2.5), 3) and f["model_win_prob"] == round(P.win_chance(4.1), 3)
    assert P.win_fields(4.1, P.projection(4.1, -2.5, 0.25), -2.5, 0.25)["win_prob_from"] == "blend"
    none = P.win_fields(4.1, P.projection(4.1, None, 0.0), None, 0.0)
    assert none["win_prob_from"] == "model" and none["win_prob"] == none["model_win_prob"]
    old = P.WIN_FROM_PROJECTION
    try:
        P.WIN_FROM_PROJECTION = False
        off = P.win_fields(4.1, proj, -2.5, 0.0)
        assert off["win_prob"] == off["model_win_prob"] and off["win_prob_from"] == "model"
    finally:
        P.WIN_FROM_PROJECTION = old


def test_line_log_keeps_the_raw_models_chance():
    from nbamodel import lines
    import inspect
    assert 'x.get("model_win_prob", x.get("win_prob"))' in inspect.getsource(lines.log)
