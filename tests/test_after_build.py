"""L25: GitHub sends no workflow_run event for a build started with the Actions token, so the board
build itself must start every Action that follows it (the pre-tip loop has the Watchdog, fix H20)."""
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")
WF = Path(__file__).resolve().parents[1] / ".github" / "workflows"
BUILD = "Update NBA and college boards"


def _load(name):
    d = yaml.safe_load((WF / name).read_text())
    return d, d.get("on") or d.get(True)      # yaml reads the key `on` as True


def _step():
    d, _ = _load("update-nba.yml")
    return d, next(s for s in d["jobs"]["update"]["steps"] if s.get("name") == "Start the PDFs and the shadow columns")


def test_every_follower_is_started_by_the_build_and_can_be():
    _, step = _step()
    followers = [p.name for p in WF.glob("*.yml")
                 if BUILD in ((_load(p.name)[1].get("workflow_run") or {}).get("workflows") or [])]
    assert {"matchup-report.yml", "shadow-columns.yml", "pretip.yml"} <= set(followers)
    for f in set(followers) - {"pretip.yml"}:
        assert f in step["run"], f
        assert "workflow_dispatch" in _load(f)[1], f


def test_only_for_the_tokens_builds_and_never_fails_one():
    d, step = _step()
    assert "success()" in step["if"] and "github.actor == 'github-actions[bot]'" in step["if"]
    assert step["continue-on-error"] is True and d["permissions"]["actions"] == "write"
    names = [s.get("name") for s in d["jobs"]["update"]["steps"]]
    assert names.index("Commit") < names.index(step["name"])
