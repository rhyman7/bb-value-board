# Basketball Value Boards

The basketball version of [rhyman7/fb-value-board](https://github.com/rhyman7/fb-value-board): a
model that rates teams, projects every game and compares it with the betting market. NBA (`nbamodel/`) and men's college
(`cbbmodel/`).

**Rules for working in this repo are in `CONVENTIONS.md`** (the keep rule, the What's live list of
provisional changes, betting and build rules). This file is the long record.

## NBA: what it does

1. **Team ratings** (`nbamodel/ratings.py`). Offense and defense in points per 100 possessions and
   pace in possessions, solved by ridge regression over every earlier game at once, so they are
   adjusted for opponents and home court. This season's games are weighted by recency (45-day
   half-life); last season's count 35% and fade as this season fills in. Same engine as the
   football boards' EPA ratings.
2. **Schedule spots** (`nbamodel/data.py`): days of rest (back-to-backs), and games in the last 7 days
   (for a later day's card, games still to be played before then count in both).
3. **Missing players** (`nbamodel/availability.py`): each team's regulars who don't play, valued by
   their minutes times their production per minute above replacement (Hollinger's Game Score,
   shrunk toward replacement). The backtest knows who played; the live board reads ESPN's injury
   report (players listed Out or Doubtful).
4. **Market ratings** (`nbamodel/market.py`): team power ratings solved from earlier closing lines
   (version 2, below).
5. **Game model** (`nbamodel/model.py`): ridge regression for margin and total on the ratings'
   projection, rest, back-to-backs and missing players, refitted each season on earlier seasons only.
6. **Market blend**: projection = line + w × (model − line), with w measured on earlier seasons
   against closing lines. It is 0 today (below).

Data: sportsdataverse's [hoopR NBA data](https://github.com/sportsdataverse/hoopR-nba-data) (team
and player box scores, schedules) and the consensus closing lines it publishes (The Odds API, from
the 2020 restart on). No API key needed.

**Circa log (record only, Nov 30, 2026):** `oddsapi/circa_log.py` stores Circa Sports' and
Pinnacle's game lines (moneyline, spread, total) for the NBA and college basketball in
`docs/lines/circa/`, only when a line or price changes. It runs with every pre-tip update and both
daily board updates, at 6 credits a run. Nothing on the boards reads it: it is collected to compare
Circa with Pinnacle as the sharp reference (the football boards log Circa the same way). The Odds
API has no Circa history and no Circa player props, so this starts now.

## What it found (Nov 17, 2026)

### NBA: version 2, the market's own ratings

Version 2 adds what a book's line-maker starts from: **market-implied power ratings**
(`nbamodel/market.py`). Each day, every earlier closing spread and total is fit as home court plus
two team ratings, recency-weighted (30-day half-life), with the players who sat each game added back,
so each team's number is its full-strength rating as the market priced it. The game model blends it
with the box-score ratings, rest, back-to-backs and tonight's missing players.

Walk-forward, 2021 through 2026, 7,221 games, graded at the consensus close (`docs/nba/backtest.json`).
These are the current model's numbers, with lineup strength in it; the table here used to show
an earlier version (10.74, and a weight of −0.04):

| | Model | Closing line |
|---|---|---|
| Average miss on the margin | 10.67 pts | 10.49 pts |
| Average miss on the total | 14.85 pts | 14.25 pts |
| Picks the winner | 66.7% | 68.1% |
| Bet the model's side, every game | 50.4% (−3.7%) | |
| Model 3+ points off the close | 50.7% (−3.2%) | |

**It still trails the closing line, by 0.18 points a game.** The backtest gives the model a small
weight against the close on spreads (0.12 ± 0.07), but **the live board does not use it: the
weight is 0** (`pipeline.LIVE_SIDE_WEIGHT`, Dec 3, 2026). The backtest's lineup strength and
missing-player inputs know who actually played each game, which nobody knows before tip-off, so
that weight is not evidence the live model beats the line; this season's live record against the
spread was 41-47 on Dec 2. Where a line is posted the board's projection is the line, and the
model's own number is shown beside it. A backtest that only knows what the injury report said is
the test that could earn a weight. On the margin the model leans mostly on the market's ratings
(0.72) and a little on the box score (0.14). Totals are still anti-predictive (−0.13 ± 0.05): when the
model's total is off the close, the close is right more often. That is a real pattern, but
fading it hasn't been tested for a keep and it isn't on the board.

The close is the hardest number in sports betting: it already holds the injury news, the rest spot
and the sharp money. The data here has no opening lines, so the place a model like this usually wins
(early lines, before the market has moved) can't be tested yet. The pipeline now logs every ESPN line
it reads (`docs/lines/nba_lines.csv`), which also feeds this season's market ratings, since hoopR's
closing lines only arrive after the season.

### College: version 1

`cbbmodel/` covers men's Division I, built the way college power ratings are:

- **Opponent-adjusted efficiency and pace** (`cbbmodel/ratings.py`), the NBA engine solved directly
  from normal equations so 365 teams stay fast. Neutral floors carry no home court; home court is
  about 3.5 points.
- **A preseason prior**: each team starts at 85% of its final rating from last season...
- **...moved by roster turnover** (`cbbmodel/roster.py`): last season's value of every player on this
  season's roster, wherever he played (transfers count for their new team), against what the team
  produced last season. Losing your best players pulls the prior down; landing transfers pushes it up.
- **Early-season stretch**: the ratings run compressed in November, so the game model gets a fading
  second copy of them, plus back-to-backs (early-season tournaments) and rest.
- **Averaged with two other formulas** (`cbbmodel/blend.py`, Nov 23, 2026): a regression and
  gradient-boosted trees over the same inputs plus each team's four factors, recent point margin and
  Elo. The board's number is the average of the three. It misses the margin by about 0.02 points
  less a game (tuning 2019 and 2020-23 both better, `docs/cbb/formula_test.json`), with no change
  in the record against the spread.

Graded against ESPN's spread, which hoopR keeps in its play-by-play files for 2015-2023 and this
season (none for 2023-24 to 2025-26). Settings were chosen on 2016-2018; 2019-2023 is the holdout
(`docs/cbb/backtest.json`; this table updated from it Dec 4, 2026, fix A8: it had shown an earlier
run, 8.98 and a weight of 0.10).

| Home-court games, 2019-2023 (21,708) | Model | ESPN line |
|---|---|---|
| Average miss on the margin | 8.94 pts | 8.77 pts |
| Bet the model's side, every game | 10,748-10,578, 50.4% (−3.7%) | |
| Model 5+ points off the line | 557-485, 53.5% (+2.0%) | |
| Model 6+ points off the line | 322-267, 54.7% (+4.3%) | |

The model trails ESPN's line by about 0.17 points and does earn a small weight against it
(0.12 ± 0.03), the first positive weight either model has earned. By season it is 0.04 to 0.17,
positive all five years but under two standard errors in three of them (2019 0.13 ± 0.08, 2020
0.08 ± 0.07, 2021 0.17 ± 0.07, 2022 0.17 ± 0.06, 2023 0.04 ± 0.07). At the biggest disagreements it
has been over the 52.4% a −110 bet needs (6+ points: 54.7% ± 2.1%, about one standard error above
break-even): not a bet signal.

Two cautions. **Neutral-site games are left out of the table above.** In past seasons ESPN's file puts
some of their spreads on the wrong team (2022-23: 36 of 729 that can be checked), which made any model
look brilliant there (66% at 4+ points). They are graded on their own against the books' 11 AM line,
Pinnacle's or the US books' median (`neutral_games` in `backtest.json`; from Dec 31, 2026). On 3,992
neutral games, 2020-21 to 2025-26, the model misses by 9.06 points and the line by 8.94; at 6+ points
off the line it is 74-63 (54.0% ± 4.3), not a bet signal. And **this season so far the model trails ESPN by about three quarters of a
point** (1,019 home-court games in `backtest.json`: 10.35 against 9.61; weight against the line
−0.30 ± 0.10; every game against the spread 463-556, 45.4%): the line knows rosters better than last
season's numbers do.

