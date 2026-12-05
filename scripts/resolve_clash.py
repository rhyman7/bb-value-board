"""Settle a git clash between a board build and the pre-tip loop (fix C4, Dec 4, 2026).

Since the pre-tip loop also writes Past nights snapshots, prop lines and picks, a board build's
`git pull --rebase` can meet a pre-tip commit to the same files. Run this while the rebase is
stopped on the clash; it settles every clashing file and stages it, and the caller then runs
`git rebase --continue`:

- a Past nights file (docs/archive/<league>/<date>.json): both copies merged, each game keeping its
  newer snapshot and any grade (archive.merge_nights);
- docs/lines/nba_prop_closes.csv (fix B6) is written by the loop only, so a build never clashes on it;
- anything else: the build's copy (in a rebase, the commit being replayed is "theirs"), since the
  build has just rewritten it whole from newer inputs.

    python scripts/resolve_clash.py
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from nbamodel.archive import merge_nights  # noqa: E402

NIGHT = re.compile(r"^docs/archive/[a-z]+/\d{4}-\d{2}-\d{2}\.json$")


def git(*a, check=True):
    return subprocess.run(["git", *a], cwd=ROOT, check=check, capture_output=True, text=True).stdout


def stage(path: str, n: int):
    """A file's copy at merge stage n (2 = upstream in a rebase, 3 = the commit replayed), or None."""
    r = subprocess.run(["git", "show", f":{n}:{path}"], cwd=ROOT, capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else None


def main() -> int:
    clashes = [p for p in git("diff", "--name-only", "--diff-filter=U").splitlines() if p]
    if not clashes:
        print("resolve_clash: nothing to settle")
        return 0
    for p in clashes:
        a, b = stage(p, 2), stage(p, 3)
        if NIGHT.match(p) and a and b:
            (ROOT / p).write_text(json.dumps(merge_nights(json.loads(a), json.loads(b)), indent=1, allow_nan=False))
            git("add", p)
            print(f"resolve_clash: {p}: merged, newer snapshot per game")
        elif b is not None:
            git("checkout", "--theirs", "--", p)
            git("add", p)
            print(f"resolve_clash: {p}: the build's copy")
        else:
            git("rm", "-q", "--", p, check=False)
            print(f"resolve_clash: {p}: removed in the build's commit")
    return 0


if __name__ == "__main__":
    sys.exit(main())
