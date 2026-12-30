"""oddsapi/history.py: one season at a time, never a day still to come (F32, Dec 30, 2026)."""
import csv
import gzip
import json
from datetime import datetime, timedelta, timezone

import pytest

from oddsapi import history as h

UTC = timezone.utc


def test_due():
    assert not h.due("2027-04-12", "nba_2027", datetime(2027, 4, 12, 15, 59, tzinfo=UTC))
    assert h.due("2027-04-11", "nba_2027", datetime(2027, 4, 12, 11, tzinfo=UTC))


def test_chosen():
    plan = {"nba_2026": [1], "nba_2027": [2]}
    assert h.chosen(plan, "nba_2027") == {"nba_2027": [2]}
    assert h.chosen(plan, "") == plan
    with pytest.raises(SystemExit):
        h.chosen(plan, "nba_2028")


def test_plan_has_every_day_of_the_season():
    days = json.loads((h.DIR / "plan.json").read_text())["nba_2027"]
    assert (days[0], days[-1], len(days), len(set(days))) == ("2026-10-20", "2027-04-11", 174, 174)


def test_run_buys_past_days_once(tmp_path, monkeypatch):
    now = datetime.now(UTC)
    past, future = f"{now - timedelta(days=2):%Y-%m-%d}", f"{now + timedelta(days=2):%Y-%m-%d}"
    (tmp_path / "plan.json").write_text(json.dumps({"nba_2098": [past], "nba_2099": [past, future]}))
    asked = []
    monkeypatch.setattr(h, "DIR", tmp_path)
    monkeypatch.setattr(h.client, "get", lambda path, **kw: (asked.append(kw["date"]) or {"timestamp": None, "data": []}, {}))
    monkeypatch.setenv("KEYS", "nba_2099")
    h.run()
    h.run()
    assert asked == [f"{past}T16:00:00Z"]
    assert not (tmp_path / "nba_2098.csv.gz").exists()
    with gzip.open(tmp_path / "nba_2099.csv.gz", "rt") as f:
        assert [r["snapshot_day"] for r in csv.DictReader(f)] == [past]
