"""N4 (Dec 30, 2026): ESPN sometimes swaps the home and away team of a neutral-floor game between reads.
Lines, model numbers and scores from different reads are matched by team, never by game id alone."""
import datetime as dt
import json

import pandas as pd
import pytest

from nbamodel import archive, lines, openers


def _board(home, away, details, ml_h, ml_a):
    return {"events": [{"id": "9", "competitions": [{
        "status": {"type": {"state": "pre"}},
        "competitors": [{"homeAway": "home", "team": {"abbreviation": home}}, {"homeAway": "away", "team": {"abbreviation": away}}],
        "odds": [{"details": details, "overUnder": 138.5, "homeTeamOdds": {"moneyLine": ml_h}, "awayTeamOdds": {"moneyLine": ml_a}}]}]}]}


def test_side():
    assert lines.side("DUKE", "TTU", "DUKE", "TTU") == 1
    assert lines.side("DUKE", "TTU", "TTU", "DUKE") == -1
    assert lines.side("DUKE", None, "TTU", "DUKE") == -1
    assert lines.side("X", "Y", "TTU", "DUKE") == 0 and lines.side(None, None, "TTU", "DUKE") == 0
    assert lines.side(float("nan"), None, "TTU", "DUKE") == 0


def test_swapped_before_the_build(monkeypatch):
    """The scoreboard lists TTU at home, our schedule lists Duke: the line is turned to Duke's."""
    monkeypatch.setattr(lines, "_json", lambda url: _board("TTU", "DUKE", "DUKE -3.5", 140, -170))
    day = [dt.date(2026, 12, 21)]
    assert lines.espn_lines("cbb", day)["9"] == (-3.5, 138.5, 140.0, -170.0)
    assert lines.espn_lines("cbb", day, {"9": ("DUKE", "TTU")})["9"] == (3.5, 138.5, -170.0, 140.0)
    assert lines.espn_lines("cbb", day, {"9": ("TTU", "DUKE")})["9"] == (-3.5, 138.5, 140.0, -170.0)


def _log(tmp_path, monkeypatch, homes, cols=lines.COLUMNS):
    p = tmp_path / "log.csv"
    rows = [("9", f"2026-12-2{i}T00:00:00+00:00", s, 138.5, m, 132.0, h, a, w, t) for i, (s, m, h, a, w, t) in enumerate(homes)]
    pd.DataFrame(rows, columns=lines.COLUMNS)[cols].to_csv(p, index=False)
    monkeypatch.setitem(lines.LOG, "cbb", p)
    monkeypatch.setitem(lines.HOMES, "cbb", tmp_path / "homes.csv")
    return p


SWAPPED = [(3.5, 2.0, -170.0, 140.0, 0.6, "DUKE"), (-4.5, -2.0, 160.0, -190.0, 0.4, "TTU")]


def test_swapped_between_two_log_rows(tmp_path, monkeypatch):
    _log(tmp_path, monkeypatch, SWAPPED)
    d = lines.read("cbb")
    assert list(d.home) == ["TTU", "TTU"] and list(d.close_spread) == [-3.5, -4.5] and list(d.model_margin) == [-2.0, -2.0]
    assert d.home_ml.iloc[0] == 140.0 and d.away_ml.iloc[0] == -170.0 and d.model_win_prob.iloc[0] == pytest.approx(0.4)
    got = lines.with_logged("cbb", {}, {"9": ("DUKE", "TTU")})["9"]
    assert got[0] == 4.5 and lines.with_logged("cbb", {}, {"9": ("TTU", "DUKE")})["9"][0] == -4.5


def test_old_rows_take_their_team_from_the_file(tmp_path, monkeypatch):
    p = _log(tmp_path, monkeypatch, SWAPPED, lines.COLUMNS[:-1])
    assert lines.read("cbb").home.isna().all() and list(lines.read("cbb").close_spread) == [3.5, -4.5]
    pd.DataFrame([("9", "2026-12-20T00:00:00+00:00", "DUKE"), ("9", "2026-12-21T00:00:00+00:00", "TTU")],
                 columns=["game_id", "fetched_at", "home"]).to_csv(tmp_path / "homes.csv", index=False)
    assert list(lines.read("cbb").close_spread) == [-3.5, -4.5]
    # the next build adds the column and keeps every old value
    old = pd.read_csv(p, dtype=str)
    lines.log("cbb", [{"id": "8", "mkt_spread": 1.0, "home": "A", "margin": 2.0}])
    new = pd.read_csv(p, dtype=str)
    assert list(new.columns) == lines.COLUMNS and len(new) == 3 and new.home.iloc[2] == "A"
    assert new[old.columns].iloc[:2].astype(float, errors="ignore").equals(old.astype(float, errors="ignore"))


