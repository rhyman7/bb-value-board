"""Tonight's projections: rate every team as of today, project the next few days' games, and write
the feed the NBA dashboard reads (docs/feed/nba.json) plus a readable board (docs/nba/index.html).

    python -m nbamodel.pipeline [--backtest]

Missing players come from ESPN's injury report (players listed Out), valued the same way as in the
backtest. When the report can't be read the build carries the last list read if it is under 18 hours
old (injuryreport.for_build); with none that recent the projections assume full rosters and say so.
Where a line is posted, the board's projection is the market's number: the spread weight is
LIVE_SIDE_WEIGHT = 0 (Dec 3, 2026), and the totals weight is the backtest's, floored at 0 (it is
negative, so 0). The model's own margin is shown beside the line for context. The NBA model's own
total is in the feed (`total`) but is not shown on any page (decision 0.4, Dec 3, 2026; it ran about
6 pts above the line); it comes back only if the totals-bias test (fix E7) passes the keep rule.
"""
from __future__ import annotations

import argparse
import json
import os
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from . import arena, archive, availability, backtest, data, gamepage, guard, impact, injuryreport, lines as line_log, market, model, players, ratings, soft

ET = ZoneInfo("America/New_York")
ROOT = Path(__file__).resolve().parent.parent
FEED = ROOT / "docs" / "feed" / "nba.json"
DAYS_AHEAD = 3
TEAM_NAME = {"LA Clippers": "Los Angeles Clippers"}   # ESPN name -> the Odds API's, where they differ
ESPN_INJURIES = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/injuries"


