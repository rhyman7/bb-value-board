"""Records integrity check (review item N9, Dec 23, 2026). The same file in rhyman7/fb-value-board,
bb-value-board, prop-ladder, nfl and cfb (the last three from Outstanding tracker F34, Jan 2, 2027); what
each repo checks is in its scripts/records_rules.py.

Every board build runs it right before it pushes, comparing the commit it is about to push with main:

    python scripts/records_check.py                      # HEAD against origin/main
    python scripts/records_check.py --base A --head B    # any two commits

Three kinds of check:

1. Rewrites. A record row that is on main must still be there, with the same values. Fails on a row
   changed or deleted, a column dropped or a file removed. Adding rows, or a new column, is fine, and so is the same
   number written another way (99 and 99.0). Some logs replace a game's rows until it starts; those are
   held to this only once the game has started. An approved one-time correction passes when the same
   commit adds its done-marker, data/corrections/<name>.json:
       {"files": ["data/ledger_results.csv"], "decision": "fix B2, Ryan, Dec 4, 2026", "date": "2026-12-04"}
   It covers only the files it names, only in the commit that adds it.
2. Consistency. No duplicate ids, every result has a pick, units match the price, and W/L/P matches the
   score. A problem the commit adds fails. One already on main is reported as a warning and never stops
   a build, so an old bad row can't freeze a board.
3. Flags (F34). A record that is right but incomplete, such as a graded bet with no closing price. Each new
   one is a warning in the run and never stops a push; the Watchdog sends it to the phone (flags_between).

Exit code 1 means: don't push. Standard library and git only.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import fnmatch
import io
import json
import subprocess
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
MARKERS = "data/corrections/*.json"
SHOW = 5                                    # examples printed per problem
csv.field_size_limit(10 ** 9)


# ---- reading a commit ---------------------------------------------------------------------------

class Tree:
    """The files of one commit, read through git (never the working copy)."""

    def __init__(self, ref: str, root: Path = ROOT):
        self.ref, self.root = ref, root
        self._text: dict = {}
        self._names: list | None = None

    def text(self, path: str) -> str | None:
        if path not in self._text:
            r = subprocess.run(["git", "show", f"{self.ref}:{path}"], cwd=self.root, capture_output=True)
            self._text[path] = r.stdout.decode("utf-8") if r.returncode == 0 else None
        return self._text[path]

    def rows(self, path: str) -> list[dict]:
        t = self.text(path)
        return list(csv.DictReader(io.StringIO(t, newline=""))) if t else []

    def json(self, path: str):
        t = self.text(path)
        return json.loads(t) if t else None

    def match(self, pattern: str) -> list[str]:
        if self._names is None:
            r = subprocess.run(["git", "ls-tree", "-r", "--name-only", self.ref], cwd=self.root, capture_output=True, text=True, check=True)
            self._names = r.stdout.splitlines()
        return [n for n in self._names if fnmatch.fnmatchcase(n, pattern)]


def changed(base: str, head: str, root: Path = ROOT) -> dict[str, str]:
    """path -> A, M or D."""
    r = subprocess.run(["git", "diff", "--no-renames", "--name-status", base, head], cwd=root, capture_output=True, text=True, check=True)
    return {p: s[0] for s, p in (x.split("\t", 1) for x in r.stdout.splitlines())}


# ---- rewrites -----------------------------------------------------------------------------------

def _num(v: str) -> str:
    """The same number written two ways reads the same; anything else is compared as text."""
    if v and (v[0].isdigit() or v[0] in "+-."):
        try:
            return repr(float(v))
        except ValueError:
            pass
    return v


def _table(text: str) -> tuple[list[str], list[list[str]]]:
    rows = [r for r in csv.reader(io.StringIO(text, newline="")) if r]
    return (rows[0], rows[1:]) if rows else ([], [])


def csv_rewrites(old: str, new: str, frozen=None) -> list[str]:
    """What `new` changed or lost of the rows in `old`. frozen(row dict) -> bool limits it to rows that
    may no longer change."""
    if new.startswith(old) and (not old or old.endswith("\n")):
        return []                                               # only added to
    ho, ro = _table(old)
    hn, rn = _table(new)
    gone = [c for c in ho if c not in hn]
    if gone:
        return [f"column removed: {', '.join(gone)}"]
    if frozen:
        ro = [r for r in ro if frozen(dict(zip(ho, r)))]
    ix = [hn.index(c) for c in ho]
    key = lambda r, order: tuple(_num(r[i]) if i < len(r) else "" for i in order)
    have = Counter(key(r, ix) for r in rn)
    out = []
    for r in ro:
        k = key(r, range(len(ho)))
        if have[k] > 0:
            have[k] -= 1                                        # two identical rows need two matches
        else:
            out.append(f"row changed or deleted: {', '.join(x for x in r[:6] if x)[:200]}")
    return out


def by_path(rule):
    """Marks a JSON rule that also needs the file's path (a daily file whose date is only in its name):
    rule(doc, now, path)."""
    rule.by_path = True
    return rule


def json_rewrites(old: dict, new: dict, frozen) -> list[str]:
    """frozen(doc) -> {name: value}, the parts of a JSON record that may no longer change."""
    a, b = frozen(old), frozen(new)
    return [f"{'deleted' if k not in b else 'changed'}: {k}" for k, v in a.items() if k not in b or b[k] != v]


def corrected(base: Tree, head: Tree, diff: dict) -> dict[str, str]:
    """path -> the correction marker, added by this commit, that names it."""
    out = {}
    for p, s in diff.items():
        if s == "A" and fnmatch.fnmatchcase(p, MARKERS):
            m = head.json(p)
            if not isinstance(m, dict) or not m.get("files") or not m.get("decision"):
                raise SystemExit(f"{p}: a correction marker needs \"files\" and \"decision\"")
            out.update({f: p for f in m["files"]})
    return out


def rewrites(base: Tree, head: Tree, diff: dict, records: list, now: dt.datetime) -> tuple[list[str], list[str]]:
    """(problems, notes). records: (glob, kind, rule); the first glob that matches decides."""
    bad, notes = [], []
    ok = corrected(base, head, diff)
    for path, status in sorted(diff.items()):
        rule = next((r for r in records if fnmatch.fnmatchcase(path, r[0])), None)
        if rule is None or status == "A":
            continue
        _, kind, frozen = rule
        if status == "D":
            found = ["file deleted"]
        elif kind == "csv":
            found = csv_rewrites(base.text(path), head.text(path), frozen and (lambda r: frozen(r, now)))
        else:
            found = json_rewrites(base.json(path), head.json(path), lambda d: frozen(d, now, path) if getattr(frozen, "by_path", False) else frozen(d, now))
        if found and path in ok:
            notes.append(f"{path}: {len(found)} approved change(s), {ok[path]}")
        elif found:
            bad.append(f"{path}: {len(found)} problem(s)\n" + "\n".join(f"    {x}" for x in found[:SHOW]))
    return bad, notes


# ---- running it ---------------------------------------------------------------------------------

def run(base_ref: str, head_ref: str, rules, root: Path = ROOT, now: dt.datetime | None = None) -> tuple[list[str], list[str]]:
    """(problems that must stop the push, notes)."""
    now = now or dt.datetime.now(dt.timezone.utc)
    base, head = Tree(base_ref, root), Tree(head_ref, root)
    bad, notes = rewrites(base, head, changed(base_ref, head_ref, root), rules.RECORDS, now)
    for name, check in rules.CHECKS:
        found = _try(check, head)
        if not found:
            continue
        old = set(_try(check, base))
        new = [x for x in found if x not in old]
        if new:
            bad.append(f"{name}: {len(new)} new problem(s)\n" + "\n".join(f"    {x}" for x in new[:SHOW]))
        if len(found) > len(new):
            known = [x for x in found if x in old]
            notes.append(f"{name}: {len(known)} problem(s) already on main, e.g. {known[0]}")
    for name, flag in getattr(rules, "FLAGS", []):
        found = _try_flag(flag, head)
        if found:
            old = {x for _, x in _try_flag(flag, base)}
            notes += [f"{name}: {x}" for _, x in found if x not in old]
    return bad, notes


def flags_between(rules, since: dt.datetime, until: dt.datetime, tree: Tree | None = None) -> list[str]:
    """The flags whose time falls in (since, until], for the Watchdog. A flag is (time graded, text); a time
    with no zone is UTC."""
    out = []
    for name, flag in getattr(rules, "FLAGS", []):
        for at, text in flag(tree or Tree("HEAD")):
            t = dt.datetime.fromisoformat(at)
            if since < (t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)) <= until:
                out.append(f"{name}: {text}")
    return out


def _try_flag(flag, tree: Tree) -> list[tuple[str, str]]:
    try:
        return flag(tree)
    except Exception as e:                                                       # noqa: BLE001
        return [("", f"could not be read: {type(e).__name__}: {str(e)[:150]}")]


def _try(check, tree: Tree) -> list[str]:
    """A check that can't read a file reports that as a problem, so one that already failed on main
    warns instead of stopping every build."""
    try:
        return check(tree)
    except Exception as e:                                                       # noqa: BLE001
        return [f"the check could not run: {type(e).__name__}: {str(e)[:150]}"]


def main() -> int:
    a = argparse.ArgumentParser()
    a.add_argument("--base", default="origin/main")
    a.add_argument("--head", default="HEAD")
    a = a.parse_args()
    import records_rules as rules
    bad, notes = run(a.base, a.head, rules)
    for n in notes:
        print(f"::warning title=Records check::{n}")
    if bad:
        print("::error title=Records check::this commit rewrites or breaks a record, so it is not pushed")
        print("\n".join(bad))
        print("Records are append-only. An approved correction adds data/corrections/<name>.json in the same commit (CONVENTIONS.md, \"The records check\").")
        return 1
    print(f"records check: OK ({len(rules.RECORDS)} record patterns, {len(rules.CHECKS)} consistency checks)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
