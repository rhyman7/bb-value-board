"""Fix H21 (review finding bb F-08, Dec 14, 2026): the NBA page says where each win chance comes
from, the screen cards carry the injury notes the printed cards show, and the test sections label
the model's own total as diagnostic only (decision 0.4)."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

DOCS = Path(__file__).resolve().parents[1] / "docs"

HARNESS = r"""
global.window = { LEAGUE: process.argv[2] };
global.document = { documentElement: { classList: { contains: (c) => c === "edge-look" } } };
require(process.argv[1]);
const list = JSON.parse(process.argv[3]);
process.stdout.write(window.BBEDGE.games(list));
"""


def _game(gid, frm, missing=None, line=True):
    return {"id": gid, "date": "2026-12-14", "tip": "2026-12-15T00:00:00Z", "away": "PHI", "home": "ORL",
            "margin": -0.8, "total": 220.0, "mkt_spread": -1.5 if line else None, "mkt_total": 210.5 if line else None,
            "win_prob": 0.45, "model_win_prob": 0.47, "win_prob_from": frm, "rest": {"away": 1, "home": 1},
            "missing": missing or {}}


def _cards(league, games):
    if not shutil.which("node"):
        pytest.skip("node not installed")
    out = subprocess.run(["node", "-e", HARNESS, str(DOCS / "board-edge.js"), league, json.dumps(games)],
                         capture_output=True, text=True, check=True)
    return out.stdout


def test_market_card_says_its_win_chance_is_the_market_spread():
    html = _cards("nba", [_game(1, "market")])
    assert "Win chances: the market's, from the spread" in html
    assert "Win chances are the model's" not in html


def test_mixed_day_labels_every_card():
    html = _cards("nba", [_game(1, "market"), _game(2, "model", line=False)])
    assert "Each card says where its win chances come from" in html
    assert "Win chances: the market's, from the spread" in html
    assert "Win chances: the model's own (no market line yet)" in html


def test_all_model_nba_slate_labels_every_card():
    html = _cards("nba", [_game(1, "model", line=False), _game(2, "model", line=False)])
    assert html.count("Win chances: the model's own (no market line yet)") == 2


def test_nba_card_has_no_fair_price_and_shows_the_models_chance_small():
    """Review item I16 (Dec 22, 2026)."""
    html = _cards("nba", [_game(1, "market") | {"mkt_ml_home": 105, "mkt_ml_away": -125}])
    assert "fair price" not in html
    assert "Moneyline PHI −125 · ORL +105" in html
    assert "Model 53%" in html and "Model 47%" in html      # model_win_prob, away then home
    assert ">55%" in html and ">45%" in html                # the big % is still win_prob
    none = _cards("nba", [_game(2, "model", line=False)])
    assert "fair price" not in none and "No market line yet" in none and "Model 47%" not in none
    assert "No moneyline yet" in _cards("nba", [_game(3, "market")])
    assert "the model's fair price" not in (DOCS / "nba" / "index.html").read_text()


def test_screen_card_shows_injury_notes():
    html = _cards("nba", [_game(1, "model", {"later_day": True, "started": ["A Player"]}, line=False)])
    assert "Injuries as of today&#39;s report" in html or "Injuries as of today's report" in html
    assert "Listed out but in the starting lineup, counted as playing: A Player" in html


def test_page_no_longer_says_win_chances_are_all_the_models():
    page = (DOCS / "nba" / "index.html").read_text()
    assert "Win probabilities are the model's" not in page
    assert "spread and win probability next to the market's" not in page
    assert "Each card says where its win chances come from" in page


def test_nba_test_sections_label_model_total_diagnostic():
    js = (DOCS / "board.js").read_text()
    assert 'HIDE_MODEL_TOTAL ? "Totals: diagnostic only" : "Totals"' in js
    assert 'HIDE_MODEL_TOTAL ? "First-half totals: diagnostic only" : "First-half totals"' in js
    assert "Totals rows are diagnostic only." in js
