"""Pre-tip updates: catch injury news before the line moves.

Every 30 minutes in the hours before tip-off (GitHub Actions, .github/workflows/pretip.yml):

1. Re-read ESPN's injury report and redo the two model inputs that depend on it, missing players
   and impact-rated lineup strength, for tonight's games that haven't tipped. Everything else in
   the model's number comes from the last full update (docs/feed/nba.json).
2. Read the spreads from the Odds API every run: one call naming Pinnacle and nine US books, 1 credit
   for every game at once, about 400 credits a month. The median of those books is the consensus
   line, and sharp.py flags any US book whose line beats Pinnacle's fair price (docs/nba/sharp.json).
3. Append a row per game to docs/lines/nba_pretip.csv: time, minutes to tip, who is out, the model's
   updated margin, the line, and whether the news moved the model.
4. Freeze each game for Past nights (archive.freeze, fix C4, Dec 4, 2026): ESPN's line now (the
   board's source, free), the projection and win chance redone from it as the build does, and the
   model margin as updated here (Ryan's choice A: what a build at that moment would show). The
   model total stays the build's. College games tipping in the same window are frozen too, with
   ESPN's line now and the college build's numbers (freeze_cbb). Each run rewrites the snapshot,
   so the last one before tip is at most about 30 minutes old.
5. Read prop lines for any game in the window that has none (pretip_props.py).
6. Read the closing prices of today's prop picks for games tipping within 35 minutes
   (prop_close.py, fix B6, Dec 5, 2026): one row per pick in docs/lines/nba_prop_closes.csv.

Grading (grade(), each morning from the main update): for every time news moved the model by
NEWS_MIN points or more, the line at that moment versus the last line logged before tip. If the
model is quicker than the market, the line should keep moving toward it after the news, and the
model's side at the news-time line should win more than 52.4% against the final result.

    python -m nbamodel.pretip            # one run
    python -m nbamodel.pretip grade      # writes docs/nba/pretip.json
"""
from __future__ import annotations

import hashlib
import json
import os
import statistics
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from . import impact
from . import archive, lines as line_log
from .pipeline import ET, FEED, TEAM_NAME, current_missing, game_outs, injuries, injury_returns, projection, upcoming, win_fields

ROOT = Path(__file__).resolve().parent.parent
CBB_FEED = ROOT / "docs" / "feed" / "cbb.json"
LOG = ROOT / "docs" / "lines" / "nba_pretip.csv"
OUT = ROOT / "docs" / "nba" / "pretip.json"
WINDOW_HOURS = 3.5
NEWS_MIN = 0.5          # points the model has to move for a run to count as news
COLUMNS = ["fetched_at", "game_id", "minutes_to_tip", "out_hash", "out_home", "out_away", "model_margin",
           "model_moved", "line", "books", "line_read"]


def _hash(ids):
    return hashlib.md5(",".join(str(i) for i in sorted(ids)).encode()).hexdigest()[:10]


def odds_spreads():
    """{(home, away): consensus home spread, our sign (+ = home favored)} for every NBA game posted."""
    from oddsapi import client
    js, _ = client.get(f"/sports/{client.SPORTS['nba']}/odds", regions="us", markets="spreads", oddsFormat="american")
    out = {}
    for e in js:
        pts = []
        for bk in e.get("bookmakers", []):
            for m in bk.get("markets", []):
                for o in m.get("outcomes", []):
                    if o.get("name") == e["home_team"] and o.get("point") is not None:
                        pts.append(-float(o["point"]))
        if pts:
            out[(e["home_team"], e["away_team"])] = (statistics.median(pts), len(pts))
    return out


