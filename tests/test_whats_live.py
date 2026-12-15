"""The What's live list agrees with the code (scripts/whats_live.py)."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _mod():
    spec = importlib.util.spec_from_file_location("whats_live", ROOT / "scripts" / "whats_live.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_every_provisional_change_is_listed_and_every_setting_is_found():
    assert _mod().check() == []


def test_a_missing_setting_or_an_unlisted_provisional_file_is_a_problem(tmp_path):
    m = _mod()
    data = {"applied": [{"id": "x", "status": "live", "league": "NBA", "since": "2026-12-03", "title": "t", "what": "w", "off": "o", "unseen": "u", "rule": "r",
                         "settings": [{"label": "NOPE", "file": "nbamodel/matchup.py", "regex": "^NOPE = (\\S+)"}], "code": []}], "waiting": []}
    bad = m.problems(data)
    assert any("NOPE was not found" in b for b in bad)
    assert any("nbamodel/players.py" in b and "nba-threes-by-attempts" in b for b in bad)   # the threes change is not in this list
    assert m.value({"file": "nbamodel/matchup.py", "regex": "^APPLY = (\\{[^}]*\\})"}).startswith("{")


def test_conventions_file_holds_the_keep_rule():
    text = (ROOT / "CONVENTIONS.md").read_text()
    for must in ("## The keep rule", "written down before the run", "at least 1 standard error", "## What's live", "DraftKings, FanDuel and Kalshi",
                 "trade-offs wait; they don't go live", '"status": "waiting"'):
        assert must in text, must


def test_a_second_provisional_change_in_a_named_file_is_a_problem(tmp_path, monkeypatch):
    """Fix A4 (Dec 3, 2026): naming a file once no longer covers every provisional change in it."""
    m = _mod()
    (tmp_path / "nbamodel").mkdir()
    (tmp_path / "nbamodel" / "x.py").write_text("A = 1  # provisional [whats_live: a]\nB = 2  # provisional, another change\n")
    monkeypatch.setattr(m, "ROOT", tmp_path)
    data = {"applied": [{"id": "a", "status": "live", "league": "NBA", "since": "2026-12-02", "title": "t", "what": "w", "off": "o", "unseen": "u", "rule": "r",
                         "settings": [{"label": "A", "file": "nbamodel/x.py", "regex": "^A = (\\S+)"}]}], "waiting": []}
    bad = m.problems(data)
    assert bad == ['nbamodel/x.py:2 says "provisional" without naming its row: add "[whats_live: <row id>]"']



def test_trade_offs_wait_and_never_go_live():
    """Fix D3 (decision 0.3, Dec 3, 2026): a trade-off is recorded as waiting, switched off, never applied."""
    m = _mod()
    row = {"id": "t", "league": "NBA", "area": "a", "title": "t", "what": "w", "off": "o", "unseen": "u", "rule": "r", "settings": [],
           "flip": {"boards": ["nba"], "edits": []}}
    def bad(**data):
        return [b for b in m.problems({"applied": [], "waiting": [], **data}) if b.startswith("t:")]   # this row's problems only
    assert any("rows in \"applied\" are 'live'" in b for b in bad(applied=[dict(row, since="2026-11-30")]))           # no status
    assert any("rows in \"waiting\" are 'waiting'" in b for b in bad(waiting=[dict(row, since="2026-12-05", status="live")]))
    assert any("needs a flip" in b for b in bad(waiting=[dict(row, since="2026-12-05", status="waiting", flip={"skip": "x"})]))
    late = dict(row, since="2026-12-05", status="live", basis="Ryan's call on a trade-off")
    got = bad(applied=[late])
    assert any('without "kept"' in b for b in got) and any("basis says trade-off" in b for b in got)
    assert not bad(applied=[dict(late, basis="Kept under the rule", kept="rule")])
    assert not bad(waiting=[dict(row, since="2026-12-05", status="waiting")])
    assert not bad(applied=[dict(row, since="2026-12-02", status="live", basis="Ryan's call; a trade-off")])          # not retroactive
    # Dec 3 itself counts (Dec 7, 2026; it was "after"), unless the row went live before the decision that evening
    assert any('without "kept"' in b for b in bad(applied=[dict(row, since="2026-12-03", status="live", basis="Ryan's call; a trade-off")]))
    assert not bad(applied=[dict(row, since="2026-12-03", status="live", basis="Ryan's call; a trade-off", before_0_3=True)])


def test_the_page_renders_every_row_and_the_check_leaves_it_out_of_the_board_build(tmp_path, monkeypatch):
    """scripts/whats_live.py writes docs/whats-live/index.html (Dec 9, 2026). A stale page is a problem
    for --check (pull requests) but never for check(), which the NBA board build's pytest run calls."""
    import json
    m = _mod()
    data = json.loads(m.LIST.read_text())
    page = m.render(data)
    for e in data["applied"] + data.get("waiting", []):
        assert f'id="{e["id"]}"' in page and m.esc(e["title"]) in page
    assert "NOT FOUND" not in page and "What's live: football" in page
    monkeypatch.setattr(m, "PAGE", tmp_path / "index.html")          # no page at all
    assert m.page_problems(data) and m.check() == []
    (tmp_path / "index.html").write_text(page)
    assert m.page_problems(data) == []


def test_a_waiting_row_without_why_renders():
    """Fix H26 (review finding bb F-16): the page read e['why'], which waiting rows don't carry."""
    import json
    m = _mod()
    data = json.loads((ROOT / "data" / "whats_live.json").read_text())
    data["waiting"] = [{"id": "w", "status": "waiting", "league": "NBA", "area": "a", "title": "T", "since": "2026-12-14",
                        "basis": "A trade-off", "what": "w", "off": "o", "unseen": "u", "rule": "r", "settings": [],
                        "flip": {"boards": ["nba"], "edits": []}}]
    assert "A trade-off" in m.render(data)


def test_college_model_inputs_have_rows():
    """Fix H26 (review finding bb F-10): every live input of the college game model is listed."""
    import json
    ids = {e["id"] for e in json.loads((ROOT / "data" / "whats_live.json").read_text())["applied"]}
    assert {"cbb-far-road-trip", "cbb-missing-players", "cbb-lineup-strength"} <= ids