So for now both boards show the model's number next to the market's for context, not as a bet signal.

## Tested and not kept: nearby crowd and short rest on neutral courts (college, Dec 31, 2026)

A neutral game gets no home court, and a back-to-back counts the same everywhere. Two additions, neutral games
only, were tested under the keep rule: a term for the team playing in its own state, and a separate short-rest
term (two forms). On the tuning seasons, 2018 to 2020 (1,786 neutral games), every version was worse on all
three measures, so the holdout, 2021 to 2026, was not read for them.

| Version, minus the current model (negative is better) | Average miss (now 9.057) | Squared miss | Brier (now 0.2008) |
|---|---|---|---|
| Nearby crowd | +0.0060 ± 0.0073 | +0.213 ± 0.165 | +0.00010 ± 0.00019 |
| Short rest, back-to-back | +0.0012 ± 0.0010 | +0.027 ± 0.023 | +0.00003 ± 0.00003 |
| Short rest, games in 3 days | +0.0033 ± 0.0029 | +0.080 ± 0.073 | +0.00008 ± 0.00009 |
| Nearby crowd and back-to-back | +0.0070 ± 0.0075 | +0.237 ± 0.171 | +0.00013 ± 0.00019 |

The fitted sizes changed sign from season to season. `experiments/cbb_neutral_rest_test.py`,
`docs/cbb/neutral_rest_test.json`. No board changed.

## What to try next

- **Opening lines** (running): both pipelines log every ESPN line they read with the model's number
  at that moment (`docs/lines/`, see `nbamodel/lines.py`). `python -m nbamodel.openers` grades the
  model against the first line logged for each game, and whether the line then moved toward the
  model (closing line value), in `docs/openers.json` every Monday. It needs a few weeks of games
  before the numbers mean anything.
- **College preseason**: recruiting rankings and transfer ratings; this season's two-week deficit
  says the roster prior is the weakest link.
- **NBA totals**: why the model's disagreements run the wrong way.
- **Player ratings** (plus-minus based, lineup-aware) for both leagues.

Every change follows the football boards' keep rule: written down before the run, better on every
measure on tuning and holdout seasons, at least one standard error on the holdout, and Ryan's
go-ahead before it goes on the board.

## Run it

```bash
pip install -r requirements.txt
python -m nbamodel.backtest          # the walk-forward backtest, about 2 minutes
python -m nbamodel.pipeline          # tonight's projections -> docs/feed/nba.json
python -m cbbmodel.backtest          # the college backtest, about 30 seconds
python -m cbbmodel.pipeline          # college projections -> docs/feed/cbb.json
python -m pytest -q
```

The **Update NBA and college boards** Action runs the projections twice a day in season (college
November to April) and the full backtests on Mondays. `docs/feed/nba.json` and `docs/feed/cbb.json` are the feeds the dashboards (rhyman7/nba,
rhyman7/cbb) will read.

**A missing model input stops the build (Dec 1, 2026; `nbamodel/guard.py`).** The downloads retry
four times and fall back to the last saved copy (`data._get`). If a step the game numbers depend on
still fails once the season is under way (NBA: impact ratings and lineup strength; college: missing
players and lineup strength), the pipeline exits non-zero with a "Build stopped" line, the Action
step fails and nothing is committed, so the last boards stay live and the run shows red. Before the
season's first games those steps fall back as they always have. Both leagues are built and committed
by the one Action, so a stop in either holds both until the next run (twice a day in season, or by
hand). Why: on the football boards a build that carried on without an input published numbers up to
2.7 points off. In the 34 runs before this none of these steps had failed. Not covered: the player
projection blocks, which are not game-model inputs and still skip with a line.