def run(now=None):
    now = now or datetime.now(ET)
    season = now.year + 1 if now.month >= 8 else now.year
    feed = json.loads(FEED.read_text())
    by_id = {g["id"]: g for g in feed.get("games", [])}
    coef = feed.get("coefficients", {})
    sched = upcoming(season, now.date())
    soon = sched[(sched.et > now) & (sched.et <= now + timedelta(hours=WINDOW_HOURS))]
    soon = soon[soon.game_id.astype(str).isin(by_id)]
    if soon.empty:
        print("no games tipping in the next", WINDOW_HOURS, "hours")
        return 0
    inj = injuries(season)
    if not inj:     # in season ESPN always lists someone; an empty report is a failed read
        print("injury report not read or empty; nothing logged; frozen with the build's model margin")
        _freeze_nba(now, feed, soon, {})
        _props(now, soon, None, season)
        _closes(now, soon)
        return 0
    # who is out, per game: the list, less anyone in a posted starting five (pipeline.game_outs)
    outs = game_outs(soon, inj, injury_returns(), now)
    keys = sorted({frozenset(v["out"] or {}) for v in outs.values()}, key=sorted)
    miss_by = {k: current_missing(None, season, {a: inj.get(a, "out") for a in k}, refresh=i == 0) for i, k in enumerate(keys)}
    try:
        strength_by, _, pnames = impact.today_by(season, {k: set(k) for k in keys})
    except Exception as e:
        print("impact ratings failed:", repr(e))
        strength_by, pnames = {}, {}
    out_hash = _hash(inj)
    prev = pd.read_csv(LOG, dtype={"game_id": str}) if LOG.exists() else pd.DataFrame(columns=COLUMNS)
    last_hash = prev.out_hash.iloc[-1] if len(prev) else None
    news = out_hash != last_hash
    rows, margins = [], {}
    for x in soon.itertuples():
        g = by_id[str(x.game_id)]
        hid, aid = int(x.home_id), int(x.away_id)
        og = outs[str(x.game_id)]
        miss, names, _ = miss_by[frozenset(og["out"] or {})]
        strength = strength_by.get(frozenset(og["out"] or {}), {})
        if og["started"]:
            print(f"{x.away_abbreviation} @ {x.home_abbreviation}: listed out but in the starting lineup, counted as playing: "
                  + ", ".join(pnames.get(a, str(a)) for a in og["started"]))
        has_mk = g.get("market_ratings_margin") is not None
        cm = coef.get("margin" if has_mk else "margin_base", coef.get("margin", {}))
        old_miss = (g.get("missing") or {}).get("home", 0.0) - (g.get("missing") or {}).get("away", 0.0)
        new_miss = miss.get(hid, 0.0) - miss.get(aid, 0.0)
        imp = g.get("imp") or {}
        old_imp = (imp.get("home") - imp.get("away")) if imp.get("home") is not None and imp.get("away") is not None else None
        new_imp = (strength[hid] - strength[aid]) if hid in strength and aid in strength else None
        m = g["margin"] + cm.get("miss_diff", 0.0) * (new_miss - old_miss)
        if old_imp is not None and new_imp is not None:
            m += cm.get("imp_diff", 0.0) * (new_imp - old_imp)
        last = prev[prev.game_id == str(x.game_id)].model_margin
        moved = float(m - (last.iloc[-1] if len(last) else g["margin"]))
        margins[str(x.game_id)] = m
        rows.append({"_teams": (TEAM_NAME.get(x.home_display_name, x.home_display_name), TEAM_NAME.get(x.away_display_name, x.away_display_name)),
                     "fetched_at": now.astimezone(timezone.utc).isoformat(timespec="seconds"), "game_id": str(x.game_id),
                     "minutes_to_tip": int((x.et - now).total_seconds() // 60), "out_hash": out_hash,
                     "out_home": "; ".join(names.get(hid, [])), "out_away": "; ".join(names.get(aid, [])),
                     "model_margin": round(m, 2), "model_moved": round(moved, 2),
                     "line": None, "books": None, "line_read": False})
    # the line, every run: one call with Pinnacle and nine US books (1 credit), which also checks
    # the US books against Pinnacle's fair price (sharp.py)
    hit = any(abs(r["model_moved"]) >= 0.1 for r in rows)
    lines = {}
    if os.environ.get("ODDS_API_KEY"):
        try:
            from . import sharp
            js = sharp.fetch()
            lines = sharp.consensus(js)
            games = {r["_teams"]: (r["game_id"], r["minutes_to_tip"]) for r in rows}
            stamp = now.astimezone(timezone.utc).isoformat(timespec="seconds")
            fl = sharp.flags(js, games, stamp)
            print(f"sharp-price flags: {sharp.log(fl)}")
            sharp.update_tonight(fl, stamp)
        except Exception as e:
            print("odds failed:", repr(e))
    for r in rows:
        ln = lines.get(r.pop("_teams"))
        r.update({"line": ln[0] if ln else None, "books": ln[1] if ln else None, "line_read": bool(lines)})
    LOG.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows, columns=COLUMNS).to_csv(LOG, mode="a", header=not LOG.exists(), index=False)
    print(f"{len(rows)} games logged; injury report {'changed' if news else 'unchanged'}; model moved {'yes' if hit else 'no'}; lines {'read' if lines else 'not read'}")
    _freeze_nba(now, feed, soon, margins)
    _props(now, soon, inj, season)
    _closes(now, soon)
    return len(rows)


def snapshot(g: dict, espn, margin=None, weight: float = 0.0) -> dict:
    """A feed game as it stands now: ESPN's line where ESPN has one (each piece kept from the feed
    where ESPN has none), the model margin given (else the feed's), and the projection and win
    chance redone from them as the build does (pipeline.projection, pipeline.win_fields)."""
    out = dict(g)
    sp, tot, mlh, mla = espn if espn else (None, None, None, None)
    for k, v in (("mkt_spread", sp), ("mkt_total", tot), ("mkt_ml_home", mlh), ("mkt_ml_away", mla)):
        if v is not None:
            out[k] = v
    m = float(g["margin"] if margin is None else margin)
    proj = projection(m, out.get("mkt_spread"), weight)
    out.update({"margin": round(m, 1), "projection": round(proj, 1), **win_fields(m, proj, out.get("mkt_spread"), weight)})
    return out