@pytest.mark.parametrize("home,away,pts", [("TTU", "DUKE", (48, 68)), ("DUKE", "TTU", (68, 48))])
def test_swapped_after_the_final(tmp_path, monkeypatch, home, away, pts):
    """Frozen as TTU at DUKE. Whichever way the final lists it, Duke gets the 68."""
    monkeypatch.setattr(archive, "ROOT", tmp_path)
    g = {"id": "9", "date": "2026-12-21", "home": "DUKE", "away": "TTU", "margin": 2.0, "mkt_spread": 3.5, "total": 132.0, "mkt_total": 138.5}
    (tmp_path / "cbb").mkdir()
    (tmp_path / "cbb" / "2026-12-21.json").write_text(json.dumps({"date": "2026-12-21", "games": {"9": g}}))
    archive.grade("cbb", pd.DataFrame([{"game_id": "9", "home": home, "away": away, "pts_h": pts[0], "pts_a": pts[1]}]), "2026-10-01")
    out = json.loads((tmp_path / "cbb" / "2026-12-21.json").read_text())["games"]["9"]
    assert out["final"] == {"home": 68, "away": 48} and out["su"] == "W" and out["ats"] == "L" and out["err"] == {"model": 18.0, "line": 16.5}


def test_openers_match_the_final_by_team(tmp_path, monkeypatch):
    _log(tmp_path, monkeypatch, SWAPPED[:1])
    seen = []
    for home, away, m in (("DUKE", "TTU", 20), ("TTU", "DUKE", -20)):
        monkeypatch.setattr(openers, "_results", lambda lg, s: pd.DataFrame([{"game_id": "9", "margin": m, "total": 116, "home": home, "away": away}]))
        seen.append(openers.grade("cbb", 2027))
    assert seen[0] == seen[1] and seen[0]["side"]["mae"]["close"] == 16.5


def test_neutral_games_are_graded_on_the_books_line(tmp_path, monkeypatch):
    """N4 part 2: the books' line replaces ESPN's, on the listed home team; a game with none has no line."""
    from cbbmodel import backtest
    f = tmp_path / "n.csv"
    pd.DataFrame([("1", 2023, "DUKE", 3.5, "pinnacle"), ("2", 2023, "DUKE", 3.5, "pinnacle")],
                 columns=["game_id", "season", "home", "spread", "book"]).to_csv(f, index=False)
    monkeypatch.setattr(backtest, "NEUTRAL_LINES", f)
    x = pd.DataFrame({"game_id": ["1", "2", "3"], "home": ["DUKE", "TTU", "A"], "away": ["TTU", "DUKE", "B"], "close_spread": [-3.5, 9.0, 1.0]})
    got = backtest.with_book_line(x).close_spread
    assert list(got[:2]) == [3.5, -3.5] and pd.isna(got.iloc[2])


def test_neutral_line_file():
    d = pd.read_csv(lines.ROOT / "data" / "cbb_neutral_lines.csv.gz", dtype={"game_id": str})
    assert d.game_id.is_unique and d.spread.notna().all() and d.spread.abs().max() < 60
    assert set(d.book) == {"pinnacle", "us_median"} and set(d.season) == set(range(2021, 2027))


def test_a_zero_projection_picks_nobody_and_a_moved_game_is_graded_once(tmp_path, monkeypatch):
    """L29 (Jan 2, 2027): a margin of 0.0 or -0.0 has no straight-up grade; a game on two nights counts on the last."""
    import json
    for zero in (0.0, -0.0):
        g = archive.grade_game({"margin": zero, "mkt_spread": 1.5}, 74, 70)
        assert g["su"] is None and g["ats"] == "L"
    monkeypatch.setattr(archive, "ROOT", tmp_path)
    (tmp_path / "cbb").mkdir()
    game = {"id": "9", "home": "A", "away": "B", "margin": 3.0, "mkt_spread": 1.0}
    for night in ("2026-12-01", "2026-12-05"):
        (tmp_path / "cbb" / f"{night}.json").write_text(json.dumps({"date": night, "games": {"9": dict(game, date=night)}}))
    idx = archive.grade("cbb", pd.DataFrame([{"game_id": "9", "home": "A", "away": "B", "pts_h": 80, "pts_a": 70}]), "2026-10-01")
    assert idx["season"]["graded"] == 1 and idx["season"]["su"]["w"] == 1
    assert [n["date"] for n in idx["nights"] if n["graded"]] == ["2026-12-05"]