**When no injury list can be read (Dec 9, 2026; Ryan's option C; `injuryreport.for_build`).** It had not
happened in about 67 builds from Nov 18 to Dec 9, 2026, so this is insurance. Until now such a build went
out as if nobody was hurt, for the player numbers and for the game model's Model column alike, and could
log prop picks on those numbers. Now every list a build reads is saved (`docs/nba/injuries_last.json`), and
a build that can read none carries the saved list if it is under 18 hours old. The pages say "injury list
from 2:05 PM ET (could not be re-read)" and the feed says `"injurySource": "carried"` with `injuryAsOf`.
With nothing that recent the build uses full rosters and says so, as before. Either way that build logs no
prop picks. An empty ESPN list with no official report now counts as not read (it used to show as "injury
report read" with nobody out). The saved file also counts every build that had no fresh list. The pre-tip
loop is unchanged. 18 hours is a judgment, not a fitted value; a carried list can miss a player ruled out
since, or keep out one who has been cleared. Staged before-and-after: `experiments/nba_no_injury_list_before_after.py`.

**Injury list: ESPN, then the NBA's official report (Dec 2, 2026; `nbamodel/injuryreport.py`).** The
NBA build and the pre-tip updates read ESPN's injury list (three tries). If it can't be read, or comes
back empty, they read the NBA's official injury report through the `nbainjuries` package (needs Java;
both workflows install it, and carry on without it if the install fails), match its "Last, First"
names to athlete ids from this season's and last season's player box scores, and leave out G League
assignments and two-way players, as ESPN's list does. The feed's `injurySource` says which was used
(`espn`, `nba official report` or null). If neither can be read the build still runs with full rosters
assumed, as before, and the log now says so in capitals. The official report covers only teams with a
game in the next day or so. The injury list is read at both daily board updates and every 30 minutes
in the pre-tip loop (whenever a game tips within 3.5 hours, up to 11:30 PM Eastern; before Dec 4,
2026 only about 5 PM to 11:30 PM).

**NBA prop picks: labels and books (Dec 3, 2026; Ryan's choices 1A and 2B; `nbamodel/proppicks.py`).**
Through Dec 1 the 440 graded picks were 220-220 (−1.2% a unit): the cards said they would win 53.9%,
they won 50.0%, and the market's own no-vig chance for them was 49.7%. So the cards no longer say
"True prob", "Fair odds" and "EV per $1". They show **Blend** (30% model + 70% market, with both
parts), the price, and **Claimed edge**; the line above them gives the record with what the blend
said, what won and what the market said (`record.season.said`, `won`, `market`); and the blurb
quotes the backtest at the bars either side of the 3% a pick needs (`BACKTEST_NOTE`). Every book is
still shown. A pick at a book other than DraftKings or FanDuel is marked "Not your book" with the
best price at those two for the same bet (`my_price`, `my_book`, `my_edge`, from `oddsapi.props._best`'s
`mine_*` fields), and a **My books only** switch keeps the picks that clear the bar there, at that
price. The record is **not** split the same way: `record.by_books` splits picks by the book they
were logged at (the best price: DraftKings, FanDuel or Kalshi against any other), not by whether
they clear the bar at Ryan's own price, so it doesn't match the switch's list (fix G10 adds a record
at his own price). The blend and the 3% bar are unchanged;

**NBA prop picks: closing prices (fix B6, Dec 5, 2026; `nbamodel/prop_close.py`; records only).** The picks
stored no closing price, so closing line value couldn't be measured. Each pre-tip run now reads, for
games tipping within 35 minutes, the prices of every open pick once more: the same book at the pick's
line, Ryan's book, Pinnacle (line, prices, no-vig chance) and the US books' median close at the pick's
line, one row per pick in `docs/lines/nba_prop_closes.csv`, with CLV in points of chance (no-vig close
minus the chance the pick's price needed). The morning grade summarises it in `docs/nba/prop_picks.json`
(`clv`: mean, standard error and share that beat the close, against Pinnacle and the books, plus the
same-book price move). Since Dec 13, 2026 the page shows it (see below); picks before Dec 5 have no close
and are not backfilled.

**NBA prop picks shown as "Tracked props" (decision H-D4, fix H-D4a, Dec 13, 2026).** Through Dec 12
the picks were 413-424 (−27.75 units, −3.3% ± 4.1%), and at DraftKings, FanDuel or Kalshi's price they
closed 2.35 ± 0.26 points of chance worse than Pinnacle's no-vig close (86 picks, game-clustered; beat it
9%), overs and unders alike. So the board shows them as tracked props: no "Claimed edge" headline, the
market's chance beside the blend, the closing-price result in the note and record, and "Tracked props
(not picks)" in the matchup PDF. Everything behind them is unchanged and still logged. They show as picks
again only when `proppicks.release_stat` (CLV at his books' price, game-clustered) is above 0 by 1 SE
on 100+ picks with a close (`status` in `docs/nba/prop_picks.json`). Decision: CFB/NFL Model Project doc
`claude/fix-decisions.md`, H-D4.

**NBA tracked props stopped (decision I13, Dec 19, 2026).** Since Dec 19 they are not listed: nothing
for tonight on the board, and one line with no table in the matchup PDF. They are still logged, closed and graded, and the
section keeps its record and says why they stopped. They come back only if picks made after the stop
beat Pinnacle's close by more than 1 standard error over 100 or more picks with a close
(`proppicks.STOP_RULE`; CONVENTIONS.md, "Betting rules the boards follow").

**Small fixes from the outside review (Dec 3, 2026; `tests/test_small_fixes.py`, `tests/test_proppicks.py`).**
- **Vig on the prop picks is removed by the power method** (`proppicks.no_vig_power`, as football does):
  dividing each side by their sum overstated long underdogs by 1.6 to 2.4 points. Even prices are
  unchanged; fewer lopsided picks clear the bar.
- **A push counts in a pick's edge** (`propprob.edge`): on a whole-number line the edge is smaller by the
  chance of a push. No logged pick had a whole line.
- **Downloads** (`nbamodel/data._get`, `cbbmodel/data._get`) are written to `<name>.part` and renamed when
  whole, and a fall-back to the saved copy now prints a line.
- **College build:** `roster.prior_shift(strict=season)` and `lineup.history(strict=True)` raise when the
  live season's player box scores can't be loaded, and `cbbmodel/pipeline.run` passes that through
  `guard.required`: once the season is under way the build stops and the last board stays up. Before
  it they fall back as they always have. Earlier seasons are still skipped quietly.
- **Look-back scripts** (`experiments/backfill_5m_tests.py`, `cbb_segment_test.py`, `backfill_ml_test.py`)
  read each game on its last snapshot day only (`oddsapi/snapshots.last_day_per_event`): 117 NBA and
  551 college games were in the Pinnacle pulls on two days and were graded twice. The published
  results of those tests have not been re-run.
- **Left alone:** the NBA build still carries on with full rosters when no injury list can be read
  (Ryan's Dec 2 call, with the log line in capitals).
  **Changed Dec 9, 2026:** it now carries the last list read when that is under 18 hours old; see "When no injury list can be read" below.

**Prop lines: name matching and the game lookup (Dec 3, 2026; `oddsapi/props.py`; outside review F-12).**
`_norm` removed "jr." only with its period, so ESPN's "Michael Porter Jr." never met the feed's
"Michael Porter Jr": since Nov 20, players ending in "Jr." got a prop line in 55% of their games
against 93% for everyone else, and six regulars in none. It now folds accents, drops punctuation and
removes a trailing Jr, Sr, II, III, IV or V with or without the period, on both sides and for
Kalshi's lines. `event_ids` keeps the earlier game when the same two teams meet twice at one arena
inside the feed's list; the later one used to overwrite it.

**Kalshi on the prop picks (Dec 3, 2026; Ryan asked for it; `oddsapi/props.py`).** The Odds API
carries Kalshi's NBA player props only as alternate lines (probe:
`claude/kalshi-nba-props-probe-2026-12-03.md` in the project docs): points every 5 (4.5, 9.5, ...),
rebounds and assists every 2, threes every 1, both sides priced. Each prop read makes one more call
per game naming Kalshi alone (4 credits; the main read is 6). Kalshi is a place to bet, not part of
the consensus: the line and the market's no-vig chance still come from the sportsbooks. Where a
player's consensus line is one of Kalshi's rungs, its price after the taker fee (`kalshi_net`,
0.07 x price x (1 - price) per $1 contract) is kept as `kalshi_over` / `kalshi_under` and becomes
the best price, or the best at Ryan's books (now DraftKings, FanDuel and Kalshi), wherever it
beats what is there. Elsewhere there is no Kalshi price for the same bet. A pick at Kalshi is
logged and graded at the after-fee price. Nothing is known about the size available at a Kalshi
price. If the Kalshi call fails the picks are made without it.

**Who counts as out, game by game (Dec 3, 2026; Ryan's choice B; `pipeline.game_outs`).** The list
used to be applied whole to every game for the next three days, so a star resting one night of a
back-to-back was still counted out two days later (Philadelphia at Atlanta on Dec 4 sat 13 points
from its line). Now a listed player is out unless a check shows otherwise:
- **Tonight's games:** everyone listed Out or Doubtful. For a game tipping within 90 minutes, the
  build and the pre-tip updates read ESPN's game summary; a listed player in the posted starting
  five (both teams must show five) is counted as playing for that game, and the card says so.
  If the page can't be read or the lineups aren't posted, the list stands.
- **Later days:** a player ESPN expects back on or before the game's date (`details.returnDate`)
  is left off; a player with no return date, and everyone when the list came from the official
  report (which has none), stays out. The card says "Injuries as of today's report."
Both inputs follow the per-game list: missing players and lineup strength (`impact.today_by` fits
the ratings once). Return dates are estimates and are often the next game, so a player still hurt
can be counted as playing a day ahead until the list updates. Tonight's player projections still
use the whole list. Whether ESPN posts starters before tip has not been seen from here: the build
log's "injuries by game" line and the pre-tip log show when the check fires.

## When the boards are built, and the Watchdog

The NBA and college boards are built twice a day, at about 11 AM and 5 PM Eastern
(`.github/workflows/update-nba.yml`), plus a build 2 hours before any game those two don't cover
(fix C5, below). GitHub starts timed runs when it gets to them: in late
November 2026 they started 5 to 7 hours late, and from Nov 30 to Dec 2 they started 13 to 22 hours
late, so no board was built in the evening and no NBA prop lines were read for three nights. Three
things now cover that (Dec 2, 2026):

- **Watchdog** (`.github/workflows/watchdog.yml`, rules in `scripts/watchdog.py`): from 20 minutes
  to 4 hours after each scheduled time, if no build has been created and none is running, it starts
  one. It chains itself, like the football repo's Watchdog; set the repository variable
  `WATCHDOG_CHAIN` to `off` to stop it. It never edits files.
- **Props by time to tip** (`oddsapi.props.due`): a build reads a game's prop lines when the tip is
  no more than six hours away. The old rule was "4 PM Eastern or later", which a build that started
  at the wrong hour failed. Afternoon games now get props from the morning build.
- **Props backstop** (`scripts/props_backstop.py`, run by the pre-tip loop every 30 minutes): if a
  game tips within three hours and today's player log has no prop line for it, it starts one build,
  unless one is running or was created in the last 2.5 hours. Since Dec 4 it runs after the
  pre-tip loop's own props read (below), so it only fires if that read failed.

**The pre-tip loop reads props and freezes Past nights (fix C4, Dec 4, 2026).** The Dec 3 review
found Past nights graded on snapshots 6+ hours old (NBA 16 of 102 games, college 141 of 447) and
prop lines missing on Nov 30 and Dec 1, because both happened only inside a board build. Each
30-minute pre-tip run (`nbamodel/pretip.py`) now also:

- **freezes** every game tipping in its 3.5-hour window (`archive.freeze`, `frozenBy: "pretip"`):
  ESPN's line now (the board's source; free), the projection and win chance redone from it as the
  build does, and the model margin as the run updates it for the latest injury report and starting
  fives (Ryan's choice A). The model total stays the build's. College games in the same window are
  frozen with ESPN's line now and the college build's numbers. The last snapshot before tip is at
  most about 30 minutes old. A snapshot is only replaced by a newer one; `builtAt` says when the
  numbers the loop does not redo were built. Nights before Dec 4 stay as they were frozen.
- **reads prop lines** (`nbamodel/pretip_props.py`) for any game in the window with none in
  today's player log: the build's call (about 10 credits a game with Kalshi), at most once an hour
  per game, logged in `docs/lines/nba_props_reads.csv`. Lines go on the cards, the player log and
  the first-half log. Picks are made as the build makes them, unless either team's injury list has
  changed since the build's player projections (`feed.outIds`; Ryan's choice A): then the lines are
  logged and the picks held, with the reason in the reads log.

A board build and the loop can now write the same files; a clash is settled by
`scripts/resolve_clash.py` in the build (newer snapshot per game, else the build's copy), and the
loop redoes its run from the build's commit. What the loop still cannot fix: a game it never sees
before tip (it starts only after a successful evening build, and runs about 5:30 to 11:30 PM
Eastern), which is fix C5.

**NBA injury source probe (Dec 2, 2026; by hand).** `experiments/nba_injury_source_probe.py` and the
**NBA injury source probe** Action check whether the NBA's official injury report can be fetched from
a GitHub runner and how well its player names match ESPN's, as a possible fallback for when ESPN's
injury list can't be reached. It writes only `experiments/out/nba_injury_source_probe/` and feeds
nothing. NBA.com's terms limit reuse of its materials; the report's own terms have not been read.


**The schedule follows tip times (fix C5, Dec 4, 2026).** The Dec 3 review found games tipping before
their first build of the day: on Nov 23, 5 of 10 (the first build ran at 7:47 PM ET); on Nov 29, 4 of
10 afternoon games; and builds at odd hours (Dec 1, 1:40 and 5:47 AM ET, GitHub's timed runs hours
late). Since then:

- **Tip slots** (`scripts/watchdog.py`): each Watchdog check reads ESPN's NBA and college
  scoreboards for today and tomorrow (free). A game counts as covered when a build starts 6 hours
  (the props window) to 90 minutes before its tip. The two daily builds stay; for the earliest game
  they don't cover, a slot is added 2 hours before its tip (not before 7 AM ET), and so on. Examples:
  a Sunday with college at noon and NBA at 1, 3:30, 6, 7, 9 and 10:30 PM adds 10 AM and 4 PM; a
  weekday 7 PM slate adds nothing; a holiday tournament at 10 AM, 11 AM and 12:30 PM plus a Hawaii
  game at 11:59 PM adds 8 AM and 9:59 PM. The Watchdog starts a tip slot's build at its time and
  watches it for 90 minutes. A build within 30 minutes after a slot counts only for that slot, so a
  10 AM build doesn't stand in for the 11:07 one. If ESPN can't be read, only the two daily slots are
  watched, as before.
- **Timed runs ask first** (`watchdog.py --gate`, the `gate` job in `update-nba.yml`): a cron run
  builds only if a slot is open (from an hour before it) and no other run was created for it. A
  build started by hand, by the Watchdog or by the props backstop always runs, and if the check
  itself fails the build runs.
- **The pre-tip loop follows the games** (`pretip.yml`, `watchdog.py --loop-due`): it starts after
  any successful build when a game tips before the loop's end time plus 3.5 hours, and each
  30-minute step (pre-tip run, Circa log, props backstop) works only when a game tips within 3.5
  hours. Before, it waited for the 5 PM build, so afternoon games had no injury re-reads, props reads
  or Past nights freezes. A loop ends by 11:30 PM ET or after 5 h 40 min; the next build's loop waits
  in the concurrency queue. Side effect: an evening step with no game within 3.5 hours no longer logs
  Circa lines.
- **Cost:** a tip-slot build reads props for NBA games within 6 hours of tip (about 10 credits a
  game with Kalshi) and the Circa log (6 credits); an afternoon loop adds 7 credits per working step.
  On a full weekend day about 200-300 credits more, on a weekday evening slate nothing.

## The value board

GitHub Pages serves this repo from its root: `index.html` is the hub (rhyman7.github.io/bb-value-board/),
and `docs/nba/` and `docs/cbb/` are the boards, drawn in the browser by `docs/board.js` from
`docs/feed/*.json`, `docs/*/backtest.json` and `docs/openers.json`. The workflow only has to update
those JSON files. The boards open with a warning that the models don't beat the market, and the
warning's numbers come from the latest backtest. There is no bet list until the opening-line test
or a model change passes the keep rule.

## Situational spots (college)

`cbbmodel/spots.py` flags letdown spots (last game within 7 days was a win as a 5+ point underdog
or over a rival), lookahead spots (favored by 5+ with a top-25 or rival opponent next within 5
days), second straight road games within 4 days (and ones that change time zone), road games 2+
time zones from home, and home underdogs in rivalry games (same state, met in 8+ seasons). The
backtest tests each against ESPN's line on 2016-18 and 2019-23 and writes the result to
`docs/cbb/backtest.json` under `spots`. None held up in both periods by more than its standard
error, and adding them to the game model changed the holdout miss by under 0.01 points
(`python -m experiments.cbb_spots`). Only the long road trip (2+ time zones from home) is in the
model, as a small adjustment Ryan asked for on 2026-11-17: it pointed the same way in both periods,
though within one standard error. With it the 2019-23 holdout miss is 8.97 (was 8.98) against
the line's 8.77, and ATS every game 49.7% (was 49.6%). The college board lists them on
each game card for context. Tempo and opponent-adjusted efficiency are already the base of the
ratings.

## Moneylines

`python -m experiments.moneyline` backtests the models' win probabilities against moneylines and
writes `docs/moneyline.json`, which the boards show under Model record. hoopR has no moneylines, so
the market's win probability comes from the closing spread (a logistic fit on earlier seasons) with a
standard 4.5% hold. Neither league makes money: the market's win probability is more accurate (Brier
NBA 0.203 vs model 0.208, college 0.174 vs 0.178) and every edge threshold loses after the hold.
ESPN's moneylines are logged with the spreads from 2026-11-17 (`home_ml`, `away_ml`,
`model_win_prob` in `docs/lines/*.csv`), and `openers.py` grades the model at those real prices.

## Matchup report PDFs

`python -m reports.matchup_pdf` builds a nightly NBA and college matchup report, in the style of the football
weekly reports: the slate with projected spreads and totals, best overall matchups, top projected scorers, and
a section per game with good and tough spots (defense vs the player's position and his projection against his
season average), team stats and, for the NBA, a projected box score. It reads `docs/feed/` and the dashboards'
`data/data.json`, and writes `docs/reports/<league>/<date>.pdf` plus `latest.pdf`. The **Matchup report PDFs**
workflow runs it after every board update. These are projections, not picks.

## One site: the dark look and the shared bar (Nov 26, 2026)

The boards wear +EDGE's dark look: every colour is a token at the top of
`docs/board.css` (graphite page `#131416`, panels `#1b1d21`, text `#f2f1ee`, good `#4ade80`, bad
`#f87171`), always, no longer following the device's light or dark setting; the hardwood stays. A
`@media print` block puts the light colours back, so the matchup report PDFs are unchanged.
Headings are condensed Archivo. With the shared bar on (`html.wgb-shell-on`) the board's name and
its link to the other board (`li.xboard`) are hidden, since the bar's basketball row has both; the
board's own row of section links stays.

## The shared page frame (Nov 28, 2026)

Step 6 of the one-page-frame plan (Project doc `claude/plan-one-page-frame-2026-11-28.md`; rules
in rhyman7.github.io's `DESIGN.md`, styles in `/site.css`, which every board page links before
`board.css`). The rules are the last block of `docs/board.css` and are **screen only, so print is
unchanged** (checked page by page for both boards, Players and Past nights).

- Pages sit at the site's width (1280px) and left edge and open with the title block: a section
  label (`wgb-eyebrow`, "Basketball · NBA" or "Basketball · College", hidden in print), the
  title on one line at 48px (28px on a phone), one sentence, the update stamp.
- The board's own section links (`.bar`) are the row under the title, not above it (CSS `order`;
  the markup order is unchanged), and still stick to the top while scrolling.
