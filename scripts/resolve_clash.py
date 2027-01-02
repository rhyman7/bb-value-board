"""Settle a git clash between a board build and the pre-tip loop (fix C4, Dec 4, 2026; rules per
file from fix H19, Dec 14, 2026).

Since the pre-tip loop also writes Past nights snapshots, prop lines, picks and Circa lines, a board
build's `git pull --rebase` can meet a pre-tip commit to the same files. Run this while the rebase is
stopped on the clash; it settles every clashing file and stages it, and the caller then runs
`git rebase --continue`. In a rebase, stage 2 ("ours") is upstream, i.e. the pre-tip loop's commit,
and stage 3 ("theirs") is the build's commit being replayed; stage 1 is the common base.

Each file has one rule (RULES below, first match wins):

- nights   docs/archive/<league>/<date>.json: both copies merged, each game keeping its newer
           snapshot and any grade (archive.merge_nights).
- union    append-only logs (rows are only ever added): every row of both copies, a row both hold
           once, the loop's rows first in the order written, then the build's new rows in the order
           written. Before H19 these took the build's copy, which deleted the rows the loop had just
           appended (Circa: Dec 6, 9 and 12, 2026).
- keyed    logs where a later run replaces a game's rows: for each key, the build's rows, except
           where only the loop changed that key since the base, which keeps the loop's rows. A key
           both changed keeps the build's rows. Replaced rows never come back.
- build    files rebuilt whole from newer inputs (feeds, built JSON): the build's copy.

A file that matches no rule takes the build's copy and is named in the output: give it a rule here
and in CONVENTIONS.md ("A build and the pre-tip loop can clash"). A file the build deleted stays
deleted.

    python scripts/resolve_clash.py           # a board build's rebase (update-nba.yml)
    python scripts/resolve_clash.py --loop    # the pre-tip loop's rebase (pretip.yml; fix H20)

--loop: the loop's commit is the one being replayed, so the sides swap: stage 2 is the build's
(already on main) and stage 3 the loop's. The rules are the same, "the build's copy" included: the
loop's rebuilt files are read again on its next pass, and its log rows are kept.
"""
from __future__ import annotations

import csv
import io
import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from nbamodel.archive import merge_nights  # noqa: E402

# (pattern, rule, key columns for "keyed"). Every file in pretip.yml's FILES is listed.
RULES = [
    (r"^docs/archive/[a-z]+/\d{4}-\d{2}-\d{2}\.json$", "nights", None),
    (r"^docs/lines/circa/[a-z]+_\d{4}-\d{2}\.csv$", "union", None),   # oddsapi/circa_log.py, appends
    (r"^docs/lines/nba_pretip\.csv$", "union", None),                  # nbamodel/pretip.py, appends
    (r"^docs/lines/nba_sharp\.csv$", "union", None),                   # nbamodel/sharp.py, appends
    (r"^docs/lines/nba_props_reads\.csv$", "union", None),             # nbamodel/pretip_props.py, appends
    (r"^docs/lines/nba_soft\.csv$", "union", None),                    # nbamodel/soft.py, appends
    (r"^docs/lines/nba_prop_closes\.csv$", "union", None),             # nbamodel/prop_close.py, appends (loop only)
    (r"^docs/lines/api_usage/[a-z0-9-]+_\d{4}-\d{2}\.csv$", "union", None),  # oddsapi/client.py credit log, appends (B7)
    (r"^docs/lines/nba_prop_picks\.csv$", "keyed", ("date", "game_id")),   # proppicks.log replaces a game's picks
    (r"^docs/lines/nba_(prop|sharp)_results\.csv$", "build", None),        # nbamodel/gradelog.py, written by the build only (F34)
    (r"^docs/players/[a-z]+_log\.csv$", "keyed", ("game_id",)),            # players.log replaces a game's rows
    (r"^docs/nba/sharp\.json$", "build", None),
    (r"^docs/nba/prop_picks\.json$", "build", None),
    (r"^docs/nba/props_coverage\.json$", "build", None),
    (r"^docs/feed/nba\.json$", "build", None),
]


def rule_for(path: str):
    for pat, rule, key in RULES:
        if re.match(pat, path):
            return rule, key
    return None, None


def git(*a, check=True):
    return subprocess.run(["git", *a], cwd=ROOT, check=check, capture_output=True, text=True).stdout


def stage(path: str, n: int):
    """A file's copy at merge stage n (1 = base, 2 = upstream in a rebase, 3 = the commit replayed), or None."""
    r = subprocess.run(["git", "show", f":{n}:{path}"], cwd=ROOT, capture_output=True)
    # bytes, decoded without newline translation: the Circa logs end lines with \r\n (H19b)
    return r.stdout.decode("utf-8") if r.returncode == 0 else None


