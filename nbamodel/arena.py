"""NBA arena assists number: how many assists visiting teams are credited at an arena, above or
below normal, from the arena's last two seasons. Fixed for the season in data/arena_assists_<season>.json.

Waiting, not live: a trade-off recorded Dec 29, 2026 (Ryan). With the switch off the board build
does nothing here. With it on, each game in docs/feed/nba.json carries "arena_assists", which the
shadow log records until the April 2027 recheck. It changes no projection, price, pick or stake.
Provisional [whats_live: nba-arena-assists].
"""
from __future__ import annotations

import json
from pathlib import Path

ARENA_ASSISTS = False
SEASON = 2027
FILE = Path(__file__).resolve().parent.parent / "data" / f"arena_assists_{SEASON}.json"


def number(home: str) -> float | None:
    """The arena number for a game at this home team's arena; None when off or unknown."""
    if not ARENA_ASSISTS or not FILE.is_file():
        return None
    v = json.loads(FILE.read_text()).get("arenas", {}).get(str(home))
    return None if v is None else float(v)