- Section headings are 24px at normal width. The condensed type stays on the game cards.
- Each `<h1>` keeps its `<br>` for print, with a space before it so the title reads right on one
  line on screen.
- **The sweep (step 7):** browser tab titles are "Page · +EDGE" in sentence case
  (the game page's title is set in `docs/game.js`), and the page titles themselves are sentence
  case ("NBA value board", "Player projections", "Past nights"). The capital letters are the only
  change to print.
- **The sweep, round 2 (Nov 28, 2026):** labels and notes are never under 13px and, on a phone,
  switches, sort buttons, search boxes and "Show more" buttons are 44px tall (last block of
  `docs/board.css`, screen only; print compared and unchanged). The small numbers under a
  projection keep their size. Back to top comes from the shared `site-bar.js`.

## The +EDGE look on the boards (Nov 30, 2026)

Ryan approved the basketball mockup ("Basketball, in the +EDGE look"; copy at
`redesign/basketball/mockup.html` in the project files). `docs/nba/index.html` and `docs/cbb/index.html`
load the bar script with `data-look="edge"`, plus `docs/board-edge.css`, `docs/board-edge.js` and the
dashboard's `teamcolors.js` (`/nba/teamcolors.js`, `/cbb/teamcolors.js`) for team colours. College colours
come with the college dashboard's 5 MB data file, which the board does not load, so college chips are
plain. **Screen only, and print is unchanged**: both boards were printed and compared page by page with
`main` and are identical.

- The warning stays first, as a verdict card, word for word.
- **Games:** `board.js` still draws its cards (they print, `.eb-print-only` on screen); beside them each
  game gets a card with each team's win chance (from the card's projection since Dec 3, 2026, so the market
  spread while the NBA spread weight is 0; see "The win chance on the cards"), the market spread and the model's on one track,
  the gap in words, who is out, and the situational tags.
