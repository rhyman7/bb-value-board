"""Things that stop without a red run (second review F31; watchdog.quiet_alerts)."""
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import watchdog as W  # noqa: E402

NOW = datetime(2026, 12, 20, 18, 0, tzinfo=timezone.utc)


def _quiet(monkeypatch, circa_h, tip_h, live="2026-12-20T17:00:00+00:00"):
    monkeypatch.setattr(W, "_get", lambda url, token=False: {"workflow_runs": [{"status": "in_progress"}], "generatedAt": "2099-01-01T00:00:00+00:00"})
    monkeypatch.setattr(W, "_api", lambda path, *a, **k: [{"commit": {"committer": {"date": (NOW - timedelta(hours=2)).isoformat()}}}])
    monkeypatch.setattr(W, "circa_last", lambda lg, root=None: NOW - timedelta(hours=circa_h))
    monkeypatch.setattr(W, "feed_tips", lambda names=(): [NOW + timedelta(hours=tip_h)])
    return W.quiet_alerts(NOW - timedelta(hours=1), NOW)


def test_circa_log(monkeypatch):
    assert _quiet(monkeypatch, 3, 5) == []
    assert len(_quiet(monkeypatch, 24.5, 5)) == 2                 # both leagues
    assert _quiet(monkeypatch, 26, 5) == []                       # raised at the check before
    assert _quiet(monkeypatch, 24.5, 40) == []                    # no game near: nothing to log


def test_circa_last_reads_the_newest_month(tmp_path):
    (tmp_path / "nba_2026-12.csv").write_text("snapshot,league\n2026-12-31 23:10,nba\n")
    assert W.circa_last("nba", tmp_path) == datetime(2026, 12, 31, 23, 10, tzinfo=timezone.utc)
    (tmp_path / "nba_2027-01.csv").write_text("snapshot,league\n2027-01-01 00:40,nba\n2027-01-01 00:10,nba\n")
    assert W.circa_last("nba", tmp_path) == datetime(2027, 1, 1, 0, 40, tzinfo=timezone.utc)
    assert W.circa_last("cbb", tmp_path) is None
