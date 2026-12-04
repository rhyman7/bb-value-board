"""Read the shadow columns (fix D1) for a recheck: live vs one column, one number per game/player/prop.

    python scripts/shadow_read.py --log ../shadow-log --league nfl --col nfl-friday-weight \
        --kind game --qty proj_margin --after 2026-12-04 --snap last --out friday.csv
    python scripts/shadow_read.py --log ../shadow-log --league nfl --list     # columns and runs on file

    from shadow_read import load; df = load(log, "nfl", "role-change-spread@2025-on", kind="prop")

--log is a checkout of the shadow-log branch (`git worktree add ../shadow-log shadow-log`).
Each output row: kind, key, qty, game, kickoff (UTC), built (the build used), live, shadow.
`shadow` is the board's number under that column: the logged value where it differed from live,
otherwise live's own (the log stores only differences); empty where the column has no number (a
player the flip took off the board, say).

Snapshots (--snap), per game, using only builds before its kickoff:
  last        the last build before kickoff (game-day)
  friday      the last build on or before the Friday before kickoff, US Eastern (bet-time, NFL);
              for a Thursday or Friday game, the last build at least 24 hours before kickoff
  hours:N     the last build at least N hours before kickoff
  all         every build (for a look at how a number moved)
Results are not joined here: the keys are the boards' own (game id; game|player id; game|player|
stat|line|main/alt; game|market|label), so a recheck joins them to its graded results itself.
"""
from __future__ import annotations

import argparse
import datetime as dt
import gzip
import io
import sys
from pathlib import Path

import pandas as pd

ET = dt.timezone(dt.timedelta(hours=-5))


def read_league(log: Path, league: str) -> pd.DataFrame:
    files = sorted((log / league).glob("*.csv.gz"))
    if not files:
        return pd.DataFrame(columns=["built", "col", "kind", "key", "qty", "value"])
    frames = [pd.read_csv(io.BytesIO(gzip.decompress(f.read_bytes())), dtype={"key": str, "value": float},
                          keep_default_na=True) for f in files]
    d = pd.concat(frames, ignore_index=True)
    d["built"] = pd.to_datetime(d["built"], utc=True)
    return d


def _game(kind: str, key: str) -> str:
    return key if kind == "game" else key.split("|", 1)[0]


def load(log: Path, league: str, col: str, kind: str | None = None, qty: str | None = None,
         after: str | None = None, snap: str = "last") -> pd.DataFrame:
    d = read_league(Path(log), league)
    live = d[d["col"] == "live"]
    ko = live[(live["kind"] == "game") & (live["qty"] == "kickoff")].drop_duplicates("key", keep="last")
    ko = pd.to_datetime(ko.set_index("key")["value"], unit="s", utc=True)
    if kind:
        live = live[live["kind"] == kind]
    if qty:
        live = live[live["qty"] == qty]
    sh = d[d["col"] == col][["built", "kind", "key", "qty", "value"]].rename(columns={"value": "logged"})
    sh["has"] = True
    out = live.rename(columns={"value": "live"}).merge(sh, on=["built", "kind", "key", "qty"], how="left")
    ran = set(d.loc[d["col"] == col, "built"]) | set(_runs_with(log, league, col))
    out = out[out["built"].isin(ran)] if ran else out.iloc[0:0]
    out["shadow"] = out["logged"].where(out["has"].fillna(False).astype(bool), out["live"])
    out["game"] = [_game(k, x) for k, x in zip(out["kind"], out["key"])]
    out["kickoff"] = out["game"].map(ko)
    out = out[out["kickoff"].notna() & (out["built"] < out["kickoff"])]
    if after:
        out = out[out["kickoff"] > pd.Timestamp(after, tz="UTC")]
    out = _snapshot(out, snap)
    return out[["kind", "key", "qty", "game", "kickoff", "built", "live", "shadow"]].reset_index(drop=True)


def _runs_with(log: Path, league: str, col: str) -> list:
    """Builds where the column ran, even if it changed nothing (from the shard files' runs.csv)."""
    f = Path(log) / "runs_columns.csv"
    if not f.exists():
        return []
    r = pd.read_csv(f)
    r = r[(r["board"] == league) & (r["col"] == col) & (r["result"] == "OK")]
    return list(pd.to_datetime(r["built"], utc=True))


def _snapshot(d: pd.DataFrame, snap: str) -> pd.DataFrame:
    if snap == "all" or d.empty:
        return d
    if snap == "last":
        cut = d["kickoff"]
    elif snap.startswith("hours:"):
        cut = d["kickoff"] - pd.Timedelta(hours=float(snap.split(":", 1)[1]))
    elif snap == "friday":
        k = d["kickoff"].dt.tz_convert(ET)
        fri_end = k.dt.normalize() - pd.to_timedelta((k.dt.weekday - 4) % 7, unit="D") + pd.Timedelta(days=1)
        cut = fri_end.dt.tz_convert("UTC").where(~k.dt.weekday.isin([3, 4]), d["kickoff"] - pd.Timedelta(hours=24))
    else:
        raise ValueError(f"unknown --snap {snap}")
    d = d[d["built"] <= cut]
    return d.sort_values("built").groupby(["kind", "key", "qty"], as_index=False).tail(1)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--log", type=Path, required=True)
    ap.add_argument("--league", required=True)
    ap.add_argument("--col")
    ap.add_argument("--kind")
    ap.add_argument("--qty")
    ap.add_argument("--after")
    ap.add_argument("--snap", default="last")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--list", action="store_true")
    a = ap.parse_args()
    if a.list:
        d = read_league(a.log, a.league)
        print(d.groupby("col")["built"].agg(["nunique", "min", "max"]).rename(columns={"nunique": "builds"}).to_string())
        return 0
    df = load(a.log, a.league, a.col, a.kind, a.qty, a.after, a.snap)
    if a.out:
        df.to_csv(a.out, index=False)
        print(f"{len(df)} rows -> {a.out}")
    else:
        print(df.to_string(index=False, max_rows=40))
        if len(df):
            dd = (df["shadow"] - df["live"]).dropna()
            print(f"\n{len(df)} rows; {int((dd != 0).sum())} differ; mean shadow - live {dd.mean():+.4f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
