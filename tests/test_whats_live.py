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
    data = {"applied": [{"id": "x", "league": "NBA", "since": "2026-12-03", "title": "t", "what": "w", "off": "o", "unseen": "u", "rule": "r",
                         "settings": [{"label": "NOPE", "file": "nbamodel/matchup.py", "regex": "^NOPE = (\\S+)"}], "code": []}], "waiting": []}
    bad = m.problems(data)
    assert any("NOPE was not found" in b for b in bad)
    assert any("nbamodel/players.py" in b and "nba-threes-by-attempts" in b for b in bad)   # the threes change is not in this list
    assert m.value({"file": "nbamodel/matchup.py", "regex": "^APPLY = (\\{[^}]*\\})"}).startswith("{")


def test_conventions_file_holds_the_keep_rule():
    text = (ROOT / "CONVENTIONS.md").read_text()
    for must in ("## The keep rule", "written down before the run", "at least 1 standard error", "## What's live", "DraftKings, FanDuel and Kalshi"):
        assert must in text, must


def test_a_second_provisional_change_in_a_named_file_is_a_problem(tmp_path, monkeypatch):
    """Fix A4 (Dec 3, 2026): naming a file once no longer covers every provisional change in it."""
    m = _mod()
    (tmp_path / "nbamodel").mkdir()
    (tmp_path / "nbamodel" / "x.py").write_text("A = 1  # provisional [whats_live: a]\nB = 2  # provisional, another change\n")
    monkeypatch.setattr(m, "ROOT", tmp_path)
    data = {"applied": [{"id": "a", "league": "NBA", "since": "2026-12-03", "title": "t", "what": "w", "off": "o", "unseen": "u", "rule": "r",
                         "settings": [{"label": "A", "file": "nbamodel/x.py", "regex": "^A = (\\S+)"}]}], "waiting": []}
    bad = m.problems(data)
    assert bad == ['nbamodel/x.py:2 says "provisional" without naming its row: add "[whats_live: <row id>]"']

