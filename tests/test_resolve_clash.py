"""The clash resolver keeps both sides' rows of an append-only log (fix H19, Dec 14, 2026; review
finding bb F-03). Before H19 it took the build's copy, which deleted the rows the pre-tip loop had
just appended (Circa logs on Dec 6, 9 and 12, 2026)."""
import importlib.util
import os
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("resolve_clash", ROOT / "scripts" / "resolve_clash.py")
rc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rc)

HEAD = "fetched_at,league,event_id,book,price\n"


def test_every_pretip_file_has_a_rule():
    wf = (ROOT / ".github" / "workflows" / "pretip.yml").read_text()
    files = re.search(r'FILES="([^"]+)"', wf).group(1).split()
    examples = {"docs/lines/circa": "docs/lines/circa/nba_2026-12.csv",
                "docs/archive/nba": "docs/archive/nba/2026-12-14.json",
                "docs/archive/cbb": "docs/archive/cbb/2026-12-14.json",
                "docs/lines/api_usage": "docs/lines/api_usage/nba-pre-tip-updates_2026-12.csv"}
    for f in files:
        assert rc.rule_for(examples.get(f, f))[0] is not None, f


def test_union_keeps_both_sides_rows_once():
    base = HEAD + "1,nba,a,pinnacle,-110\n"
    loop = base + "2,nba,b,pinnacle,-120\n2,nba,c,circa,+100\n"
    build = base + "3,nba,d,pinnacle,-130\n2,nba,b,pinnacle,-120\n"     # one row the loop also wrote
    out = rc.merge_union(loop, build).splitlines()
    assert out == ["fetched_at,league,event_id,book,price", "1,nba,a,pinnacle,-110", "2,nba,b,pinnacle,-120",
                   "2,nba,c,circa,+100", "3,nba,d,pinnacle,-130"]


def test_union_with_a_new_column_on_one_side():
    loop = HEAD + "2,nba,b,pinnacle,-120\n"
    build = "fetched_at,league,event_id,book,price,limit\n3,nba,d,pinnacle,-130,500\n"
    out = rc.merge_union(loop, build).splitlines()
    assert out[0] == "fetched_at,league,event_id,book,price,limit"
    assert "2,nba,b,pinnacle,-120," in out and "3,nba,d,pinnacle,-130,500" in out


def test_keyed_takes_the_loops_rows_only_where_the_build_left_them():
    h = "date,game_id,name,side\n"
    base = h + "d1,g1,A,over\nd1,g2,B,over\n"
    loop = h + "d1,g1,A,over\nd1,g2,B2,under\nd1,g3,C,over\n"    # re-picked g2, added g3
    build = h + "d1,g1,A1,under\nd1,g2,B,over\nd1,g4,D,over\n"   # re-picked g1, left g2, added g4
    out = rc.merge_keyed(base, loop, build, ("date", "game_id")).splitlines()[1:]
    assert out == ["d1,g1,A1,under", "d1,g2,B2,under", "d1,g4,D,over", "d1,g3,C,over"]
    # a key both changed keeps the build's rows; the replaced rows never come back
    loop2 = h + "d1,g1,A9,over\nd1,g2,B,over\n"
    out2 = rc.merge_keyed(base, loop2, build, ("date", "game_id"))
    assert "A9" not in out2 and "d1,g1,A1,under" in out2 and "d1,g1,A,over" not in out2


def test_build_rule_and_unlisted_files_take_the_builds_copy():
    assert rc.settle("docs/feed/nba.json", "{}", '{"a": 1}', '{"a": 2}')[0] is None
    text, what = rc.settle("docs/new_thing.json", "{}", "{}", "{}")
    assert text is None and "NO RULE" in what


def _git(repo, *a):
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t",
               GIT_COMMITTER_EMAIL="t@t", GIT_EDITOR="true")
    return subprocess.run(["git", *a], cwd=repo, env=env, capture_output=True, text=True)