- **King of the Court** shows each player's chance as a bar (the table prints). The **Not proven** note
  and the record stay.
- **Prop picks** (shown as **Tracked props** while `status` is "tracked", decision H-D4: Blend, Market and Price, no claimed edge) are cards with **Blend**, Price and **Claimed edge** (`edge`), the model and market
  chances that make up the blend, and the season record with a **Not proven** tag; the table prints. (Until
  Dec 3, 2026 the cards said True prob, Fair odds and EV per $1; see "NBA prop picks: labels and books".)
- Sharp-price spreads, team ratings, model record, the opening-line test and softer markets fold under
  "More on the board" on screen (`.eb-shut`); a section link in the bar opens its fold.
  Sharp-price spreads quote the past-lines row for the 2% bar in use (39 bets, +2.5% ± 15.4%), mark a
  flag at a book other than DraftKings or FanDuel "Not your book", and split the record by where Ryan
  bets (fix H22, Dec 14, 2026). Since Dec 22, 2026 (decision I17) they are labelled tracked, not bets, and
  the record leads with each flag's value at Pinnacle's close.
- Nothing new is worked out: the cards read the same feeds `board.js` already reads.

### The rest of the basketball pages (Nov 30, 2026)

Ryan approved the mockup of the last pages ("The 17 pages left, in the new look"; copy at
`redesign/rest/mockup.html` in the project files). The Game, Players and Past nights pages of both boards
load the bar with `data-look="edge"`, `docs/board-edge.css` and `docs/pages-edge.css`/`pages-edge.js`
(the NBA game page also loads `/nba/teamcolors.js`; college chips stay plain). Everything the script adds
has the class `pe-x` and is hidden in print; `pe-hide` marks what it replaces on screen, which still
prints. Print was compared page by page with `main` and is identical.

- **Game:** both teams as chips with the model's win chances as one bar, the numbers table as three
  tiles, and each team's last ten as a W/L strip over its table.
- **Players:** a season average under a projection turns green (projection a point or more above it)
  or red (a point or more below).
- **Past nights:** a bar under each record tile with the 52.4% break-even marked, and the nights as a
  column chart of wins and losses against the spread (a column opens its night, like the table).
- **The landing page** (`index.html`) has no league logos (Ryan's no-logos rule; the NCAA and NBA logos
  and `img/` were removed Nov 30, 2026, so this also changes print). On screen the warning is a card
  with a **Not proven** tag and each league card shows its record against the spread from
  `docs/archive/*/index.json`, an "Open the board" button and grouped links (built from the card's own
  list, plus Players and Past nights).

## Matchup grades (Nov 30, 2026)

`nbamodel/matchup.py` grades how tonight's defence treats each regular in points, rebounds, assists
and threes, as a % against his own normal and in SD across every regular against every defence:
players at his position (G / F / C) against this defence, narrowed to players in his third of the
league for that stat, his own games against them, and the game's pace. Samples are shrunk by expected
counts, so a few hot shooting nights can't make a grade. Page: `docs/nba/matchups.html` (tonight's
Best / Toughest list and a page per player), feed `docs/nba/matchups.json`, built by the pipeline on
every run.

