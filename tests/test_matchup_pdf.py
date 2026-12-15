"""Matchup report PDFs (fix H18, Dec 14, 2026; review finding bb F-01).

- The market spread is printed as the home team's line: the feed's mkt_spread is the home margin
  (+ = home favoured), so a home favourite by 8.5 reads "MEM -8.5", never "MEM +8.5".
- The NBA PDF never prints the model's own total (decision 0.4): the market total, or "-" without one.
  College still shows its model total.
"""
from pathlib import Path

import pytest

# The board build (update-nba.yml) doesn't install reportlab; only matchup-report.yml does. Skip
# there instead of failing the build (Dec 15, 2026: both basketball builds failed on this import).
pytest.importorskip("reportlab")
pdfplumber = pytest.importorskip("pdfplumber")

from reports import matchup_pdf as m  # noqa: E402


def test_fmt_market_spread_is_the_home_line():
    assert m.fmt_market_spread("MEM", 8.5) == "MEM -8.5"     # home favoured
    assert m.fmt_market_spread("CHA", -1.5) == "CHA +1.5"    # home underdog
    assert m.fmt_market_spread("CLE", 0.0) == "CLE Pick'em"
    assert m.fmt_market_spread("CLE", None) == "-"


def test_fmt_total_hides_the_nba_model_total():
    assert m.fmt_total({"total": 232.7, "projection_total": 232.7, "mkt_total": None}, "nba") == "-"
    assert m.fmt_total({"total": 232.7, "projection_total": 224.5, "mkt_total": 224.5}, "nba") == "224.5"
    assert m.fmt_total({"total": 149.1, "mkt_total": 146.5}, "cbb") == "149.1"     # college keeps its total
    assert m.fmt_total({"total": None}, "cbb") == "-"


def _game(gid, away, home, ms, mt, total):
    return {"id": gid, "date": "2026-12-14", "tip": f"2026-12-15T00:{gid[-1]}0:00+00:00", "away": away, "home": home,
            "neutral": False, "margin": 7.0, "total": total, "projection": ms if ms is not None else 7.0,
            "projection_total": mt if mt is not None else total, "win_prob": 0.74, "pace": 99.0,
            "mkt_spread": ms, "mkt_total": mt, "players": {}}


def _render(tmp_path, monkeypatch, lg, games):
    feed = {"generatedAt": "2026-12-14T22:31:00+00:00", "games": games}
    teams = {t: {} for g in games for t in (g["home"], g["away"])}
    dash = {"teams": teams, "games": []}
    monkeypatch.setitem(m.LEAGUES, lg, dict(m.LEAGUES[lg], players=None))
    monkeypatch.setattr(m, "load", lambda src: feed if str(src).endswith(m.LEAGUES[lg]["feed"]) else dash)
    path = m.build(lg, "2026-12-14", dash_src="fixture", out_dir=tmp_path)
    with pdfplumber.open(path) as pdf:
        return "\n".join(p.extract_text() or "" for p in pdf.pages)


def test_nba_pdf_spread_sign_and_hidden_total(tmp_path, monkeypatch):
    text = _render(tmp_path, monkeypatch, "nba", [
        _game("g1", "WSH", "BOS", 8.5, 212.5, 219.1),     # home favourite, market total posted
        _game("g2", "SA", "CLE", None, None, 232.7),      # no market line or total yet
    ])
    assert "BOS -8.5" in text and "BOS +8.5" not in text
    assert "212.5" in text and "219.1" not in text
    assert "232.7" not in text                            # the model total never prints


def test_cbb_pdf_spread_sign_keeps_model_total(tmp_path, monkeypatch):
    g = _game("g1", "STET", "CIN", 29.5, 146.5, 149.1)
    g.pop("projection_total")                             # the college feed has no projection_total
    text = _render(tmp_path, monkeypatch, "cbb", [g])
    assert "CIN -29.5" in text and "CIN +29.5" not in text
    assert "149.1" in text