def test_a_real_rebase_clash_keeps_the_loops_rows(tmp_path, monkeypatch):
    """Two divergent copies of a Circa log, settled the way update-nba.yml does it."""
    repo = tmp_path / "r"
    f = repo / "docs" / "lines" / "circa" / "nba_2026-12.csv"
    f.parent.mkdir(parents=True)
    if _git(repo.parent, "init", "-q", "-b", "main", str(repo)).returncode:
        pytest.skip("git not available")
    f.write_text(HEAD + "1,nba,a,pinnacle,-110\n")
    _git(repo, "add", "-A"); _git(repo, "commit", "-qm", "base")
    _git(repo, "checkout", "-qb", "build")
    f.write_text(f.read_text() + "3,nba,d,pinnacle,-130\n")
    _git(repo, "commit", "-qam", "Board update")
    _git(repo, "checkout", "-q", "main")
    f.write_text(f.read_text() + "2,nba,b,pinnacle,-120\n2,nba,c,circa,+100\n")
    _git(repo, "commit", "-qam", "Pre-tip update")
    _git(repo, "checkout", "-q", "build")
    assert _git(repo, "rebase", "main").returncode != 0            # the clash
    monkeypatch.setattr(rc, "ROOT", repo)
    assert rc.main([]) == 0
    assert _git(repo, "rebase", "--continue").returncode == 0
    rows = f.read_text().splitlines()
    assert rows == ["fetched_at,league,event_id,book,price", "1,nba,a,pinnacle,-110", "2,nba,b,pinnacle,-120",
                    "2,nba,c,circa,+100", "3,nba,d,pinnacle,-130"]


def test_union_keeps_a_row_one_copy_holds_twice():
    loop = HEAD + "1,nba,a,pinnacle,-110\n2,nba,b,pinnacle,-120\n2,nba,b,pinnacle,-120\n"
    build = HEAD + "1,nba,a,pinnacle,-110\n3,nba,d,pinnacle,-130\n"
    out = rc.merge_union(loop, build).splitlines()[1:]
    assert out == ["1,nba,a,pinnacle,-110", "2,nba,b,pinnacle,-120", "2,nba,b,pinnacle,-120", "3,nba,d,pinnacle,-130"]


def test_line_endings_are_kept_byte_for_byte():
    """The Circa logs end lines with \\r\\n (csv.writer); a merge must not rewrite every line (H19b)."""
    for p in [*sorted((ROOT / "docs" / "lines").glob("*.csv")), *sorted((ROOT / "docs" / "lines" / "circa").glob("*.csv"))]:
        t = p.read_bytes().decode("utf-8")
        if rc.merge_union(t, t) != t:                     # no assert diff: these files are large
            pytest.fail(f"{p.name}: a merge with itself changed its bytes")
    crlf = HEAD.replace("\n", "\r\n")
    loop = crlf + "2,nba,b,pinnacle,-120\r\n"
    build = crlf + "3,nba,d,pinnacle,-130\r\n"
    assert rc.merge_union(loop, build) == crlf + "2,nba,b,pinnacle,-120\r\n3,nba,d,pinnacle,-130\r\n"
    h = "date,game_id,name\r\n"
    assert rc.merge_keyed(h, h + "d1,g1,A\r\n", h + "d1,g2,B\r\n", ("date", "game_id")) == h + "d1,g2,B\r\nd1,g1,A\r\n"


def test_a_real_crlf_clash_keeps_bytes(tmp_path, monkeypatch):
    repo = tmp_path / "r"
    f = repo / "docs" / "lines" / "circa" / "cbb_2026-12.csv"
    f.parent.mkdir(parents=True)
    if _git(repo.parent, "init", "-q", "-b", "main", str(repo)).returncode:
        pytest.skip("git not available")
    _git(repo, "config", "core.autocrlf", "false")
    base = HEAD.replace("\n", "\r\n") + "1,cbb,a,pinnacle,-110\r\n"
    f.write_bytes(base.encode()); _git(repo, "add", "-A"); _git(repo, "commit", "-qm", "base")
    _git(repo, "checkout", "-qb", "build")
    f.write_bytes((base + "3,cbb,d,pinnacle,-130\r\n").encode()); _git(repo, "commit", "-qam", "Board update")
    _git(repo, "checkout", "-q", "main")
    f.write_bytes((base + "2,cbb,b,pinnacle,-120\r\n").encode()); _git(repo, "commit", "-qam", "Pre-tip update")
    _git(repo, "checkout", "-q", "build")
    assert _git(repo, "rebase", "main").returncode != 0
    monkeypatch.setattr(rc, "ROOT", repo)
    rc.main([])
    assert _git(repo, "rebase", "--continue").returncode == 0
    assert f.read_bytes() == (base + "2,cbb,b,pinnacle,-120\r\n3,cbb,d,pinnacle,-130\r\n").encode()


