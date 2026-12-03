"""Helpers for the stored odds look-backs (data/odds/*.csv.gz)."""
from __future__ import annotations

import pandas as pd


def last_day_per_event(df: pd.DataFrame) -> pd.DataFrame:
    """Each event's rows from its last snapshot day only. A game re-listed on a second day (a
    postponement, a tip after midnight UTC) is in the pull twice: 117 NBA and 551 college events in
    the Pinnacle files. Counting both days graded the same game twice, and taking whichever day
    showed the bigger edge picked the snapshot after the fact (outside review F-16, Dec 3, 2026)."""
    if df.empty or "snapshot_day" not in df or "event_id" not in df:
        return df
    last = df.groupby("event_id")["snapshot_day"].transform("max")
    return df[df["snapshot_day"] == last]
