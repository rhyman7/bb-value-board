"""Fix G9 (Dec 16, 2026): the college cards lead with the market's win chance, show the model's own
chance beside it and never turn the model's chance into a fair price. win_prob in the feed stays the
model's, so the archive, line log and grading are unchanged."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from cbbmodel.pipeline import market_win

DOCS = Path(__file__).resolve().parents[1] / "docs"

HARNESS = r"""
global.window = { LEAGUE: process.argv[2] };
global.document = { documentElement: { classList: { contains: (c) => c === "edge-look" } } };
require(process.argv[1]);
process.stdout.write(window.BBEDGE.games(JSON.parse(process.argv[3])));
"""


def _game(gid, sp=None, mlh=None, mla=None):
    p, frm = market_win(sp, mlh, mla)
    return {"id": gid, "date": "2026-12-16", "tip": "2026-12-17T00:00:00Z", "away": "ALA", "home": "USF",
            "margin": -2.5, "total": 181.0, "mkt_spread": sp, "mkt_total": 176.5 if sp is not None else None,
            "mkt_ml_home": mlh, "mkt_ml_away": mla, "win_prob": 0.403, "mkt_win_prob": p, "mkt_win_from": frm,
            "missing": {}}


def _cards(league, games):
    if not shutil.which("node"):
        pytest.skip("node not installed")
    out = subprocess.run(["node", "-e", HARNESS, str(DOCS / "board-edge.js"), league, json.dumps(games)],
                         capture_output=True, text=True, check=True)
    return out.stdout


def test_market_win_sources():
    assert market_win(-8.5, 279, -351) == (0.237, "moneyline")   # power no-vig, home underdog
    assert market_win(3.5, None, None) == (0.631, "spread")
    assert market_win(None, None, None) == (None, "none")
    assert market_win(0.0, 100, 100)[0] == 0.5


def test_moneyline_card_leads_with_market_and_has_no_fair_price():
    html = _cards("cbb", [_game(1, -8.5, 279, -351)])
    assert "Model's fair price" not in html
    assert ">24%" in html and "Model 40%" in html and "Model 60%" in html
    assert "from the moneyline (no vig)" in html


def test_spread_only_and_no_line_cards():
    html = _cards("cbb", [_game(1, 3.5), _game(2)])
    assert "from the spread" in html and "No moneyline yet" in html
    assert "the model's own (no market line yet)" in html and "No market line yet" in html
    assert "Model's fair price" not in html


def test_nba_cards_keep_their_fair_price():
    g = _game(1, -8.5, 279, -351) | {"model_win_prob": 0.403, "win_prob_from": "market"}
    assert "Model's fair price" in _cards("nba", [g])


def test_college_pages_draw_no_fair_price():
    js = (DOCS / "board.js").read_text()
    assert 'if (L === "cbb") return "–";' in js
    gj = (DOCS / "game.js").read_text()
    assert 'const fairCell = CBB ? "–"' in gj
    page = (DOCS / "cbb" / "index.html").read_text()
    assert "Win probabilities are the model's" not in page
    assert "model's fair price" not in page


def test_feed_keeps_model_win_prob():
    src = (Path(__file__).resolve().parents[1] / "cbbmodel" / "pipeline.py").read_text()
    assert '"win_prob": round(float(1 / (1 + np.exp(-m / WIN_SCALE))), 3)' in src
    assert '"mkt_win_prob": mkt_p, "mkt_win_from": mkt_from' in src
