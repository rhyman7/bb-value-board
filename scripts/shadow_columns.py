"""Shadow columns (basketball): each provisional change's board number with it switched (fix D1, Dec 4, 2026).

    python scripts/shadow_columns.py run --board nba --out /tmp/sc               # one board
    python scripts/shadow_columns.py merge --parts /tmp/sc --log ../shadow-log   # into the weekly files
    python scripts/shadow_columns.py extract nba OUT.json                          # (internal) read the built board

The same as rhyman7/fb-value-board's scripts/shadow_columns.py (read its docstring and CONVENTIONS.md
"Shadow columns"), with the basketball boards:
  <row id>   the board rebuilt with that row's `flip` applied: OFF for a live row, ON for a row with
             "status": "waiting"
  all_off    every live row's flip at once
The builds have no offline mode, so as in the reach check the first build records every download
(scripts/reach_net.py) and every later build, the baseline included, replays it: same inputs, and
the Odds API is never called (no credits).

What is logged, only for games not yet tipped (a game's last row is its pre-tip number):
  game    the model's own margin and total, the board's margin and total (projection,
          projection_total), win chance, the market line (live only), tip
  player  projected minutes, points, rebounds, assists and threes (NBA and college)
  prop    NBA: the model's chance over (p_over) at each player's main line, from his projection and
          the fitted spreads (nbamodel/propprob.py). The shadow's builds have no Odds API key, so the
          lines are the published board's (docs/feed/nba.json as committed), priced at the rebuilt
          projections. Tonight's prop picks need live prices and are not rebuilt; a pick's chance
          blends the model's with the market's (weight in docs/nba/prop_dist.json), so the recheck
          can redo it from p_over.
The college board has no player prop lines, so its props are the projections alone.

Storage: the shadow-log branch, <league>/<year>_w<WW>.csv.gz by ISO week of the run (basketball
has no board week), plus runs.csv and runs_columns.csv. Read it with scripts/shadow_read.py.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import gzip
import hashlib
import io
import json
import math
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import whats_live_reach as R  # noqa: E402  (apply_flip, restore, BOARDS, rows, ROOT)

ROOT = R.ROOT
PY = sys.executable
LEAGUE_DOCS = {"nba": "feed/nba.json", "cbb": "feed/cbb.json"}
FIELDS = ["built", "col", "kind", "key", "qty", "value"]
ROUND = 4


# ---------------------------------------------------------------- reading a built board

def _r(x):
    if x is None:
        return None
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return round(x, ROUND) if math.isfinite(x) else None


def _ko(s) -> float | None:
    if not s:
        return None
    try:
        return dt.datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def extract(league: str, now: float | None = None) -> dict[str, float]:
    """Every logged number of the board as built now under docs/: {"kind|key|qty": value}.
    Imports the model code, so run it in a fresh process after a flip (the flip edits the code)."""
    import numpy as np
    from nbamodel import propprob

    now = time.time() if now is None else now
    docs = ROOT / "docs"
    feed = json.loads((docs / LEAGUE_DOCS[league]).read_text())
    out: dict[str, float] = {}

    def put(kind, key, qty, v):
        v = _r(v)
        if v is not None:
            out[f"{kind}|{key}|{qty}"] = v

    upcoming = set()
    for g in feed.get("games", []):
        tip = _ko(g.get("tip"))
        if tip is None or tip <= now:
            continue
        gid = str(g["id"])
        upcoming.add(gid)
        put("game", gid, "kickoff", tip)
        for q in ("margin", "total", "projection", "projection_total", "win_prob", "mkt_spread", "mkt_total", "arena_assists"):
            put("game", gid, q, g.get(q))

    STATS = ("minutes", "points", "rebounds", "assists", "threes")
    if league == "nba":
        sides = {str(g["id"]): g.get("players") or {} for g in feed.get("games", [])}
    else:
        pf = docs / "feed" / "cbb_players.json"
        sides = {str(gid): v for gid, v in (json.loads(pf.read_text()).get("games") or {}).items()} if pf.is_file() else {}
    for gid, sd in sides.items():
        if gid not in upcoming:
            continue
        for side in ("home", "away"):
            for p in sd.get(side) or []:
                for st in STATS:
                    put("player", f"{gid}|{p.get('id')}", st, p.get(st))

    # NBA props: the shadow's builds have no Odds API key, so the lines are the published board's
    # (docs/feed/nba.json as committed by the board build), priced at this build's projections
    if league == "nba":
        k = propprob.load()
        proj = {(gid, str(p.get("id"))): p for gid, sd in sides.items() for side in ("home", "away")
                for p in (sd.get(side) or [])}
        try:
            pub = json.loads(subprocess.run(["git", "show", "HEAD:docs/feed/nba.json"], cwd=ROOT, check=True,
                                            capture_output=True, text=True).stdout)
        except (subprocess.CalledProcessError, json.JSONDecodeError):
            pub = {}
        for g in pub.get("games", []):
            gid = str(g["id"])
            if gid not in upcoming:
                continue
            for side in ("home", "away"):
                for p in (g.get("players") or {}).get(side) or []:
                    me = proj.get((gid, str(p.get("id"))))
                    for st, pr in (p.get("props") or {}).items():
                        if me is None or st not in k or pr.get("line") is None or me.get(st) is None:
                            continue
                        over, _u, _push = propprob.chances(np.array([float(me[st])]), np.array([float(pr["line"])]), k[st])
                        put("prop", f"{gid}|{p.get('id')}|{st}|{float(pr['line']):g}|main", "p_over", over[0])
    return out


def board_week(league: str) -> tuple[int, int]:
    y, w, _ = dt.datetime.now(dt.timezone.utc).isocalendar()
    return int(y), int(w)


# ---------------------------------------------------------------- columns

def _off(e: dict, board: str) -> dict:
    """How a row is switched for its own column and for all_off: `shadow.off` where the row has one
    (the flip doesn't give the true off: role-change-spread's flip empties rolechange.APPLIED, which
    only steers refits, so the board's numbers don't move), else its reach-check `flip`."""
    so = (e.get("shadow") or {}).get("off")
    if not so:
        return {"flips": [e["flip"]], "copy": {}}
    return {"flips": [so], "copy": so.get("copy", {}) if board in so.get("copy_boards", [board]) else {}}


def columns(data: dict, board: str, pff: bool) -> tuple[list[dict], list[str]]:
    """The columns this board gets: [{col, flips, copy, dir}], plus notes on rows left out."""
    cols, notes, alloff = [], [], {"flips": [], "copy": {}}
    for e in R.rows(data):
        fl = e.get("flip") or {}
        if "skip" in fl:
            notes.append(f"{e['id']}: no column ({fl['skip']})")
            continue
        if board not in fl.get("boards", []):
            continue
        if "pff" in fl.get("needs", []) and not pff:
            notes.append(f"{e['id']}: skipped, needs the private PFF data")
            continue
        waiting = e.get("status") == "waiting"
        how = {"flips": [fl], "copy": {}} if waiting else _off(e, board)
        cols.append({"col": e["id"], **how, "dir": "on" if waiting else "off"})
        if not waiting:
            alloff["flips"] += how["flips"]
            alloff["copy"].update(how["copy"])
        for v in (e.get("shadow") or {}).get("variants", []):
            if board not in v.get("boards", fl.get("boards", [])):
                continue
            cols.append({"col": f"{e['id']}@{v['name']}", "flips": [fl] if v.get("flip") else [],
                         "copy": v.get("copy", {}), "dir": v["name"]})
    cols.append({"col": "all_off", **alloff, "dir": "off"})
    return cols, notes


def _build(board: str, fresh: list[str], mode: str = "replay") -> str:
    for p in fresh:
        (ROOT / p).unlink(missing_ok=True)
    _fp, err = R.build([board], mode)
    return err


def _extract_sub(board: str, now: float) -> tuple[dict, str]:
    tmp = Path(os.environ.get("RUNNER_TEMP", "/tmp")) / f"shadow-extract-{os.getpid()}.json"
    r = subprocess.run([PY, str(Path(__file__).resolve()), "extract", board, str(tmp), "--now", str(now)],
                       cwd=ROOT, capture_output=True, text=True)
    if r.returncode:
        return {}, (r.stdout + r.stderr)[-1500:]
    d = json.loads(tmp.read_text())
    tmp.unlink(missing_ok=True)
    return d, ""


def _apply(col: dict, log_dir: Path | None) -> list[str]:
    bad = []
    for dest, src in col["copy"].items():          # copies first: their stamp is checked on the board's file
        s = (log_dir / src) if log_dir else None
        if s is None or not s.is_file():
            bad.append(f"{src} not on the shadow-log branch (run the Shadow columns Action with params on)")
            continue
        based = json.loads(s.read_text()).get("meta", {}).get("shadow", {}).get("based_on")
        if based and based != hashlib.sha1((ROOT / dest).read_bytes()).hexdigest():
            bad.append(f"{src} was made from an older {dest}; rerun the Shadow columns Action with params on")
            continue
        shutil.copy(s, ROOT / dest)
    if bad:
        return bad
    for fl in col["flips"]:                         # then the flips (one may edit a copied file too)
        bad += R.apply_flip({k: v for k, v in fl.items() if k in ("edits", "delete")})
    return bad


def run(board: str, shard: str | None, out: Path, log_dir: Path | None, only: str | None = None) -> int:
    data = json.loads(R.LIST.read_text())
    pff = (ROOT / ".pff-data").is_dir()
    cols, notes = columns(data, board, pff)
    if only:                                            # a test run: just these columns
        cols = [c for c in cols if c["col"] in set(only.split(","))]
    if shard:
        i, n = (int(x) for x in shard.split("/"))
        k = -(-len(cols) // n)
        mine = cols[(i - 1) * k:i * k]
    else:
        i, n, mine = 1, 1, cols
    fresh = sorted({p for e in R.rows(data) for p in (e.get("flip") or {}).get("fresh", [])
                    if board in (e.get("flip") or {}).get("boards", [])})
    if R._git("status", "--porcelain").strip():
        print("The git tree has changes. Commit or stash them first: the builds restore docs/ and data/ with git.")
        return 2
    os.environ.pop("ODDS_API_KEY", None)
    built = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    now = built.timestamp()
    t0 = time.time()

    published, err = _extract_sub(board, now)          # the board as committed (published)
    if err:
        print("could not read the published board:", err)
    season, week = board_week(board)
    shutil.rmtree(R.NET / board, ignore_errors=True)
    err = _build(board, fresh, "record")               # reads the live sources once; later builds replay
    R.restore()
    if not err:
        err = _build(board, fresh)
    if err:
        R.restore()
        print("BASELINE build failed:", err)
        return 1
    live, err = _extract_sub(board, now)
    R.restore()
    if err:
        print("BASELINE extract failed:", err)
        return 1
    same = sum(1 for k, v in live.items() if published.get(k) == v)
    print(f"  live: {len(live)} numbers, {same / max(len(live), 1):.1%} equal to the published board "
          f"({time.time() - t0:.0f} s)", flush=True)

    rows_out = [("live", k, v) for k, v in live.items()]    # every shard: merge re-bases on shard 1's
    status = []
    for col in mine:
        t = time.time()
        bad = _apply(col, log_dir)
        if bad:
            R.restore()
            status.append((col["col"], "FAILED", "; ".join(bad)))
            print(f"  {col['col']}: FAILED ({bad[0]})", flush=True)
            continue
        err = _build(board, fresh)
        got, err2 = ({}, err) if err else _extract_sub(board, now)
        R.restore()
        if err2:
            status.append((col["col"], "FAILED", err2.splitlines()[-1] if err2.splitlines() else err2))
            print(f"  {col['col']}: FAILED", err2[-400:], flush=True)
            continue
        diff = [(k, v) for k, v in got.items() if live.get(k) != v]
        diff += [(k, None) for k in live if k not in got]
        rows_out += [(col["col"], k, v) for k, v in diff]
        status.append((col["col"], "OK", f"{len(diff)} numbers differ ({col['dir']})"))
        print(f"  {col['col']}: {len(diff)} differ ({time.time() - t:.0f} s)", flush=True)

    out.mkdir(parents=True, exist_ok=True)
    stamp = built.isoformat().replace("+00:00", "Z")
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(FIELDS)
    for col, k, v in rows_out:
        kind, rest = k.split("|", 1)
        key, qty = rest.rsplit("|", 1)
        w.writerow([stamp, col, kind, key, qty, "" if v is None else v])
    part = out / f"{board}_{i}of{n}.csv.gz"
    part.write_bytes(gzip.compress(buf.getvalue().encode()))
    meta = {"board": board, "season": season, "week": week, "built": stamp, "shard": f"{i}/{n}",
            "sha": R._git("rev-parse", "HEAD").strip(), "pff": pff, "columns": [c["col"] for c in mine],
            "status": status, "notes": notes if i == 1 else [],
            "live_numbers": len(live), "match_published": round(same / max(len(live), 1), 4),
            "seconds": round(time.time() - t0)}
    (out / f"{board}_{i}of{n}.json").write_text(json.dumps(meta, indent=1))
    print(f"wrote {part.name}: {len(rows_out)} rows, {part.stat().st_size / 1024:.0f} KB")
    summ = os.environ.get("GITHUB_STEP_SUMMARY")
    if summ:
        with open(summ, "a") as f:
            f.write(f"### {board} shard {i}/{n}: live matches published {meta['match_published']:.1%}\n\n"
                    "| Column | Result | Detail |\n|---|---|---|\n")
            f.writelines(f"| {c} | {s} | {d[:200]} |\n" for c, s, d in status)
            f.writelines(f"\n- {x}" for x in meta["notes"])
            f.write("\n")
    return 1 if any(s == "FAILED" for _, s, _ in status) else 0


# ---------------------------------------------------------------- merging into the weekly files

def _read_part(path: Path) -> dict[str, dict]:
    """{col: {"kind|key|qty": value or None}} from a shard's file."""
    out: dict[str, dict] = {}
    rows = csv.reader(io.StringIO(gzip.decompress(path.read_bytes()).decode()))
    next(rows, None)
    for _built, col, kind, key, qty, value in rows:
        out.setdefault(col, {})[f"{kind}|{key}|{qty}"] = float(value) if value != "" else None
    return out


