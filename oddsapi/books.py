"""Ryan's books, and the switch for Kalshi closing to him (second review F19, his decision of Dec 29, 2026;
Master M20). The football boards hold the same setting in fb-value-board `nflmodel/ledger.py`; a dated
decision sets both.

KALSHI_UNTIL is None: Kalshi is one of his books, as it has been since Dec 3, 2026, and nothing here
changes anything. Set it to "YYYY-MM-DD" (a US Eastern day) ONLY by his dated decision in
claude/fix-decisions.md: from that day Kalshi is a price he sees, like BetMGM. It is still read, shown
and logged; it is never "his price" for a pick or a sharp flag. Rows already in the logs are not
touched: a row dated before that day keeps Kalshi as one of his books (`mine_mask`), a row dated on or
after it does not. Kalshi reopening to him is a new dated decision: clear this and note the gap in
CONVENTIONS.md."""
from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

KALSHI_UNTIL: str | None = None

SPORTSBOOKS = ("draftkings", "fanduel")
NAMES = {"draftkings": "DraftKings", "fanduel": "FanDuel", "kalshi": "Kalshi"}
ET = ZoneInfo("America/New_York")


def day_of(when=None) -> str:
    """The US Eastern day of `when`: None is now; a "YYYY-MM-DD" day (the prop picks log's `date`, the
    slate's Eastern day) is itself; a time (the sharp log's `fetched_at`, UTC when it names no zone)
    is converted. "" when it can't be read."""
    if when is None:
        return datetime.now(ET).strftime("%Y-%m-%d")
    s = str(when).strip()
    if len(s) == 10:
        return s
    try:
        t = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return ""
    return (t if t.tzinfo else t.replace(tzinfo=timezone.utc)).astimezone(ET).strftime("%Y-%m-%d")


def kalshi_mine(when=None) -> bool:
    """Is Kalshi one of Ryan's books on the day of `when` (today when None)?"""
    if KALSHI_UNTIL is None:
        return True
    d = day_of(when)
    return bool(d) and d < KALSHI_UNTIL


def my_books(when=None) -> tuple:
    """His books' Odds API keys on the day of `when` (today when None)."""
    return SPORTSBOOKS + (("kalshi",) if kalshi_mine(when) else ())


def my_names(when=None) -> tuple:
    """The same as the names the logs and pages use: ("DraftKings", "FanDuel", "Kalshi") today."""
    return tuple(NAMES[b] for b in my_books(when))


def mine_mask(book, when):
    """Which log rows are at one of his books AS OF EACH ROW'S OWN DAY. `book` is the log's book column
    (names, any case), `when` its day or time column. With KALSHI_UNTIL None this is exactly the old
    `book.isin(MY_BOOKS)`."""
    b = book.astype(str).str.lower()
    if KALSHI_UNTIL is None:
        return b.isin(SPORTSBOOKS + ("kalshi",))
    day = when.map(day_of)
    return b.isin(SPORTSBOOKS) | (b.eq("kalshi") & day.ne("") & (day < KALSHI_UNTIL))


def books_text(joiner: str = "or", when=None) -> str:
    """His books in words, for the rule sentences the pages show."""
    return f"DraftKings, FanDuel {joiner} Kalshi" if kalshi_mine(when) else f"DraftKings {joiner} FanDuel"