Pre-set test (CFB/NFL Model project docs `claude/plan-nba-matchup-grades-2026-11-30.md` and
`claude/nba-matchup-grades-test-results-2026-11-30.md`; script `experiments/matchup_grade_test.py`, results
`docs/nba/matchup_grade_test.json`): not kept under the rule. Points and rebounds passed three of four
measures (more accurate projections, better prop chances than without; still behind the books).
**Applied provisionally (Ryan's call, Nov 30, 2026):** today's points and rebounds projections are
multiplied by grade ** 0.15 (`matchup.APPLY`), so the Players page, prop picks and King of the Court
use them. Assists and threes are unchanged and their grades are display only. Recheck on the full
2026-27 season; to switch it off, empty `APPLY`. On the Best / Toughest list the grades are labelled
**Descriptive only** (fix A7, Dec 4, 2026: live cards show no measurable link to results, correlation
about 0 ± 0.07 on 820 cards); the per-player page still carries a **Not proven** tag.

### College matchup grades (Dec 16, 2026)

`cbbmodel/matchup.py` runs the same grades on Division I box scores for today's college games, built by
`cbbmodel.pipeline` after the player projections: feed `docs/cbb/matchups.json`, page
`docs/cbb/matchups.html` (Stats · CBB). What differs is set in an `nbamodel.matchup.Kit`: 200 team
minutes, regular season and postseason, guards against forwards/centers (college box scores list few
centers), defence ranks among Division I teams, no shot zones or play types, and **display only**:
nothing feeds the college projections (no college test). The chance at each rung uses the NBA's prop
spread (`propprob`), since college has no fitted one; college has no player prop lines to compare. About
90 seconds a build. Ryan asked for it Dec 10 and approved the mockup Dec 16 (Unfinished audit tracker U9).

### Shot zones (Nov 30, 2026)

`nbamodel/shotzones.py` reads hoopR's ESPN play-by-play: every field-goal attempt this season, put in
one of 10 zones (at the rim, paint, mid-range left / middle / right, corner 3s, wing 3s, top 3; left and
right as the shooter faces the rim, by ESPN's shot-chart sides). The matchup feed gets each player's
zones (shots a game, share, FG%, points per shot, last 10) and every defence's FG% allowed and shots
allowed a game per zone, with ranks. **Shot-zone fit** (his mix at this defence's zone FG%, shrunk
toward the league with 150 attempts, against the league's) is shown under "What adds up" labelled
**not in the grade**: adding it needs its own pre-set test (plan: CFB/NFL Model project doc
`claude/plan-nba-shot-zones-2026-11-30.md`).

### Threes opponent adjustment from attempts (Nov 30, 2026)

NBA threes projections use the opponent's three-point **attempts** allowed a game against the league's
(shrunk with 10 games, weight 1), not threes made, which carry the shooting luck. Pre-set test passed
(CFB/NFL Model project docs `claude/plan-nba-threes-attempts-opponent-test-2026-11-30.md` and
`claude/nba-threes-attempts-opponent-test-results-2026-11-30.md`; script
`experiments/threes_attempts_opp_test.py`). Provisional; recheck on the full 2026-27 season. College
unchanged. Off switch: `State.threes_by_attempts` in `nbamodel/players.py`.

### Prop Ladder sweet spot with the model agreeing (Nov 30, 2026): not kept

Pre-set test (CFB/NFL Model project docs `claude/plan-nba-sweet-spot-model-agrees-test-2026-11-30.md` and
`claude/nba-sweet-spot-model-agrees-results-2026-11-30.md`; script `experiments/sweet_spot_model_agrees_test.py`,
output `docs/nba/sweet_spot_model_agrees_test.json`). Taking Prop Ladder's NBA sweet-spot plays only when the
model's own chance also beats the price (the version chosen on 2023-24 and 2024-25, +1.7% ± 2.0%) returned
−6.7% ± 2.2% on 2025-26, worse than the plays it dropped (−2.5%). No piece passed; every version lost on the
holdout. Nothing on the board, Prop Ladder or the hourly report changed.

## Bet-time tests of the two hindsight inputs (Dec 3, 2026)

From the outside review (Dec 2). Plans and amendments were written before any scoring (Project docs
`claude/plan-nba-bet-time-weight-test-2026-12-03.md`, `claude/plan-cbb-roster-prior-bet-time-test-2026-12-03.md`
and their amendments). Nothing on the boards changed. Result files: `experiments/out/nba_bettime/`,
`experiments/out/cbb_roster_prior/`.

### NBA: no weight earned against the closing line (`experiments/nba_bettime_test.py`)

The backtest's lineup-strength and missing-player inputs know who played. Version A rebuilds lineup
strength the way the live board does (the last five games' rotation, nobody taken out) and sets missing
players to zero. One weight per piece is fitted on 2021-23 and held at zero or above.

| Version | Piece | Weight fitted on 2021-23 | Result |
|---|---|---|---|
| Current (knows who played) | Spread | 0.112 ± 0.089 | Fails tuning: 2 of 4 (average miss +0.0004, bets at 2+ points 708-651, -0.5%). Holdout 2024-26, shown for reference: no measure better by 1 SE |
| Current | Total | -0.196 ± 0.071, held at 0 | No weight |
| A (rotation only) | Spread | -0.000 ± 0.066, held at 0 | No weight; the holdout was not read |
| A | Total | -0.110 ± 0.067, held at 0 | No weight; the holdout was not read |

**Not kept. The live spread weight stays 0** (`pipeline.LIVE_SIDE_WEIGHT`). Even with hindsight the model does
not beat the closing spread on any measure by one standard error. Version B (players the official injury
report listed Out or Doubtful an hour before tip, `experiments/nba_report_outs.py`) **was not run**: the
report reader crashed on GitHub's runners after about 15 minutes on every attempt, so no season's inputs
were completed. It sits between A and the current version in what it knows.

### College: the roster prior at bet time is a trade-off, nothing kept (`experiments/cbb_roster_prior_test.py`)

`roster.py` reads a season's roster from the whole season's box scores. A uses only players seen in the
team's earlier games; B the same from a team's fourth game. Both took `carry` 0.95 and `roster_k` 0.45 from
the 2016-18 grid. Candidate minus no roster prior (N), the board's blended margin; negative is better
except bets.

| | Average miss | Squared miss | Average miss Nov-Dec | Bets at 3+ points, Nov-Dec, units per game |
|---|---|---|---|---|
| A, tuning 2016-18 | -0.0159 | -0.269 | -0.0297 | -0.0047 (worse) |
| B, tuning | -0.0153 | -0.259 | -0.0297 | +0.0201 |
| B, holdout 2019-23 | -0.0136 ± 0.0035 | -0.475 ± 0.089 | -0.0255 ± 0.0080 | -0.0017 ± 0.0091 (not better) |
| Current full-season roster, holdout (reference) | -0.0111 ± 0.0036 | -0.331 ± 0.091 | -0.0278 ± 0.0086 | -0.0031 ± 0.0085 |

- **A: not kept** (3 of 4 on tuning, so the holdout was not read).
- **B: trade-off, 7 of 8.** More accurate than no prior on every miss measure (3 to 5 standard errors on the
  holdout); no better as a bet against ESPN's spread.
- The hindsight in the current roster did not flatter the backtest: the bet-time version is as accurate.
- After the fact, not part of the rule: A and B changed `carry` as well as the roster, and N did not. Against
  no roster prior at the same `carry` 0.95, B's holdout gains are -0.0041 ± 0.0033, -0.192 ± 0.083,
  -0.0094 ± 0.0076 and bets +0.0093 ± 0.0082. So about two thirds of B's gain over N came from `carry`.
  2024-26 (no ESPN spread; reported only): average miss -0.0156 ± 0.0044.
- The day-by-day code reproduces the board's backtest when given the whole season (largest difference 3e-14).

### The win chance on the cards (Dec 3, 2026): not kept under the rule; NBA applied provisionally (Ryan's call) (`experiments/win_chance_scale_test.py`)

Plan and amendments: Project docs `claude/plan-basketball-win-chance-scale-test-2026-12-03.md` (+ amendments);
results `claude/basketball-win-chance-scale-results-2026-12-03.md`, `experiments/out/win_chance_scale/`.
The cards compute the win chance from the raw model margin with a fixed scale (7.0 NBA, 6.5 college).
Fitted walk-forward the scales land at 7.0-7.45 and 6.4-6.5, so the scales are fine. **NBA: a trade-off, 5 of
6** for each version that reads the card's own projection instead of the raw margin: holdout 2024-26 Brier
-0.0027 to -0.0030 (about 3 SE), log loss -0.0061 to -0.0067, largest calibration gap not better by 1 SE.
**College: not kept** (the card already shows the model margin; the fitted scale changes nothing).
Nothing on the cards changed.

**Applied Dec 3, 2026 (Ryan's call, provisional):** the NBA win chance on the cards is read from the card's
projection (`pipeline.WIN_FROM_PROJECTION`, `win_fields`). While the live spread weight is 0 that is the market
spread, and the cards say so. Each game also carries `model_win_prob` (the raw model's chance) and `win_prob_from`
(`market`, `blend` or `model`). Anything labelled as the model's still reads the raw model: the Model column of the
moneyline row, "Model's fair price", the line log and the opener record's moneyline section. College is unchanged.
(Dec 22, 2026, review item I16: the fair price came off the NBA cards and game page. The model's own chance is shown
small under each team instead.)
Recheck: `data/whats_live.json`, `nba-win-chance-from-projection`.

### College: bet the model's side at the first logged line (Dec 4, 2026, fix E10): not kept (`experiments/cbb_bet_at_open_test.py`)

Plan: Project doc `claude/plan-cbb-bet-model-at-open-2026-12-04.md`; results
`claude/cbb-bet-at-open-results-2026-12-04.md`, `experiments/out/cbb_bet_at_open_test.json`. One unit at -110 on the
model's side of the first spread in `docs/lines/cbb_lines.csv`, at 0+, 2+, 3+ and 4+ points off it. **No version
passed tuning, so the holdout (Dec 4 - Jan 10) is not read.** On 617 games (Nov 17 - Dec 1): the line does move
toward the model (+0.34 ± 0.09 pts at 0+, 62% of moves), but that move is worth about 1.1 pts of cover chance and the
vig needs 2.4: CLV after vig -1.32% ± 0.26% (0+) to -1.24% ± 0.31% (2+); return -6.3% ± 3.9% (299-310) at 0+,
-5.2% (2+), -12.8% (3+), -8.9% (4+). Totals (reported only) show no move toward the model. Nothing changed on the board;
the board keeps the model as context only.

### College: market-implied team ratings (Dec 22, 2026, review item I21): passed, 12 of 12, not switched on (`experiments/cbb_market_ratings_test.py`)

Rule set before the run (Project doc `claude/plan-i21-cbb-market-ratings-test-2026-12-22.md`; results
`claude/i21-cbb-market-ratings-results-2026-12-22.md`). Each team's strength is solved from earlier home-court lines
(ESPN's, else the 11 AM consensus), as `nbamodel/market.py` does for the NBA, and used once both teams have 5+ lined
home-court games this season. Three versions; B was chosen on 2018-19 (120-day half-life, last season's lines at half
weight, fed to all three formulas). Candidate minus current, all Division I games, SE clustered by date:

| | Games | Average miss | Squared miss | Win-chance Brier | Average miss, Nov-Dec |
|---|---|---|---|---|---|
| Tuning 2018-19 | 11,142 | −0.018 ± 0.005 | −0.40 ± 0.12 | −0.00044 ± 0.00016 | −0.013 ± 0.007 |
| Holdout 2020-23 | 20,461 | −0.027 ± 0.005 | −0.72 ± 0.10 | −0.00044 ± 0.00013 | −0.032 ± 0.008 |
| Holdout 2024-26 | 17,234 | −0.015 ± 0.005 | −0.43 ± 0.11 | −0.00034 ± 0.00013 | −0.023 ± 0.009 |
| 2026-27 to date (reported) | 2,149 | −0.006 ± 0.019 | −0.36 ± 0.46 | +0.00005 ± 0.00057 | same games |

The gain is real but small (8.986 to 8.959 on 2020-23), and it is not an edge: the model still misses by more than the
line, and its record 3+ points off the line stays at 50.6-51.6%. Ryan chose to log it first (Dec 22, 2026): the code is
`cbbmodel/market.py`, switched off (`MARKET_RATINGS = False`), with the shadow column `cbb-market-ratings`. The decision
to go live comes after the Apr 19, 2027 rechecks.

### NBA totals running high (Dec 5, 2026, fix E7): not kept (`experiments/nba_totals_level_test.py`)

Plan: Project doc `claude/plan-nba-totals-bias-2026-12-05.md`; results `claude/nba-totals-bias-results-2026-12-05.md`,
`experiments/out/nba_totals_level/results.json`. The live model total ran 5.7 pts above the line because the live
board has had **no market ratings all season** (150-game gate in `market.MIN_THIS_SEASON`; hoopR has no 2026-27 closes
and the ESPN line log only started Nov 18), so every live total used the fallback `total_base`, which carries earlier
seasons' scoring level (the backtest shows the same in early 2021-22: +5.7 vs the close). Six versions added a
this-season level from earlier games' results (B) or closing totals (C), K = 25, 100 or 400. **None was better on all
6 tuning measures (2021-23), so the holdout was not read.** Every version made the average miss worse overall (+0.014
to +0.037 pts) because the level hurts once market ratings exist; on the 462 tuning games without market ratings B25
cut the miss from 16.32 to 15.62 (reported only, not judged). The model total stays hidden (decision 0.4); nothing
changed on the board.

### NBA market ratings from early in the season (Dec 5, 2026, fix C8)

Plan: Project doc `claude/plan-c8-nba-market-ratings-early-2026-12-05.md` (Ryan chose option A2). The live market
ratings never started in 2026-27: they need 150 of this season's games with a close, the backtest gets them from
hoopR's closes from opening night, and live only had the ESPN line log, which started Nov 18 (101 counted games on
Dec 5). Two changes, both input fixes, not model changes:
- **Backfill:** `oddsapi/nba_backfill.py` (by-hand Action **NBA early-season lines backfill**) saves the Odds API
  consensus spread and total 10 minutes before tip for the 210 played games the log missed (133 tip times, 2,660
  credits) to `docs/lines/nba_lines_backfill.csv`; `live_market` reads it after hoopR's closes and the log.
- **Bug:** `live_market` filled missing totals with `known.lt`, which is pandas' `DataFrame.lt` method, not the
  logged-total column. Every logged total became a method object, so the first solve after the gate opened (about
  Dec 14-16) would have crashed the NBA build. Now read with brackets; `tests/test_nba_backfill.py` covers it.
What it changes once the backfill has run: the model margin shown beside the line, the model's win chance and a
"Market's view of the teams" line on game pages. The board's projection, totals and shown win chance (the market's)
and the player projections and prop picks don't change. It barely moves the hidden model total (about −0.5 pts),
so it is not the fix for the totals bias (see E7). The build log and the feed's `marketRatingsGames` show the count.

### NBA impact ratings refitted every game day (Dec 14, 2026, plan T5): trade-off, waiting (`experiments/t5_impact_refit/run.py`)

Impact ratings (lineup strength) are refitted every 14 days from opening night, live and in the backtest, so a
game can miss up to 13 days of games (on Dec 14 the board used ratings through Nov 30). Refitting before every
game day (`impact.REFIT_EVERY_DAY`), paired by game, SE clustered by day (negative = better):

| | Games | Margin RMSE | Margin MAE | Win-chance Brier |
|---|---|---|---|---|
| Tuning 2017-20 | 4,747 | +0.009 ± 0.012 | +0.006 ± 0.011 | +0.00043 ± 0.00033 |
| Holdout 2021-26 | 7,221 | −0.010 ± 0.010 | −0.020 ± 0.010 | −0.00047 ± 0.00029 |

Mixed, so it waits switched off (`whats_live.json` row `nba-impact-refit-daily`); its shadow column logs the
board with it on, and the 2026-27 recheck decides it. It would move the model's own margin and the win chance on
games with no line, not the line shown, the picks or player props.

### NBA projected minutes when teammates are out (Dec 17, 2026, Master tracker M1): trade-off, 4 of 12, closed (`experiments/nba_minutes_allocation_test.py`)

Plan: Project doc `claude/plan-nba-minutes-allocation-test-2026-12-16.md`; results
`claude/nba-minutes-allocation-test-results-2026-12-17.md`, `docs/nba/minutes_allocation_test.json` (run twice,
identical). Lead: with 35%+ of a team's usual minutes out, the players left were projected about 22 minutes and 17
points short as a team. Three versions added one term to the minutes fit (zero when nobody is out): A e x
miss_ratio², B e x max(0, miss_ratio − 0.20), C miss_ratio alone (a flat share). On tuning (2021-23, 61,834
absence player-games) only C moved minutes much: MAE −0.024 ± 0.002 (A −0.0005, B −0.0002); C was taken to the
holdout. Candidate minus board, absence player-games (negative = better):

| | Points | Rebounds | Assists | Threes |
|---|---|---|---|---|
| MAE, tuning | +0.0013 ± 0.0010 | +0.0013 ± 0.0004 | +0.0022 ± 0.0002 | +0.0023 ± 0.0001 |
| MAE, holdout 2024-26 | +0.0028 ± 0.0010 | +0.0009 ± 0.0004 | +0.0024 ± 0.0002 | +0.0022 ± 0.0001 |
| Brier at DK/FD main line, holdout | −0.00072 ± 0.00009 | −0.00039 ± 0.00007 | −0.00027 ± 0.00007 | −0.00014 ± 0.00005 |

4 of 12: a trade-off. C halves the big-absence team gap (0.35+: 22 → 10 minutes, 17 → 12 points) and helps
points, rebounds and assists in that band, but adds minutes in the far more common small absences, so the stat
misses get slightly worse overall. The Brier gain is all calibration (reliability); the books stay well ahead
(points 0.2495 against 0.2615). Nothing changed on the board. **Closed by Ryan (Dec 17, 2026): not waiting, no switch
or shadow column; don't re-test unless he asks.**

### NBA prop picks priced from the market's no-vig, or a capped blend (Dec 5, 2026, fix E8): trade-off, 5 of 6 (`experiments/e8_books_price_nba.py`)

Plan: Project doc `claude/plan-e8-books-price-props-2026-12-05.md` (football pieces in rhyman7/fb-value-board);
results `claude/e8-books-price-props-results-2026-12-05.md`, `experiments/out/e8_books_price_nba.json` (run twice,
identical). The prop-pick chance today is 0.3 x model + 0.7 x the market's no-vig. Versions: **A** the market's no-vig
alone (power method on the median prices); **B** A moved 20% toward the model, at most 3 points. Past props 2024-25
and 2025-26 (3,571 at the consensus line; 94.9% of quoted player-nights matched a projection). Brier, version minus
current: all stats 2024-25 A -0.00007 ± 0.00068, B -0.0004 ± 0.0004; 2025-26 A -0.0018 ± 0.0011, B -0.0014 ±
0.0009; points, rebounds and threes better for both; **assists worse for both** (A +0.0010 ± 0.0010, B +0.0004 ±
0.0006). 5 of 6 each, so neither went to the holdout; a trade-off, which Ryan closed on Dec 5 (not waiting; no January
row; don't re-test unless he asks). The model alone is far
worse (+0.0085 ± 0.0016). Nothing changed on the board; picks stay 30% model, 70% market.

### Play types and shot types (Dec 10, 2026)

`nbamodel/playtypes.py` works out play types (transition, putback, cut, post-up, drive, off the dribble,
spot-up) and jumper types (catch and shoot, pull-up) from ESPN play-by-play, per player and allowed by
each defence with ranks, for the matchup page's "Play types and shot types" card. NBA.com's own play
types and defender matchups can't be read: stats.nba.com doesn't answer from GitHub's servers (probe
Dec 10, 2026). Display only. Plan: CFB/NFL Model project doc `claude/plan-nba-play-types-2026-12-10.md`.

### NBA arena scorekeepers and assists (Dec 29, 2026): the habit carries over, but far less since 2021-22; no prices yet (`experiments/nba_arena_scorekeepers_check.py`)

A read-only persistence check with no prop price, so nothing can be kept from it. Pre-set rule: CFB/NFL Model project doc
`claude/plan-nba-arena-scorekeepers-check-2026-12-29.md`; results `claude/nba-arena-scorekeepers-check-results-2026-12-29.md`.
Nothing on the boards changed. For each visiting team-game: assists per made field goal, minus that visitor's rate in its
other road games that season. An arena's effect is the mean of that over its visitors. The candidate predicts it from the
arena's last two seasons (K 41, chosen on tuning).

| | Visiting team-games | Squared error, candidate minus no arena effect |
|---|---|---|
| Tuning 2016-17 to 2020-21 | 5,727 | −0.00049 ± 0.00014 (5.5% of 0.00884) |
| Holdout 2021-22 to 2025-26 | 6,139 | −0.00012 ± 0.00006 (1.5% of 0.00779) |
| 2026-27 to date (reported) | 476 | +0.00017 ± 0.00016 |

Carry-over of an arena's effect against all its earlier seasons: +0.40 ± 0.04 on 300 arena-seasons, so the rule is met
and the idea may go on to a lines step. But the carry-over was +0.56 ± 0.08 in 2016-17 to 2020-21 and +0.06 ± 0.10 in
2021-22 to 2025-26: old habits no longer predict, and only recent seasons do (the all-seasons version was worse than
no effect on the holdout). Over the holdout, visitors were credited about 1.7 fewer assists a game in Indiana, 1.6 in
Houston and 1.4 in Boston, and about 1.1 more in Denver. Home teams' assists (+0.37 ± 0.04) and visitors' blocks
(+0.29 ± 0.08) carry over too. Whether assists prop lines already allow for it is untested.

### NBA arena scorekeepers, the lines step (Dec 29, 2026): a trade-off, 2 of 3; the lines miss a little of it, not enough to beat the price (`experiments/nba_arena_assists_lines_check.py`)

Pre-set rule: CFB/NFL Model project doc `claude/plan-nba-arena-assists-lines-check-2026-12-29.md`; results
`claude/nba-arena-assists-lines-check-results-2026-12-29.md`. Nothing on the boards changed. No Odds API credits; the 2026-27
lines were not opened. Visiting players' assists props at the main line, about an hour before tip, against the arena number
from the check above (the arena's last two seasons, in assists per visiting team-game). SE clustered by arena-season.

| Measure | Tuning 2023-24, 2024-25 (9,132 props) | Holdout 2025-26 (5,555 props) | Holdout by 1 SE? |
|---|---|---|---|
| 1 Over hit minus no-vig chance, per assist of arena number | +1.2 ± 1.0 points | +1.6 ± 0.8 points | Yes |
| 2 Assists minus line, per assist of arena number | +0.04 ± 0.06 | +0.10 ± 0.04 | Yes |
| 3 Return, unders in low arenas and overs in high (0.75+), better of DraftKings/FanDuel | +0.1% ± 2.4% (1,648 bets) | −1.4% ± 2.1% (1,480 bets, 768 won) | No |

The arena number runs from about −1.7 to +1.1, so the most it moves an over is about 2 to 3 points of hit rate, against a
hold of 5.4 points at the better of the DraftKings and FanDuel prices (6 to 7 at either book alone). Not a bet. Home players' props show the same slope (+1.7 ± 1.0 points, reported only),
so it is the arena, not only the visitors' scorer. A trade-off under the keep rule: nothing goes live.

**Recorded as waiting (Ryan, Dec 29, 2026).** The arena number is not a bet and is not shown. It is fixed for 2026-27 in
`data/arena_assists_2027.json`, behind `nbamodel/arena.ARENA_ASSISTS` (off), What's live row `nba-arena-assists`. It is read
once on the 2026-27 assists lines at the April 2027 context test, judged on measures 1 and 2 only, each by 1 SE. A pass
earns a tag on NBA assists props (tracked, not staked) after a mockup; a miss removes the row. Project doc
`claude/fix-decisions.md`, Dec 29, 2026.