def merge(parts: Path, log: Path) -> int:
    """Append each board's run to <league>/<season>_w<WW>.csv.gz, re-basing every shard's columns on
    shard 1's live numbers (each shard built its own baseline; inputs downloaded a minute apart can
    differ), and one line per board to runs.csv and per column to runs_columns.csv."""
    by_board: dict[str, list[dict]] = {}
    for m in sorted(parts.glob("*.json")):
        d = json.loads(m.read_text())
        d["_csv"] = parts / (m.name[:-5] + ".csv.gz")
        by_board.setdefault(d["board"], []).append(d)
    runs, rcf = log / "runs.csv", log / "runs_columns.csv"
    new_runs, new_rc = not runs.exists(), not rcf.exists()
    with open(runs, "a", newline="") as rf, open(rcf, "a", newline="") as cf:
        w, cw = csv.writer(rf, lineterminator="\n"), csv.writer(cf, lineterminator="\n")
        if new_runs:
            w.writerow(["built", "board", "season", "week", "sha", "pff", "columns", "failed", "live_numbers",
                        "match_published", "shards_match", "rows", "kb", "notes"])
        if new_rc:
            cw.writerow(["built", "board", "col", "result", "detail"])
        for board, ds in sorted(by_board.items()):
            ds.sort(key=lambda d: int(d["shard"].split("/")[0]))
            if not ds[0]["shard"].startswith("1/") or not ds[0]["_csv"].is_file():
                print(f"{board}: shard 1 is missing; nothing merged for this board")
                continue
            stamp = ds[0]["built"]
            live = _read_part(ds[0]["_csv"]).get("live", {})
            lines = [("live", k, v) for k, v in live.items()]
            shard_eq = []
            for d in ds:
                if not d["_csv"].is_file():
                    continue
                part = _read_part(d["_csv"])
                own = part.get("live", {})
                shard_eq.append(round(sum(own.get(k) == v for k, v in live.items()) / max(len(live), 1), 4))
                for c, st, _det in d["status"]:
                    if st != "OK":
                        continue
                    full = dict(own)
                    full.update(part.get(c, {}))
                    lines += [(c, k, v) for k, v in full.items() if live.get(k) != v]
                    lines += [(c, k, None) for k in live if k not in full]
            buf = io.StringIO()
            bw = csv.writer(buf, lineterminator="\n")
            for c, k, v in lines:
                kind, rest = k.split("|", 1)
                key, qty = rest.rsplit("|", 1)
                bw.writerow([stamp, c, kind, key, qty, "" if v is None else v])
            dest = log / board / f"{ds[0]['season']}_w{int(ds[0]['week']):02d}.csv.gz"
            dest.parent.mkdir(parents=True, exist_ok=True)
            old = gzip.decompress(dest.read_bytes()) if dest.exists() else (",".join(FIELDS) + "\n").encode()
            dest.write_bytes(gzip.compress(old + buf.getvalue().encode()))
            failed = [c for d in ds for c, st, _ in d["status"] if st != "OK"]
            cols = [c for d in ds for c in d["columns"]]
            w.writerow([stamp, board, ds[0]["season"], ds[0]["week"], ds[0]["sha"][:10], ds[0]["pff"], len(cols),
                        " ".join(failed), ds[0]["live_numbers"], ds[0]["match_published"],
                        " ".join(f"{x:.4f}" for x in shard_eq), len(lines), dest.stat().st_size // 1024,
                        " / ".join(n for d in ds for n in d["notes"])])
            for d in ds:
                for c, st, det in d["status"]:
                    cw.writerow([stamp, board, c, st, det[:300]])
            print(f"{board}: {len(lines)} rows -> {dest.relative_to(log)} ({dest.stat().st_size / 1024:.0f} KB); "
                  f"{len(cols)} columns, {len(failed)} failed; shards' live vs shard 1: {shard_eq}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("run")
    a.add_argument("--board", required=True, choices=sorted(LEAGUE_DOCS))
    a.add_argument("--shard")
    a.add_argument("--out", type=Path, required=True)
    a.add_argument("--log", type=Path, help="a checkout of the shadow-log branch (for shadow.variants files)")
    a.add_argument("--cols", help="only these columns (comma-separated; for a test)")
    m = sub.add_parser("merge")
    m.add_argument("--parts", type=Path, required=True)
    m.add_argument("--log", type=Path, required=True)
    x = sub.add_parser("extract")
    x.add_argument("board")
    x.add_argument("out", type=Path)
    x.add_argument("--now", type=float)
    a2 = ap.parse_args()
    if a2.cmd == "extract":
        a2.out.write_text(json.dumps(extract(a2.board, a2.now)))
        return 0
    if a2.cmd == "merge":
        return merge(a2.parts, a2.log)
    return run(a2.board, a2.shard, a2.out, a2.log, a2.cols)


if __name__ == "__main__":
    sys.exit(main())