def _json(url):
    req = urllib.request.Request(url, headers={"User-Agent": "bb-value-board"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.load(r)


INJURY_SOURCE = None        # where the build's list came from: 'espn', 'nba official report', 'carried' (the last list read,
                            # when none can be read now; injuryreport.for_build, Dec 9, 2026) or None
INJURY_AS_OF = None         # when that list was read (ISO time); None with no list


def injuries(season=None):
    """{athlete_id: status} for players listed Out (or Doubtful). ESPN's list; if it can't be read and
    a season is given, the NBA's official injury report (nbamodel/injuryreport.py). None when neither
    can be read."""
    global INJURY_SOURCE
    out, INJURY_SOURCE = injuryreport.read(season)
    return out


def build_injuries(season, now):
    """The board build's list: injuries(), or the last list read when none can be read now
    (injuryreport.for_build). Sets INJURY_SOURCE and INJURY_AS_OF."""
    global INJURY_SOURCE, INJURY_AS_OF
    out, INJURY_SOURCE, INJURY_AS_OF = injuryreport.for_build(season, now)
    return out


def picks_allowed() -> bool:
    """Prop picks are logged only by a build that read an injury list itself (Dec 9, 2026; Ryan's
    option C): not on a carried list, and not on full rosters."""
    return INJURY_SOURCE in injuryreport.READ_SOURCES


MARKET_GAMES = 0       # this season's games with a close at the last live_market() call


def live_market(g, season, day):
    """Market ratings for today from the closes of earlier games: hoopR's closing lines where it
    has them, else the last ESPN line the pipeline logged, else the backfilled Odds API close (fix
    C8). Returns solve()'s output, or None under market.MIN_THIS_SEASON games."""
    hist = g[g.season.isin([season - 1, season]) & (g.date < day)]
    closes = data.closing_lines()
    known = hist.merge(closes[["game_id", "close_spread", "close_total"]], on="game_id", how="left")
    logged = line_log.last_lines("nba").rename(columns={"close_spread": "ls", "close_total": "lt"})
    known = known.merge(logged, on="game_id", how="left")
    # bracket access: known.lt is DataFrame.lt (less-than), which filled every missing total with a
    # method object; the first solve after the gate opened would have crashed the build (fix C8)
    known["close_spread"] = known["close_spread"].fillna(known["ls"])
    known["close_total"] = known["close_total"].fillna(known["lt"])
    # games the log missed (it started Nov 18, 2026): Odds API consensus closes saved once by the
    # by-hand backfill Action (oddsapi/nba_backfill.py; fix C8), the same kind of close the backtest uses
    bf = line_log.backfill_lines("nba").rename(columns={"close_spread": "bs", "close_total": "bt"})
    known = known.merge(bf, on="game_id", how="left")
    known["close_spread"] = known["close_spread"].fillna(known["bs"])
    known["close_total"] = known["close_total"].fillna(known["bt"])
    try:
        known = known.merge(availability.missing_value(g, [season - 1, season])[["game_id", "miss_h", "miss_a"]], on="game_id", how="left")
    except Exception:
        known["miss_h"] = known["miss_a"] = 0.0
    known = known.dropna(subset=["close_spread", "close_total"])
    global MARKET_GAMES
    MARKET_GAMES = int((known.season == season).sum())
    print(f"market ratings: {MARKET_GAMES} of this season's games with a close (need {market.MIN_THIS_SEASON})"
          + ("" if MARKET_GAMES >= market.MIN_THIS_SEASON else ": NOT USED, the model runs without them"))
    if MARKET_GAMES < market.MIN_THIS_SEASON:
        return None
    return market.solve(known, day, season)


def upcoming(season, today):
    s = data.schedule(season, refresh=True)
    s = s[(s.season_type == 2) & (~s.status_type_completed.astype(bool))].copy()
    s = data.drop_exhibition(s, season).copy()               # the All-Star games are never board games (F11)
    s["et"] = pd.to_datetime(s.date, utc=True).dt.tz_convert(ET)
    s["day"] = s.et.dt.date
    s = s[(s.day >= today) & (s.day < today + timedelta(days=DAYS_AHEAD)) & (s.home_abbreviation != "TBD")]
    return s


def games_last_7(played, sched, tid, day) -> int:
    """Games team `tid` plays in the 6 days before `day`: the ones played, and the ones still on the
    schedule before then, as the rest days count them (Outstanding tracker L23, review finding BB-02,
    Jan 2, 2027; before, a later day's card left out the games in between). A day counts once."""
    day = pd.Timestamp(day)
    mine = lambda d: (d.home_id.astype(int) == tid) | (d.away_id.astype(int) == tid)
    days = {pd.Timestamp(d).normalize() for d in played[mine(played)].date} | {pd.Timestamp(d) for d in sched[mine(sched)].day}
    return sum(0 < (day - d).days <= 6 for d in days)


def injury_returns() -> dict:
    """{athlete_id: date} ESPN expects each listed player back, from the list injuries() last read."""
    return dict(injuryreport.LAST_RETURNS)


LINEUP_WINDOW_MIN = 90      # how close to tip a game's starting lineup is looked for


def game_outs(sched, inj, returns, now, starters=None) -> dict:
    """Who counts as out for each scheduled game (Dec 3, 2026; Ryan's choice B):
    {game_id: {"out": {athlete_id: status}, "started": [athlete ids], "later": bool}}.

    A listed player is out unless a check shows him in the starting lineup: for a game tipping
    within LINEUP_WINDOW_MIN, a listed player in ESPN's posted starting five is taken off
    (`started`). For a game on a later day (`later`), a player ESPN expects back by then is left
    off (injuryreport.out_for_day). With no injury list every entry's `out` is None."""
    starters = starters or injuryreport.starters
    today = now.date()
    res = {}
    for x in sched.itertuples():
        gid, gday = str(x.game_id), x.day
        out = injuryreport.out_for_day(inj, returns, gday, today)
        started = []
        mins = (x.et - now).total_seconds() / 60
        if out and gday <= today and 0 < mins <= LINEUP_WINDOW_MIN:
            five = starters(gid)
            started = sorted(a for a in out if a in five)
            out = {a: s for a, s in out.items() if a not in five}
        res[gid] = {"out": out, "started": started, "later": gday > today}
    return res


def current_missing(g, season, inj, refresh: bool = True):
    """Missing value per team id for today, from the injury report, valued like the backtest."""
    if inj is None:
        return {}, {}, {}
    pb = availability.player_box(season, refresh=refresh)
    played = pb[pb.minutes > 0].sort_values("date")
    try:
        prev = availability.player_box(season - 1)
        prev_tot = prev[prev.minutes > 0].groupby("athlete_id")[["gmsc", "minutes"]].sum()
    except Exception:
        prev_tot = pd.DataFrame(columns=["gmsc", "minutes"])
    tot = played.groupby("athlete_id")[["gmsc", "minutes"]].sum()
    last_team = played.groupby("athlete_id").team_id.last()
    miss, names, detail = {}, {}, {}
    for tid, tp in played.groupby("team_id"):
        recent_games = tp.game_id.drop_duplicates().tail(availability.WINDOW)
        r = tp[tp.game_id.isin(recent_games)]
        n_games = len(recent_games)
        for aid, pr in r.groupby("athlete_id"):
            if aid not in inj or last_team.get(aid) != tid:
                continue
            share = len(pr) / max(n_games, 1)
            role = pr.minutes.mean()
            if share < 0.3 or role < 10:
                continue
            g_, m_ = tot.loc[aid] if aid in tot.index else (0.0, 0.0)
            pg, pm = prev_tot.loc[aid] if aid in prev_tot.index else (0.0, 0.0)
            rate = (g_ + 0.5 * pg + availability.REPLACEMENT * availability.PRIOR_MIN) / (m_ + 0.5 * pm + availability.PRIOR_MIN)
            v = max(0.0, rate - availability.REPLACEMENT) * role
            miss[tid] = miss.get(tid, 0.0) + v
            if v > 1:
                names.setdefault(tid, []).append(pr.athlete_display_name.iloc[-1])
            if v > 0.3:
                detail.setdefault(tid, []).append((pr.athlete_display_name.iloc[-1], float(v)))
    return miss, names, detail


# How far the projection moves from the market spread toward the model's margin. The backtest
# measures 0.123 +/- 0.065 (docs/nba/backtest.json, market_weight.side), but its lineup strength
# and missing-player inputs know who actually played each game, which the live board cannot, and
# the 2026-27 live record against the spread was 41-47 on Dec 2, 2026. So the live weight is 0
# until a backtest without that hindsight earns one (Dec 3, 2026; outside review F-01). The
# backtest figure is still written to backtest.json and shown, labelled, on the Model record.
LIVE_SIDE_WEIGHT = 0.0


# The card's win chance is read from the card's own projection, not the raw model margin (Dec 3, 2026;
# README "The win chance on the cards"). Provisional [whats_live: nba-win-chance-from-projection]: a trade-off under the rule (5 of 6), rechecked on
# the 2026-27 cards. False goes back to the raw model margin. The raw model's chance is always kept
# beside it as model_win_prob (the Model column, the line log and the opener record read that).
WIN_FROM_PROJECTION = True
WIN_SCALE = 7.0


def win_chance(margin: float) -> float:
    return float(1 / (1 + np.exp(-float(margin) / WIN_SCALE)))


def win_fields(model_margin: float, proj: float, line, weight: float) -> dict:
    """win_prob (what the card shows), model_win_prob (the raw model's), and where win_prob comes from:
    "model" (no line, or the switch is off), "market" (a line and no model weight) or "blend"."""
    src = "model" if (line is None or not WIN_FROM_PROJECTION) else ("market" if not weight else "blend")
    return {"win_prob": round(win_chance(model_margin if src == "model" else proj), 3),
            "model_win_prob": round(win_chance(model_margin), 3), "win_prob_from": src}


def projection(model: float, line, weight: float) -> float:
    """The board's projection: the market line moved `weight` of the way to the model's number;
    the model's own number when no line is posted."""
    return model if line is None else line + weight * (model - line)


def run(do_backtest: bool = False):
    now = datetime.now(ET)
    today = now.date()
    season = today.year + 1 if today.month >= 8 else today.year
    g = data.all_games(season)
    s = ratings.Settings()

    # coefficients: fitted on every finished season (the backtest refits season by season)
    hist_seasons = [x for x in sorted(g.season.unique()) if x > g.season.min() and x < season]
    rated = ratings.rating_projection(ratings.walk_forward(g, s, seasons=hist_seasons))
    rated = rated.merge(availability.missing_value(g, hist_seasons), on="game_id", how="left")
    rated = rated.merge(impact.history(hist_seasons)[["game_id", "imp_diff"]], on="game_id", how="left")
    rated = rated.merge(data.closing_lines(), on="game_id", how="left")
    rated = rated.merge(market.market_ratings(rated, [x for x in hist_seasons if x >= backtest.GRADE_FROM]), on="game_id", how="left")
    coef = model.fit(model.features(rated))

    bt_summary = None
    bt_path = ROOT / "docs" / "nba" / "backtest.json"
    if do_backtest:
        bt_res = backtest.run(season, s, verbose=False)
        bt_summary = bt_res["summary"]
        try:   # refit the first-half scaling on the same walk-forward games
            soft.fit(bt_res["games"][bt_res["games"].season >= 2021])
        except Exception as e:
            print("first-half fit failed:", repr(e))
        bt_path.parent.mkdir(parents=True, exist_ok=True)
        bt_path.write_text(json.dumps(bt_summary, indent=1))
    elif bt_path.exists():
        bt_summary = json.loads(bt_path.read_text())
    w_side = LIVE_SIDE_WEIGHT
    w_total = max(0.0, min(0.3, (bt_summary or {}).get("market_weight", {}).get("total", 0.0) or 0.0))

    # today's ratings
    day = pd.Timestamp(today)
    pool = g[g.season.isin([season - 1, season]) & (g.date < day)]
    R, mean, hca, pmean = ratings.rate_day(pool, day, season, s)

    sched = upcoming(season, today)
    inj = build_injuries(season, now)
    # who is out is settled per game (game_outs): the list as read for tonight, less anyone in a
    # posted starting five, and for later days less anyone expected back by then. The two inputs
    # that depend on it are worked out once per distinct list.
    outs = game_outs(sched, inj, injury_returns(), now)
    out_keys = {frozenset(v["out"] or {}) for v in outs.values()} | {frozenset(inj or {})}
    miss_by = {}
    for n_key, k in enumerate(sorted(out_keys, key=sorted)):
        miss_by[k] = current_missing(g, season, None if inj is None else {a: inj.get(a, "out") for a in k}, refresh=n_key == 0)
    # impact ratings as of today and each team's lineup strength (players counted out left off).
    # A game-model input: once the season is under way a failure stops the build (guard.py).
    imp_by, imp_rating, imp_names = guard.required(lambda: impact.today_by(season, {k: set(k) for k in out_keys}), "impact ratings",
                                                   bool((pool.season == season).any()), ({}, {}, {}))
    n_started = sum(len(v["started"]) for v in outs.values())
    n_back = sum(len(inj or {}) - len(v["out"] or {}) for v in outs.values() if v["later"])
    print(f"injuries by game: {n_started} listed players found in a starting lineup; {n_back} left off later-day games as expected back")
    teams_of = {str(x.game_id): (x.home_abbreviation, x.away_abbreviation) for x in sched.itertuples()}
    lines = line_log.espn_lines("nba", sorted(set(sched.day)), teams_of)    # turned to this schedule's home team (N4)
    fresh = {k for k, v in lines.items() if v[0] is not None or v[2] is not None}   # lines ESPN still posts
    lines = line_log.with_logged("nba", lines, teams_of)    # games already under way keep their last line
    mk = live_market(g, season, day)
    this = g[g.season == season]
    last_played = {}
    for x in this.itertuples():
        last_played[x.home_id] = max(last_played.get(x.home_id, x.date), x.date)
        last_played[x.away_id] = max(last_played.get(x.away_id, x.date), x.date)

    games = []
    for x in sched.sort_values("et").itertuples():
        hid, aid = int(x.home_id), int(x.away_id)
        gday = pd.Timestamp(x.day)
        # rest: days off since each team's last game (scheduled games in between count)
        def rest(tid):
            prev = [d for d in [last_played.get(tid)] if d is not None]
            earlier = sched[((sched.home_id.astype(int) == tid) | (sched.away_id.astype(int) == tid)) & (sched.day < x.day)]
            prev += [pd.Timestamp(d) for d in earlier.day]
            if not prev:
                return 4
            return int(min(4, max(0, (gday - max(prev)).days - 1)))
        def g7(tid):
            return games_last_7(this, sched, tid, x.day)
        rh, ra = R.get(hid, (0, 0, 0)), R.get(aid, (0, 0, 0))
        og = outs.get(str(x.game_id)) or {"out": inj, "started": [], "later": False}
        ok = frozenset(og["out"] or {})
        miss, miss_names, miss_detail = miss_by.get(ok, ({}, {}, {}))
        imp_str = imp_by.get(ok, {})
        row = pd.DataFrame([{
            "off_h": rh[0], "def_h": rh[1], "pace_h": rh[2], "off_a": ra[0], "def_a": ra[1], "pace_a": ra[2],
            "lg_eff": mean, "lg_hca": hca, "lg_pace": pmean, "neutral": bool(x.neutral_site),
            "rest_h": rest(hid), "rest_a": rest(aid), "g7_h": g7(hid), "g7_a": g7(aid),
            "miss_h": miss.get(hid, 0.0), "miss_a": miss.get(aid, 0.0), "n_this": len(this),
            "imp_h": imp_str.get(hid), "imp_a": imp_str.get(aid),
            "imp_diff": imp_str[hid] - imp_str[aid] if hid in imp_str and aid in imp_str else np.nan,
            "mk_margin": (mk[0][hid] - mk[0][aid] + (0.0 if x.neutral_site else mk[1])) if mk and hid in mk[0] and aid in mk[0] else np.nan,
            "mk_total": (mk[2] + mk[3][hid] + mk[3][aid]) if mk and hid in mk[3] and aid in mk[3] else np.nan,
        }])
        row = model.predict(model.features(ratings.rating_projection(row)), coef).iloc[0]
        gid = str(x.game_id)
        build = gamepage.build(row, coef, x.home_abbreviation, x.away_abbreviation,
                               {"h": miss_detail.get(hid, []), "a": miss_detail.get(aid, [])}, bool(row.has_mk))
        mkt_spread, mkt_total, ml_h, ml_a = lines.get(gid, (None, None, None, None))
        proj = projection(float(row.m_margin), mkt_spread, w_side)
        projt = projection(float(row.m_total), mkt_total, w_total)
        games.append({
            "id": gid, "date": x.day.isoformat(), "tip": x.et.isoformat(), "away": x.away_abbreviation, "home": x.home_abbreviation,
            "margin": round(float(row.m_margin), 1), "total": round(float(row.m_total), 1),
            "ratings_margin": round(float(row.r_margin), 1), "pace": round(float(row.r_pace), 1),
            "market_ratings_margin": round(float(row.mk_margin), 1) if row.has_mk else None,
            "mkt_spread": mkt_spread, "mkt_total": mkt_total, "mkt_ml_home": ml_h, "mkt_ml_away": ml_a,
            "projection": round(proj, 1), "projection_total": round(projt, 1),
            **win_fields(float(row.m_margin), proj, mkt_spread, w_side),
            "rest": {"away": int(row.rest_a), "home": int(row.rest_h)},
            "build": build,
            "imp": {"home": None if row.imp_h is None or pd.isna(row.imp_h) else round(float(row.imp_h), 3),
                    "away": None if row.imp_a is None or pd.isna(row.imp_a) else round(float(row.imp_a), 3)},
            "missing": {"away": round(float(row.miss_a), 1), "home": round(float(row.miss_h), 1),
                        "away_names": miss_names.get(aid, []), "home_names": miss_names.get(hid, []),
                        # how the out list for this game was settled (game_outs), for the card's note
                        "later_day": bool(og["later"]),
                        "started": [imp_names.get(a, str(a)) for a in og["started"]]},
        })
        if arena.ARENA_ASSISTS:      # waiting, off: logged by the shadow column only [whats_live: nba-arena-assists]
            games[-1]["arena_assists"] = arena.number(x.home_abbreviation)

    teams = {}
    abbr = {}
    for x in this.itertuples():
        abbr[x.home_id] = x.home
        abbr[x.away_id] = x.away
    for tid, (o, d, p) in R.items():
        if tid in abbr:
            teams[abbr[tid]] = {"off": round(mean + o, 1), "def": round(mean - d, 1), "net": round(o + d, 1), "pace": round(pmean + p, 1)}

    # game pages: four factors with ranks and each team's last ten games
    try:
        tstats = gamepage.team_stats(data.team_box(season), {int(k): v for k, v in abbr.items()}, data.possessions)
    except Exception:
        tstats = {}
    try:
        esp = data.espn_spreads(season, refresh=True)
    except Exception:
        esp = None
    form = gamepage.last_ten(this, esp)
    for ab, t in teams.items():
        t["stats"] = tstats.get(ab)
        t["last10"] = form.get(ab, [])

    # player projections for every game on the board; today's are logged and graded the next morning
    n_players, pgrade = 0, None
    try:
        if do_backtest or not players.NBA.params_file.exists():
            players.run()
        pst = players.state_today(season)
        pid = {int(k): v for k, v in abbr.items()}
        proj = players.tonight(pst, [(x["id"], int(r.home_id), int(r.away_id)) for x, r in
                                     zip(games, sched.sort_values("et").itertuples())], set(inj or {}), pid)
        try:    # matchup grades for today's games; points and rebounds projections take the grade (provisional [whats_live: nba-matchup-adjustment],
            # Nov 30, 2026: CFB/NFL Model docs claude/plan-nba-matchup-grades-2026-11-30.md and the results doc)
            from . import matchup
            tg = [(x["id"], int(r.home_id), int(r.away_id)) for x, r in zip(games, sched.sort_values("et").itertuples())
                  if x["date"] == today.isoformat()]
            if tg:
                mfeed = matchup.write(season, tg, set(inj or {}), pid, today.isoformat())
                print(f"matchup grades: {len(mfeed['cards'])} cards; projections adjusted for {matchup.apply(proj, mfeed, [g for g, _, _ in tg])} players")
        except Exception as e:  # projections stay as they were
            print("matchup grades failed:", repr(e))
        todays = {k: v for k, v in proj.items() if any(x["id"] == k and x["date"] == today.isoformat() for x in games)}
        # games that have tipped are left alone: their logged projection, props and picks stay as they
        # were before tip (a later run would read live in-game lines; fixed 2026-11-20)
        tip = {str(r.game_id): r.et for r in sched.itertuples()}
        now_et = datetime.now(ET)
        todays = {k: v for k, v in todays.items() if k not in tip or tip[k] > now_et}
        # prop lines for today's games inside the six hours before their tip (oddsapi.props.due; about 6
        # credits a game). The rule was "4 PM or later" until Dec 2, 2026, which a late-starting build missed.
        try:
            from oddsapi import props as oprops
            due = oprops.due({k: tip.get(k) for k in todays}, now_et)
        except Exception as e:
            due = set()
            print("props window failed:", repr(e))
        if os.environ.get("ODDS_API_KEY") and due:
            try:
                full = {}
                for r in sched.itertuples():
                    if str(r.game_id) in due:
                        full[str(r.game_id)] = (TEAM_NAME.get(r.home_display_name, r.home_display_name), TEAM_NAME.get(r.away_display_name, r.away_display_name))
                n_props = oprops.attach(todays, oprops.today_props(full, today.isoformat()))
                print(f"prop lines attached for {n_props} players")
            except Exception as e:
                print("props failed:", repr(e))
        for x in games:
            x["players"] = proj.get(x["id"])
        n_players = players.log(today, todays)
        pgrade = players.grade_log(season)
        try:    # King of the Court: each player's chance to lead tonight's slate in PRA
            from . import kotc
            kotc.update(today, games, datetime.now(ET), players.NBA.box(season, refresh=False))
        except Exception as e:
            print("king of the court failed:", repr(e))
        try:    # prop picks: only on the run that read prop lines; the morning run grades them
            from . import proppicks
            has_props = any(r.get("props") for e in todays.values() for sd in ("home", "away") for r in e.get(sd, []))
            if has_props and not picks_allowed():
                # no list read by this build (carried from an earlier one, or none): its player numbers
                # may predate tonight's news, so no pick is logged on them (Dec 9, 2026; Ryan's option C)
                print(f"prop picks NOT logged: the injury list was {'carried from ' + str(INJURY_AS_OF) if INJURY_SOURCE == 'carried' else 'not read'}")
            elif has_props:
                from . import prop_close
                frozen = prop_close.frozen_games(today.isoformat(), {k: tip.get(k) for k in todays}, now_et)
                print(f"prop picks logged: {proppicks.log(today, proppicks.picks(today, todays), set(todays), frozen)}"
                      + (f" ({len(frozen & set(todays))} games kept as picked: inside the close window or closed)"
                         if frozen & set(todays) else ""))
            tonight = []
            if proppicks.LOG.exists():
                lp = pd.read_csv(proppicks.LOG, dtype={"game_id": str})
                tonight = lp[lp.date == today.isoformat()].sort_values("edge", ascending=False).to_dict("records")
            proppicks.grade(season, today, tonight, store=True)
        except Exception as e:
            print("prop picks failed:", repr(e))
    except Exception as e:  # the board still goes out without them
        print("player projections failed:", repr(e))

    feed = {
        "generatedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "season": season,
        "injuryReport": inj is not None,
        "injurySource": INJURY_SOURCE,
        "injuryAsOf": INJURY_AS_OF,       # when the list was read; earlier than generatedAt when it is "carried"
        # the injury list the player projections were made with, so the pre-tip loop can tell whether
        # a game's news has changed since (fix C4: no prop picks on projections that predate the news)
        "outIds": sorted(str(a) for a in (inj or {})) if inj is not None else None,
        "playerGrades": pgrade,
        "marketRatings": mk is not None,
        "marketRatingsGames": {"have": MARKET_GAMES, "need": market.MIN_THIS_SEASON},
        "marketWeight": {"side": round(w_side, 3), "total": round(w_total, 3)},
        "homeCourt": round(hca * pmean / 100, 2),
        "coefficients": {k: {a: round(b, 3) for a, b in v.items()} for k, v in coef.items()},
        "games": games,
        "teams": teams,
    }
    FEED.parent.mkdir(parents=True, exist_ok=True)
    FEED.write_text(json.dumps(feed, indent=1, allow_nan=False))
    line_log.log("nba", [x for x in games if x["id"] in fresh])
    # first-half lines read with the props, and the morning grade of the ones that have finished
    try:
        from oddsapi import props as oprops
        if oprops.GAME_LINES:
            print(f"first-half lines logged for {soft.log(today, games, oprops.GAME_LINES)} games")
        if soft.LOG.exists():
            soft.grade(season)
    except Exception as e:
        print("first-half log failed:", repr(e))
    # past nights: freeze today's games before tip-off, grade the ones that have finished
    archive.freeze("nba", games, now, built_at=feed["generatedAt"])
    archive.grade("nba", g[g.season == season], f"{season - 1}-10-01")
    try:   # the pre-tip injury-news test (pretip.py)
        from . import pretip
        pretip.grade(season)
    except Exception as e:
        print("pre-tip grade failed:", repr(e))
    print(f"{len(games)} games projected for {today} to {today + timedelta(days=DAYS_AHEAD - 1)}; "
          f"injury report {'NOT read (full rosters assumed)' if inj is None else 'CARRIED from ' + str(INJURY_AS_OF) if INJURY_SOURCE == 'carried' else 'read'}; "
          f"{sum(1 for x in games if x['mkt_spread'] is not None)} with a market line; {n_players} player projections logged")
    return feed


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--backtest", action="store_true", help="rerun the full backtest first")
    args = ap.parse_args()
    try:
        run(args.backtest)
    except guard.BuildStop as e:                  # the Action stops here and commits nothing
        raise SystemExit(guard.stop_message(e, "NBA"))


if __name__ == "__main__":
    main()