# ---- CSV merges ---------------------------------------------------------------------------------

def _read(text):
    """(header, rows as lists) of a CSV text; an empty or missing copy is ([], [])."""
    if not text or not text.strip():
        return [], []
    rd = list(csv.reader(io.StringIO(text, newline="")))
    return rd[0], [r for r in rd[1:] if r]


def _header(*heads):
    """The build's columns first (it is the newer code), then any column only another copy has."""
    out = []
    for h in heads:
        out += [c for c in h if c not in out]
    return out


def _align(head, rows, cols):
    ix = {c: i for i, c in enumerate(head)}
    return [tuple(r[ix[c]] if c in ix and ix[c] < len(r) else "" for c in cols) for r in rows]


def _eol(*texts) -> str:
    """The copy's own line ending (the build's first): \r\n for csv.writer logs (Circa), else \n."""
    for t in texts:
        if t:
            first = t.split("\n", 1)[0]
            return "\r\n" if first.endswith("\r") else "\n"
    return "\n"


def _write(cols, rows, eol="\n") -> str:
    buf = io.StringIO(newline="")
    w = csv.writer(buf, lineterminator=eol)
    w.writerow(cols)
    w.writerows(rows)
    return buf.getvalue()


def merge_union(loop: str | None, build: str | None) -> str:
    """Every row of both copies: the loop's rows as written, then the build's rows the loop doesn't
    have, as written. A row both copies hold (the shared base, or the same read) appears once; a row
    one copy itself holds twice stays twice (counted as a multiset)."""
    hl, rl = _read(loop)
    hb, rb = _read(build)
    cols = _header(hb, hl)
    out = _align(hl, rl, cols)
    have = Counter(out)
    for r in _align(hb, rb, cols):
        if have[r]:
            have[r] -= 1
        else:
            out.append(r)
    return _write(cols, out, _eol(build, loop))


def merge_keyed(base: str | None, loop: str | None, build: str | None, key) -> str:
    """Per key: the build's rows, unless only the loop changed that key since the base."""
    h0, r0 = _read(base)
    hl, rl = _read(loop)
    hb, rb = _read(build)
    cols = _header(hb, hl, h0)
    ki = [cols.index(k) for k in key]

    def groups(head, rows):
        g = {}
        for r in _align(head, rows, cols):
            g.setdefault(tuple(r[i] for i in ki), []).append(r)
        return g

    g0, gl, gb = groups(h0, r0), groups(hl, rl), groups(hb, rb)
    norm = lambda g, k: sorted(g.get(k, []))  # noqa: E731
    take_loop = {k for k in set(gl) | set(g0)
                 if norm(gl, k) != norm(g0, k) and norm(gb, k) == norm(g0, k)}
    out, done = [], set()
    for k, rows in gb.items():                     # the build's order
        if k in take_loop:
            out += gl.get(k, [])
            done.add(k)
        else:
            out += rows
    for k in gl:                                   # keys only the loop added
        if k in take_loop and k not in done:
            out += gl[k]
    return _write(cols, out, _eol(build, loop, base))


# ---- main ---------------------------------------------------------------------------------------

def settle(path: str, base, loop, build) -> tuple[str | None, str]:
    """(text to write or None for the build's copy/deletion, what was done)."""
    rule, key = rule_for(path)
    if build is None:
        return None, "removed in the build's commit"
    if rule == "nights" and loop:
        return json.dumps(merge_nights(json.loads(loop), json.loads(build)), indent=1, allow_nan=False), \
            "merged, newer snapshot per game"
    if rule == "union":
        return merge_union(loop, build), "append-only: rows of both copies kept"
    if rule == "keyed":
        return merge_keyed(base, loop, build, key), f"per {'/'.join(key)}: the build's rows, the loop's where only it changed"
    if rule is None:
        return None, "the build's copy (NO RULE for this file: add one in scripts/resolve_clash.py)"
    return None, "the build's copy"


def main(argv=None) -> int:
    in_loop = "--loop" in (sys.argv[1:] if argv is None else argv)
    s_loop, s_build, side = (3, 2, "--ours") if in_loop else (2, 3, "--theirs")
    clashes = [p for p in git("diff", "--name-only", "--diff-filter=U").splitlines() if p]
    if not clashes:
        print("resolve_clash: nothing to settle")
        return 0
    for p in clashes:
        base, loop, build = stage(p, 1), stage(p, s_loop), stage(p, s_build)
        text, what = settle(p, base, loop, build)
        if build is None:
            git("rm", "-q", "--", p, check=False)
        elif text is None:
            git("checkout", side, "--", p)
            git("add", p)
        else:
            (ROOT / p).write_bytes(text.encode("utf-8"))
            git("add", p)
        print(f"resolve_clash: {p}: {what}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
