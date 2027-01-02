"""Stored grades for the tracked NBA bets (Outstanding tracker F34, Jan 2, 2027).

The prop picks and the sharp-price spreads were graded afresh from the box scores on every build and only
the totals were kept, so a changed grade left no trace. Each grade is now also kept as a row:

    docs/lines/nba_prop_results.csv    one row per graded prop pick, at the pick's logged price
    docs/lines/nba_sharp_results.csv   one row per graded spread flag: `record` is "first" (the first flag of
                                       the game at any book) or "mine" (the first at Ryan's books)

Append-only, written by the board build only (the pre-tip loop never grades here). A grade that comes out
differently later, such as after a stat correction, is added as a new row with its own `graded_at`; the old
row stays, and the newest row for a bet is its grade. The pages still work their records out as before:
nothing here feeds a number that is shown. scripts/records_rules.py holds and checks both files.
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

PROPS, SHARP = "nba_prop_results.csv", "nba_sharp_results.csv"       # kept beside the log they grade
PROP_KEY = ["date", "game_id", "athlete_id", "stat", "side"]
PROP_COLS = ["graded_at", *PROP_KEY, "line", "price", "book", "actual", "result", "units"]
SHARP_KEY = ["record", "game_id"]
SHARP_COLS = ["graded_at", *SHARP_KEY, "fetched_at", "side", "team", "spread", "price", "book", "margin", "result", "units", "clv_pin"]


def _result(res) -> list[str]:
    return ["W" if x > 0 else "L" if x < 0 else "P" for x in res]


def _text(d: pd.DataFrame) -> pd.DataFrame:
    """Every value as the file holds it, so a row read back compares equal to the same grade made again."""
    num = lambda v: "" if pd.isna(v) else str(int(v)) if float(v) == int(v) else str(round(float(v), 4))
    return d.apply(lambda s: s.map(num) if pd.api.types.is_numeric_dtype(s) else s.fillna("").astype(str))


def append(path: Path, rows: pd.DataFrame, key: list[str], cols: list[str], now: datetime | None = None) -> int:
    """Add the rows whose bet has no stored grade, or a different one. Returns how many were added."""
    if not len(rows):
        return 0
    new = _text(rows[cols[1:]])
    same = cols[1:]
    if path.exists():
        last = pd.read_csv(path, dtype=str, keep_default_na=False).drop_duplicates(key, keep="last")
        have = set(map(tuple, last[same].to_numpy()))
        new = new[[tuple(r) not in have for r in new.to_numpy()]]
    if not len(new):
        return 0
    at = (now or datetime.now(timezone.utc)).isoformat(timespec="seconds")
    new.insert(0, "graded_at", at)
    path.parent.mkdir(parents=True, exist_ok=True)
    new.to_csv(path, mode="a", header=not path.exists(), index=False)
    return len(new)


def props(m: pd.DataFrame, folder: Path) -> int:
    """m: proppicks.grade's graded picks (res, profit, actual beside the logged pick)."""
    return append(folder / PROPS, m.assign(result=_result(m.res), units=m.profit), PROP_KEY, PROP_COLS)


def sharp(parts: dict[str, pd.DataFrame], folder: Path) -> int:
    """parts: record name -> sharp._record's graded flags (res, profit, margin, clv_pin)."""
    x = [d.assign(record=k, result=_result(d.res), units=d.profit) for k, d in parts.items() if d is not None and len(d)]
    return append(folder / SHARP, pd.concat(x, ignore_index=True), SHARP_KEY, SHARP_COLS) if x else 0
