"""College matchup grades (Dec 16, 2026, Unfinished audit tracker U9): display only, two position
groups, Division I only, and the NBA settings unchanged."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from nbamodel import matchup as M  # noqa: E402
from cbbmodel import matchup as C  # noqa: E402


def test_college_grade_is_display_only():
    k = C.kit({1, 2})
    assert k.apply == {} and not k.nba_extras and k.team_min == 200.0 and k.teams == {1, 2}
    assert k.season_types == (2, 3)


def test_college_position_groups():
    g = C.kit().pos_group
    assert [g(x) for x in ("G", "PG", "SG", "F", "C", "PF", "SF", None, "ATH")] == ["G", "G", "G", "F", "F", "F", "F", "F", "F"]


def test_nba_kit_unchanged():
    k = M.NBA_KIT
    assert k.apply is M.APPLY and k.team_min == 240.0 and k.season_types == (2,) and k.nba_extras and k.teams is None
    assert [k.pos_group(x) for x in ("G", "F", "C", "PG", None)] == ["G", "F", "C", "F", "F"]