def test_the_loops_own_clash_keeps_both_sides_rows(tmp_path, monkeypatch):
    """Fix H20: the pre-tip loop's rebase onto a build's commit (sides swapped) runs the same rules:
    the Circa log keeps both sides' rows; a rebuilt file (the feed) takes the build's copy."""
    repo = tmp_path / "r"
    f = repo / "docs" / "lines" / "circa" / "nba_2026-12.csv"
    feed = repo / "docs" / "feed" / "nba.json"
    f.parent.mkdir(parents=True); feed.parent.mkdir(parents=True)
    if _git(repo.parent, "init", "-q", "-b", "main", str(repo)).returncode:
        pytest.skip("git not available")
    _git(repo, "config", "core.autocrlf", "false")
    base = HEAD.replace("\n", "\r\n") + "1,nba,a,pinnacle,-110\r\n"
    f.write_bytes(base.encode()); feed.write_text('{"v": 0}')
    _git(repo, "add", "-A"); _git(repo, "commit", "-qm", "base")
    _git(repo, "checkout", "-qb", "loop")
    f.write_bytes((base + "2,nba,b,pinnacle,-120\r\n").encode()); feed.write_text('{"v": "loop"}')
    _git(repo, "commit", "-qam", "Pre-tip update")
    _git(repo, "checkout", "-q", "main")
    f.write_bytes((base + "3,nba,d,pinnacle,-130\r\n").encode()); feed.write_text('{"v": "build"}')
    _git(repo, "commit", "-qam", "Board update")
    _git(repo, "checkout", "-q", "loop")
    assert _git(repo, "rebase", "main").returncode != 0
    monkeypatch.setattr(rc, "ROOT", repo)
    assert rc.main(["--loop"]) == 0
    assert _git(repo, "rebase", "--continue").returncode == 0
    assert f.read_bytes() == (base + "2,nba,b,pinnacle,-120\r\n3,nba,d,pinnacle,-130\r\n").encode()
    assert feed.read_text() == '{"v": "build"}'


def test_credit_log_rows_written_per_run_b7(tmp_path, monkeypatch):
    """Review item B7 (Dec 18, 2026): a run that called the Odds API leaves one row in its workflow's file."""
    from oddsapi import client
    monkeypatch.setattr(client, "USAGE_DIR", str(tmp_path))
    monkeypatch.setattr(client, "calls_total", 3)
    monkeypatch.setattr(client, "used_total", 18)
    monkeypatch.setattr(client, "last_remaining", 4766000)
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_WORKFLOW", "NBA pre-tip updates")
    monkeypatch.setenv("GITHUB_RUN_ID", "42")
    client._log_run()
    client._log_run()
    (f,) = list(tmp_path.iterdir())
    assert f.name.startswith("nba-pre-tip-updates_") and rc.rule_for("docs/lines/api_usage/" + f.name)[0] == "union"
    lines = f.read_text().splitlines()
    assert lines[0] == "time,workflow,run_id,script,calls,credits,remaining" and len(lines) == 3
    assert lines[1].split(",")[1:] [:1] == ["nba-pre-tip-updates"] and lines[1].endswith(",3,18,4766000")
    monkeypatch.delenv("GITHUB_ACTIONS")
    client._log_run()
    assert len(f.read_text().splitlines()) == 3      # local runs never log
