"""What's live, reach check (basketball): does each listed setting actually change what the boards show?

    python scripts/whats_live_reach.py --static            # quick: every row has a flip, every flip applies
    python scripts/whats_live_reach.py                     # every row: rebuild with it flipped (a few minutes a row)
    python scripts/whats_live_reach.py --rows a,b          # just these rows

Why (Dec 3, 2026 model review, fix A4): `whats_live.py --check` only confirms each setting can be
found, which is how a football setting stayed off the board for two weeks unnoticed. This check
applies each row's `flip` in data/whats_live.json, rebuilds the board from the same inputs, and
fails if nothing the board writes under docs/ changed. Same file as rhyman7/fb-value-board's, except
the boards and how their inputs are held still.

- `flip.edits`: text replacements, each `find` must occur exactly once in its file (`to` replaces it);
  `json_del` / `json_set` edit a key of a JSON file, `json_del_match` removes every key under a path
  that contains `contains`; `flip.delete` removes a file. `flip.note` says when the flip is not
  exactly the row's "off".
- `flip.boards`: `nba` (python -m nbamodel.pipeline) and/or `cbb` (python -m cbbmodel.pipeline).
  These builds have no offline mode, so the first build of each board records every download
  (scripts/reach_net.py) and every later build, the baseline included, replays them: same inputs.
  ODDS_API_KEY is removed and any Odds API request raises: no credits are used.
- `flip.fresh`: saved files the offline build would otherwise reuse (a cache built from inputs the
  setting reads). The row gets its own baseline: both builds run with these files deleted, so both
  rebuild them.
- `flip.quiet`: why the setting can do nothing in some weeks (it acts only on players listed
  Questionable, say). If nothing changes, the row is reported QUIET: not passed, and not a failure
  of the run. It is REACHES in a week when it acts.
- `flip.skip`: a reason the row cannot be flipped. Reported, never passed.
- A `waiting` row is switched off, so its flip turns it ON.

Needs a clean git tree (it restores docs/ and data/ with git between builds). Runs in the
"What's live reach" Action, never in the board builds: a failing row must not stop a board.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIST = ROOT / "data" / "whats_live.json"
PY = sys.executable

# Each board: the module that builds it, run through scripts/reach_net.py (record, then replay).
BOARDS = {"nba": "nbamodel.pipeline", "cbb": "cbbmodel.pipeline"}
NET = Path(tempfile.gettempdir()) / "bb-reach-net"
# Clock times the build stamps (generated, built, frozen_at, ...): blanked before comparing, so two
# builds of the same inputs match. Dates alone are kept.
CLOCK = re.compile(rb"\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z| UTC|[+-]\d{2}:?\d{2})?")


# ---------------------------------------------------------------- the flip itself

def _jpath(obj, path):
    for k in path[:-1]:
        obj = obj[k]
    return obj


def apply_flip(flip: dict, root: Path = ROOT) -> list[str]:
    """Apply a row's flip to the files under root. Returns problems (and applies nothing) if any edit
    would not apply exactly as written."""
    bad, plan = [], []
    for ed in flip.get("edits", []):
        f = root / ed["file"]
        if not f.is_file():
            bad.append(f"{ed['file']} not found")
            continue
        text = f.read_text()
        if "find" in ed:
            n = text.count(ed["find"])
            if n != 1:
                bad.append(f"{ed['file']}: the text to flip occurs {n} times, not once: {ed['find']!r}")
                continue
            plan.append((f, text.replace(ed["find"], ed["to"])))
        else:
            data = json.loads(text)
            path = ed.get("json_del") or ed.get("json_set") or ed.get("json_del_match")
            try:
                parent = _jpath(data, path)
                if "json_del_match" in ed:               # every key under path containing the text
                    sub = parent[path[-1]]
                    gone = [k for k in sub if ed["contains"] in k]
                    if not gone:
                        raise KeyError(ed["contains"])
                    for k in gone:
                        del sub[k]
                elif "json_del" in ed:
                    del parent[path[-1]]
                else:
                    if path[-1] not in parent:
                        raise KeyError(path[-1])
                    parent[path[-1]] = ed["value"]
            except (KeyError, IndexError, TypeError):
                bad.append(f"{ed['file']}: key {path} not found")
                continue
            plan.append((f, json.dumps(data, indent=1) + "\n"))
    for d in flip.get("delete", []):
        if not (root / d).is_file():
            bad.append(f"{d} not found (the flip deletes it)")
        else:
            plan.append((root / d, None))
    if bad:
        return bad
    for f, body in plan:
        f.unlink() if body is None else f.write_text(body)
    return []


def rows(data: dict) -> list[dict]:
    return [dict(e, _sec=sec) for sec in ("applied", "waiting", "fitted") for e in data.get(sec, [])]


def static_problems(data: dict) -> list[str]:
    """No build: every row has a flip or a skip reason, names its boards, and its edits would apply."""
    out = []
    for e in rows(data):
        fl = e.get("flip")
        if not fl:
            out.append(f"{e['id']}: no \"flip\" (how the reach check switches it); add one, or \"flip\": {{\"skip\": reason}}")
            continue
        if "skip" in fl:
            continue
        out += [f"{e['id']}: flip.fresh names {f}, which doesn't exist (a new season's file?)"
                for f in fl.get("fresh", []) if not (ROOT / f).is_file()]
        if not set(fl.get("boards", [])) <= set(BOARDS) or not fl.get("boards"):
            out.append(f"{e['id']}: flip.boards must name nba and/or cbb")
        import shutil
        with tempfile.TemporaryDirectory() as tmp:          # dry run on copies of the files it touches
            t = Path(tmp)
            for p in [x["file"] for x in fl.get("edits", [])] + fl.get("delete", []):
                if (ROOT / p).is_file():
                    (t / p).parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy(ROOT / p, t / p)
            out += [f"{e['id']}: {b}" for b in apply_flip(fl, t)]
    return out


# ---------------------------------------------------------------- builds

def _git(*a) -> str:
    return subprocess.run(["git", *a], cwd=ROOT, check=True, capture_output=True, text=True).stdout


def restore() -> None:
    """Back to the committed tree: undo the flip and everything the build wrote. Ignored files
    (data/cache/) stay."""
    _git("checkout", "--", ".")
    _git("clean", "-fdq")


def fingerprint() -> dict[str, str]:
    """A hash of every JSON/JS file under docs/, with clock times blanked."""
    return {f.relative_to(ROOT).as_posix(): hashlib.sha1(CLOCK.sub(b"<t>", f.read_bytes())).hexdigest()
            for f in sorted((ROOT / "docs").rglob("*")) if f.suffix in (".json", ".js") and f.is_file()}


def build(boards: list[str], mode: str = "replay") -> tuple[dict[str, str], str]:
    env = {k: v for k, v in os.environ.items() if k != "ODDS_API_KEY"}
    for b in boards:
        code = (f"import sys; sys.path.insert(0, 'scripts'); import reach_net; "
                f"reach_net.run({mode!r}, {str(NET / b)!r}, {BOARDS[b]!r})")
        r = subprocess.run([PY, "-c", code], cwd=ROOT, capture_output=True, text=True, env=env)
        if r.returncode:
            return {}, f"{BOARDS[b]} failed:\n{(r.stdout + r.stderr)[-1500:]}"
    return fingerprint(), ""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--static", action="store_true", help="only check the flips apply; no builds")
    ap.add_argument("--rows", help="comma-separated row ids")
    ap.add_argument("--shard", help="i/n: run the i-th of n slices of the rows (rows grouped by board)")
    ap.add_argument("--board", help="only rows that rebuild this board")
    a = ap.parse_args()
    data = json.loads(LIST.read_text())
    bad = static_problems(data)
    if a.static:
        for b in bad:
            print("PROBLEM  " + b)
        print(f"{len(bad)} problem(s)" if bad else f"Reach (static): every row has a flip that applies ({len(rows(data))} rows).")
        return 1 if bad else 0
    if bad:
        for b in bad:
            print("PROBLEM  " + b)
        return 1
    if _git("status", "--porcelain").strip():
        print("The git tree has changes. Commit or stash them first: this check restores docs/ and data/ with git between builds.")
        return 2

    todo = rows(data)
    if a.rows:
        want = set(a.rows.split(","))
        todo = [e for e in todo if e["id"] in want]
    if a.board:
        todo = [e for e in todo if a.board in e["flip"].get("boards", [])]
    if a.shard:                                         # consecutive slices of the rows sorted by board, so
        i, n = (int(x) for x in a.shard.split("/"))     # a slice mostly needs one baseline build
        todo = sorted(todo, key=lambda e: (e["flip"].get("boards", ["~"]), e["id"]))
        k = -(-len(todo) // n)
        todo = todo[(i - 1) * k:i * k]
    results, base = [], {}
    for e in todo:
        fl = e["flip"]
        if "skip" in fl:
            results.append((e["id"], "SKIPPED", fl["skip"]))
            continue
        boards = fl["boards"]
        fresh = fl.get("fresh", [])

        # the unflipped build, once per board per run. Fix H26 (review finding bb F-16): rows with flip.fresh
        # skipped this, so a fresh row that came first replayed inputs that had never been recorded
        for b in boards:
            if b not in base:
                t = time.time()
                shutil.rmtree(NET / b, ignore_errors=True)
                _, err = build([b], "record")           # reads the live sources once
                restore()
                if not err:
                    fp, err = build([b])                # the baseline, on the recorded inputs
                    restore()
                if err:
                    print(f"BASELINE {b} build failed: {err}")
                    return 1
                base[b] = fp
                print(f"  baseline {b}: {len(fp)} files, {time.time() - t:.0f} s", flush=True)

        def clear():
            for p in fresh:
                (ROOT / p).unlink(missing_ok=True)
        if fresh:                                       # this row's own baseline, its caches rebuilt
            t = time.time()
            clear()
            ref, err = build(boards)
            restore()
            if err:
                results.append((e["id"], "FAILED", f"the baseline with {', '.join(fresh)} rebuilt broke: {err}"))
                continue
            print(f"  baseline {e['id']} (caches rebuilt): {time.time() - t:.0f} s", flush=True)
        t = time.time()
        apply_flip(fl)
        clear()
        fp, err = build(boards)
        restore()
        if err:
            results.append((e["id"], "FAILED", f"the build with it flipped broke: {err}"))
        else:
            ref = ref if fresh else {k: v for b in boards for k, v in base[b].items()}
            moved = sorted(k for k in set(ref) | set(fp) if ref.get(k) != fp.get(k))
            if moved:
                results.append((e["id"], "REACHES", f"{len(moved)} files change: {', '.join(moved[:4])}{' ...' if len(moved) > 4 else ''}"))
            elif fl.get("quiet"):
                results.append((e["id"], "QUIET", f"nothing changes this week; {fl['quiet']}"))
            else:
                results.append((e["id"], "FAILED", "flipping it changes nothing the board writes under docs/"))
        print(f"  {results[-1][0]}: {results[-1][1]} ({time.time() - t:.0f} s)", flush=True)

    print()
    for rid, verdict, why in results:
        print(f"{verdict:8} {rid}: {why}")
    failed = [r for r in results if r[1] == "FAILED"]
    print(f"\n{sum(r[1] == 'REACHES' for r in results)} reach the board, {len(failed)} failed, "
          f"{sum(r[1] == 'QUIET' for r in results)} quiet this week, "
          f"{sum(r[1] == 'SKIPPED' for r in results)} skipped (quiet and skipped are listed above, not passed).")
    out = os.environ.get("GITHUB_STEP_SUMMARY")
    if out:
        with open(out, "a") as f:
            f.write("| Row | Result | Detail |\n|---|---|---|\n")
            f.writelines(f"| {r} | {v} | {w.splitlines()[0][:200]} |\n" for r, v, w in results)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
