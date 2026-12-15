"""Shadow columns (fix D1, basketball): which columns each board gets, the merge, the reader."""
import csv
import gzip
import io
import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import shadow_columns as S  # noqa: E402
import shadow_read as SR  # noqa: E402


def test_columns_from_the_list():
    data = json.loads((Path(__file__).resolve().parent.parent / "data" / "whats_live.json").read_text())
    for board in ("nba", "cbb"):
        cols, _ = S.columns(data, board, pff=False)
        want = [e["id"] for e in data["applied"] if board in e["flip"].get("boards", [])]
        wait = [e["id"] for e in data.get("waiting", []) if board in e["flip"].get("boards", [])]
        # live rows (switched off), then waiting rows (switched on), then all_off: the live rows only
        assert [c["col"] for c in cols] == want + wait + ["all_off"]
        assert len(cols[-1]["flips"]) == len(want)


def _part(path, rows):
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(S.FIELDS)
    for col, k, v in rows:
        kind, rest = k.split("|", 1)
        key, qty = rest.rsplit("|", 1)
        w.writerow(["2026-12-04T16:30:00Z", col, kind, key, qty, "" if v is None else v])
    path.write_bytes(gzip.compress(buf.getvalue().encode()))


def test_merge_and_read(tmp_path):
    parts, log = tmp_path / "parts", tmp_path / "log"
    parts.mkdir()
    log.mkdir()
    tip = pd.Timestamp("2026-12-05T00:30:00Z").timestamp()
    _part(parts / "nba_1of1.csv.gz", [("live", "game|1|kickoff", tip), ("live", "game|1|win_prob", 0.6),
                                      ("live", "player|1|7|points", 20.0), ("a", "game|1|win_prob", 0.55)])
    (parts / "nba_1of1.json").write_text(json.dumps({
        "board": "nba", "season": 2026, "week": 49, "built": "2026-12-04T16:30:00Z", "shard": "1/1", "sha": "x",
        "pff": False, "columns": ["a", "b"], "status": [["a", "OK", ""], ["b", "OK", ""]], "notes": [],
        "live_numbers": 3, "match_published": 1.0}))
    S.merge(parts, log)
    win = SR.load(log, "nba", "a", kind="game", qty="win_prob")
    assert list(win["shadow"]) == [0.55] and list(win["live"]) == [0.6]
    pts = SR.load(log, "nba", "b", kind="player", qty="points")       # ran, changed nothing
    assert list(pts["shadow"]) == [20.0]
