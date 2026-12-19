"""Decision I13 (Dec 19, 2026; fix I13a): the NBA tracked props' stop rule, the first-seen time on each
pick, and the one-time relabel of Circa's feed key."""
from datetime import date, datetime, timezone

import numpy as np
import pandas as pd

from nbamodel import proppicks


def _joined(vals, games, dates):
    return pd.DataFrame({"game_id": [str(g) for g in games], "clv_pin_my": vals, "date": dates})


def _losing(n=240, start="2026-12-05"):
    """n picks, 4 a game, clearly below Pinnacle's close (as the real ones are)."""
    rng = np.random.default_rng(7)
    g = [i // 4 for i in range(n)]
    v = list(rng.normal(-0.018, 0.03, n))
    d = [str(pd.Timestamp(start) + pd.Timedelta(days=i // 20))[:10] for i in range(n)]
    return _joined(v, g, d)


def test_stop_fires_below_zero_by_two_se_on_200_plus():
    s = proppicks.prop_status(_losing(), "2026-12-19", None)
    assert s["stop"]["hit"] and s["status"] == "stopped" and s["stopped_since"] == "2026-12-19"
    assert s["stop"]["mean_pts"] + 2 * s["stop"]["se_pts"] < 0


def test_stop_needs_200_picks():
    s = proppicks.prop_status(_losing(160), "2026-12-19", None)
    assert not s["stop"]["hit"] and s["status"] == "tracked" and s["stopped_since"] is None


def test_no_stop_when_within_two_se_of_zero():
    j = _losing()
    j["clv_pin_my"] = j["clv_pin_my"] - j["clv_pin_my"].mean()     # centred exactly on 0: within 2 SE
    s = proppicks.prop_status(j, "2026-12-19", None)
    assert not s["stop"]["hit"] and s["status"] == "tracked"


def test_once_stopped_only_picks_after_the_stop_count():
    j = _losing()                                       # all dated before Dec 19
    s = proppicks.prop_status(j, "2026-12-20", {"stopped_since": "2026-12-19"})
    assert s["status"] == "stopped" and s["release"]["n"] == 0 and s["stopped_since"] == "2026-12-19"


def test_stopped_picks_come_back_when_the_release_rule_passes_after_the_stop():
    old = _losing()
    rng = np.random.default_rng(3)
    new = _joined(list(rng.normal(0.02, 0.01, 120)), [1000 + i // 4 for i in range(120)], ["2026-12-21"] * 120)
    s = proppicks.prop_status(pd.concat([old, new]), "2026-12-30", {"stopped_since": "2026-12-19"})
    assert s["release"]["n"] == 120 and s["release"]["released"] and s["status"] == "picks"
    assert s["stop"]["hit"]                             # the all-picks figure still fails; it no longer decides


def test_a_release_that_falls_back_goes_to_stopped_not_tracked():
    old = _losing()
    new = _joined([0.0] * 120, [1000 + i // 4 for i in range(120)], ["2026-12-21"] * 120)
    s = proppicks.prop_status(pd.concat([old, new]), "2026-12-30", {"stopped_since": "2026-12-19"})
    assert s["status"] == "stopped"


def _row(day, gid, aid, stat="points", side="over", line=20.5, book="DraftKings"):
    r = {c: None for c in proppicks.COLS}
    r.update({"date": day, "game_id": gid, "athlete_id": aid, "name": "A", "team": "NY", "opp": "BOS", "stat": stat,
              "side": side, "line": line, "price": 110, "book": book, "chance": 0.5, "model_chance": 0.6,
              "market_chance": 0.45, "edge": 0.05, "projection": 22.0})
    r.pop("first_seen")
    return r


def test_first_seen_is_kept_when_a_later_run_logs_the_pick_again(tmp_path, monkeypatch):
    monkeypatch.setattr(proppicks, "LOG", tmp_path / "log.csv")
    d = date(2026, 12, 19)
    t1 = datetime(2026, 12, 19, 19, 45, tzinfo=timezone.utc)
    t2 = datetime(2026, 12, 19, 22, 31, tzinfo=timezone.utc)
    proppicks.log(d, [_row("2026-12-19", "9", 5)], {"9"}, now=t1)
    proppicks.log(d, [_row("2026-12-19", "9", 5), _row("2026-12-19", "9", 6)], {"9"}, now=t2)
    lg = pd.read_csv(tmp_path / "log.csv", dtype={"first_seen": str})
    assert list(lg.columns) == proppicks.COLS
    seen = dict(zip(lg.athlete_id, lg.first_seen))
    assert seen[5] == "2026-12-19T19:45Z" and seen[6] == "2026-12-19T22:31Z"


def test_a_new_line_is_a_new_pick(tmp_path, monkeypatch):
    monkeypatch.setattr(proppicks, "LOG", tmp_path / "log.csv")
    d = date(2026, 12, 19)
    proppicks.log(d, [_row("2026-12-19", "9", 5, line=20.5)], {"9"}, now=datetime(2026, 12, 19, 19, 0, tzinfo=timezone.utc))
    proppicks.log(d, [_row("2026-12-19", "9", 5, line=21.5)], {"9"}, now=datetime(2026, 12, 19, 22, 0, tzinfo=timezone.utc))
    lg = pd.read_csv(tmp_path / "log.csv", dtype={"first_seen": str})
    assert len(lg) == 1 and lg.first_seen.iloc[0] == "2026-12-19T22:00Z"


def test_old_log_without_the_column_loads_and_keeps_blanks(tmp_path, monkeypatch):
    """Rows logged before the column keep a blank, even when today's run logs them again."""
    monkeypatch.setattr(proppicks, "LOG", tmp_path / "log.csv")
    cols = [c for c in proppicks.COLS if c != "first_seen"]
    pd.DataFrame([_row("2026-12-18", "8", 4), _row("2026-12-19", "9", 5)], columns=cols).to_csv(tmp_path / "log.csv", index=False)
    proppicks.log(date(2026, 12, 19), [_row("2026-12-19", "9", 5), _row("2026-12-19", "9", 6)], {"9"},
                  now=datetime(2026, 12, 19, 22, 0, tzinfo=timezone.utc))
    lg = pd.read_csv(tmp_path / "log.csv", dtype={"first_seen": str})
    seen = dict(zip(lg.athlete_id, lg.first_seen))
    assert pd.isna(seen[4]) and pd.isna(seen[5]) and seen[6] == "2026-12-19T22:00Z"


def test_circa_feed_key_is_relabelled_and_nothing_else_changes(tmp_path, monkeypatch):
    monkeypatch.setattr(proppicks, "LOG", tmp_path / "log.csv")
    cols = [c for c in proppicks.COLS if c != "first_seen"]
    old = pd.DataFrame([_row("2026-11-21", "7", 3, book="circasports"), _row("2026-12-10", "8", 4, book="Circa"),
                        _row("2026-12-11", "8", 5, book="BetMGM")], columns=cols)
    old.to_csv(tmp_path / "log.csv", index=False)
    proppicks.log(date(2026, 12, 19), [], set(), now=datetime(2026, 12, 19, 22, 0, tzinfo=timezone.utc))
    lg = pd.read_csv(tmp_path / "log.csv")
    assert list(lg.book) == ["Circa", "Circa", "BetMGM"]
    assert list(lg.price) == list(old.price) and list(lg.date) == list(old.date) and len(lg) == 3


def test_matchup_pdf_stopped_section_has_no_table():
    src = open(__import__("pathlib").Path(__file__).resolve().parent.parent / "reports" / "matchup_pdf.py").read()
    assert '"Tracked props: stopped" if stopped else' in src and "elif picks:" in src