def _freeze_nba(now, feed, soon, margins):
    """Past nights: freeze the window's games as they stand now (archive.freeze, by 'pretip')."""
    try:
        espn = line_log.espn_lines("nba", [now.date()], line_log.listed(feed.get("games", [])))
        w = float((feed.get("marketWeight") or {}).get("side", 0.0) or 0.0)
        by_id = {str(g["id"]): g for g in feed.get("games", [])}
        snaps = [snapshot(by_id[str(x)], espn.get(str(x)), margins.get(str(x)), w) for x in soon.game_id if str(x) in by_id]
        n = archive.freeze("nba", snaps, now, by="pretip", built_at=feed.get("generatedAt"))
        print(f"Past nights: {n} NBA games frozen ({sum(1 for x in soon.game_id if str(x) in espn)} with ESPN's line now)")
    except Exception as e:
        print("NBA freeze failed:", repr(e))


def _props(now, soon, inj, season):
    try:
        from . import pretip_props
        pretip_props.run(now, soon, FEED, inj, season)
    except Exception as e:
        print("pre-tip props failed:", repr(e))


def _closes(now, soon):
    try:
        from . import prop_close
        prop_close.run(now, soon)
    except Exception as e:
        print("prop closes failed:", repr(e))


def freeze_cbb(now=None):
    """College Past nights: freeze today's college games tipping inside the window with ESPN's line
    now; the model's numbers stay the college build's (the loop does not rerun the college model)."""
    now = now or datetime.now(ET)
    if not CBB_FEED.exists():
        return 0
    feed = json.loads(CBB_FEED.read_text())
    today = now.date().isoformat()
    soon = [g for g in feed.get("games", []) if g.get("date") == today and g.get("tip")
            and now < datetime.fromisoformat(g["tip"]) <= now + timedelta(hours=WINDOW_HOURS)]
    if not soon:
        print("Past nights: no college games tipping in the next", WINDOW_HOURS, "hours")
        return 0
    espn = line_log.espn_lines("cbb", [now.date()], line_log.listed(feed.get("games", [])))
    snaps = []
    for g in soon:
        x = dict(g)
        sp, tot, mlh, mla = espn.get(str(g["id"])) or (None, None, None, None)
        for k, v in (("mkt_spread", sp), ("mkt_total", tot), ("mkt_ml_home", mlh), ("mkt_ml_away", mla)):
            if v is not None:
                x[k] = v
        snaps.append(x)
    n = archive.freeze("cbb", snaps, now, by="pretip", built_at=feed.get("generatedAt"))
    print(f"Past nights: {n} college games frozen ({sum(1 for g in soon if str(g['id']) in espn)} with ESPN's line now)")
    return n


def _record(model, line, actual):
    res = np.sign(actual - line) * np.sign(model - line)
    w, l, p = int((res > 0).sum()), int((res < 0).sum()), int((res == 0).sum())
    n = w + l
    return {"w": w, "l": l, "p": p, "pct": round(100 * w / n, 1) if n else None, "se": round(100 * (0.25 / n) ** 0.5, 1) if n else None}


def grade(season=None):
    if not LOG.exists():
        return {}
    from . import data
    now = datetime.now(ET)
    season = season or (now.year + 1 if now.month >= 8 else now.year)
    lg = pd.read_csv(LOG, dtype={"game_id": str}).sort_values("fetched_at")
    res = data.games(season)[["game_id", "margin"]].assign(game_id=lambda d: d.game_id.astype(str))
    withline = lg.dropna(subset=["line"])
    close = withline.groupby("game_id").line.last().rename("close")
    # news: a run where the model moved NEWS_MIN+ and the line was read in that same run
    ev = withline[withline.model_moved.abs() >= NEWS_MIN].merge(close, on="game_id").merge(res, on="game_id")
    ev = ev.drop_duplicates("game_id", keep="first")        # the first news of each game
    lean = ev.model_margin - ev.line
    mv = ev.close - ev.line
    moved = (mv != 0) & (lean != 0)
    out = {"generated": now.date().isoformat(), "runs": int(lg.fetched_at.nunique()), "games_logged": int(lg.game_id.nunique()),
           "news_events": int(len(ev)),
           "line_moved_toward_model_pct": round(100 * float((np.sign(mv[moved]) == np.sign(lean[moved])).mean()), 1) if moved.any() else None,
           "avg_move_toward_model": round(float((mv * np.sign(lean))[lean != 0].mean()), 2) if (lean != 0).any() else None,
           "record_at_news_line": _record(ev.model_margin, ev.line, ev.margin),
           "record_at_close_same_side": _record(ev.model_margin, ev.close, ev.margin)}
    OUT.write_text(json.dumps(out, indent=1))
    try:
        from . import sharp
        sharp.grade(season, lg)
    except Exception as e:
        print("sharp grade failed:", repr(e))
    return out


if __name__ == "__main__":
    if sys.argv[1:] == ["grade"]:
        print(json.dumps(grade(), indent=1))
    else:
        run()
        try:
            freeze_cbb()
        except Exception as e:
            print("college freeze failed:", repr(e))
