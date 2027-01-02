# Conventions: basketball value boards (bb-value-board)

The rules for working in this repo. `README.md` is the long record of what each piece does and what
each test found; this file is the short list of rules that must hold. Read it before changing
anything, and update it in the same pull request when a rule changes. Started Dec 3, 2026 (the
outside review found basketball had no rules file, keep rule or list of provisional changes).

## How changes get made

(Heading renamed Dec 18, 2026, review item B4, from "How work is done", to match the other repos and the Project instructions; the rules are unchanged.)

- **Ask Ryan first** before anything that changes what a live board shows, changes a record or a grade,
  starts a new recurring Odds API pull or a one-time pull over 50,000 credits, or can't be undone
  (credit limit from the Dec 18, 2026 Project instructions; line updated Dec 23, 2026, review item N8).
  A short plan before building anything that touches the boards; a mockup before a visual change goes
  live.
- **Everything goes through a pull request** that Ryan merges. A merge is the approval.
- **Smoke test (second review F36, Dec 29, 2026).** `python scripts/smoke.py` loads the pages listed in
  `smoke.json` in headless Chromium, from this checkout, and fails on a script error, a missing
  script or stylesheet, a table with too few rows, or "undefined"/"NaN" showing on a page. The
  **Smoke test** Action (`smoke.yml`) runs it on every pull request and on `main` when a merge
  changes page code; data-only commits don't start it. A red run on a pull request means don't
  merge. It loads the landing page, and for each league the board, the first game's page, Players, Archive and Matchup grades, then What's live. The NBA board must show its ratings, prop picks, sharp-price, King of the Court and first-half sections; the college board has none of those.
  If a page is added, renamed or removed, or an element it checks is renamed, update `smoke.json` in
  the same change. A day with no games passes: the games list may be its "no games" note, and a
  `follow` marked `optional` is skipped, with a line saying so, when there is no game to open.
  `scripts/smoke.py` is the same file in rhyman7/nfl, rhyman7/cfb, rhyman7/nba, rhyman7/cbb,
  rhyman7/fb-value-board, rhyman7/bb-value-board and rhyman7.github.io: change it in all seven.
- **Report plainly**, including when a test keeps nothing and when something could not be run.
- This is one **Sports Prediction Model** with the football boards (`rhyman7/fb-value-board`). A
  change that applies to both sports is made in both, or the pull request says why not.
- **Page not found (`404.html`, second review F48, Dec 30, 2026; Ryan's OK).** A copy of the home repo's `404.html` (rhyman7/rhyman7.github.io), word for word. GitHub Pages serves a project site's own copy for a wrong address under this site, and GitHub's plain page without one. Every path in it starts at the site root. Change the home repo's file first, then copy it to nfl, cfb, nba, cbb, fb-value-board, bb-value-board and prop-ladder (`docs/404.html` there). The smoke test loads it.

## Page titles (two-part redesign, Dec 16, 2026)

- Each page's eyebrow says which half of the site it is in, as the site bar files it: the boards
  (Games, Players) "Value Boards · NBA" / "Value Boards · CBB"; Past nights "Results · NBA" /
  "Results · CBB"; Matchup grades "Stats · NBA" (Ryan, Dec 12, 2026) and "Stats · CBB" (Dec 16, 2026). No "New here?" link to another
  page (the bar's Learn tab holds them); a jump to the page's own help reads "How to read this page ↓".

## The top of a board on a phone (review item I15, Dec 30, 2026; Ryan approved the mockup)

- At 760px and under, on screen only, the games start higher: the intro stops after its first part
  (`.lede-rest` is hidden) and the warning shows its heading with "Read why", which opens its text.
  **The heading "The model does not beat the market yet" always stays in view.** Wider screens and print
  are unchanged. The rules are at the end of `docs/board.css`; the button is set up in `docs/board.js`, and
  without script the whole text shows.

## Links to a section of a board (second review F12, Dec 29, 2026)

- The site bar links to sections of the boards (`/nba/#picks`, `#ratings`, `#model`; college `#model`). A page
  opened at such an address moves to that section after the board is drawn, and again as each late piece
  arrives (prop picks, King of the Court, sharp spreads, the softer markets), opening the section first if it is
  folded (`jump()` in `docs/board.js`, `openFold` in `docs/board-edge.js`). Before, the browser jumped while the
  page was still empty: Prop picks landed 1,400 to 1,700 px short, and Team ratings and Model record landed on a
  folded, hidden section.
- It stops at the reader's first scroll, tap or key press, so the page never pulls them back. Screen only; no
  number is worked out there and print is unchanged.
- A new section the bar links to needs nothing more, as long as it is a `<section id>` on the page. A new piece
  that is drawn late calls `jump()` after it draws. When `board.js` or `board-edge.js` changes, raise its `?v=`
  in both boards' `index.html`.

## The keep rule

A model change (anything that moves a projection, a chance, a pick or a stake) is tested before it
is applied:

1. **The test is written down before the run**: the measures, the tuning seasons, the holdout and
   what counts as passing. The plan goes in the CFB/NFL Model project docs (`claude/plan-...`).
2. **Kept only if better on every measure** on both the tuning seasons and the holdout, the holdout
   by **at least 1 standard error**.
3. **Anything kept is provisional.** It is rechecked on the first games it has not seen, at the next
   season-end recheck, and stays on only if it passes the bar in 4a: better on every measure there,
   the main one by at least 1 paired SE. Anything less, or a window under about 100 scored games,
   moves it to waiting. (Reworded by second review F44, Dec 29, 2026, to say the same as 4a.)
4. **A mixed result goes to Ryan as a trade-off, and trade-offs wait; they don't go live (from
   Dec 3, 2026, Ryan, decision 0.3).** A mixed result, a result under 1 SE on the holdout, a flat
   result, or a piece split out after the results were seen is recorded in `data/whats_live.json`
   with `"status": "waiting"`. Its switch stays off. At each board build, the shadow log records the
   board's number with it on, so the recheck can score it on games it never saw. It goes live only
   if its pre-set recheck passes the keep rule. Pieces already live on Dec 3 stay as decided in
   `claude/fix-decisions.md` (0.1, 0.2) until their own rechecks; they are not moved to waiting
   retroactively. Bug fixes and input corrections are not trade-offs. There is no "apply anyway":
   `python scripts/whats_live.py --check` fails if a row applied on or after Dec 3, 2026 calls itself
   a trade-off or doesn't say `"kept": "rule"` or `"fix"` (it said "after" until Dec 7, 2026). The NBA
   win chance from the card's projection was applied Dec 3 at 6:33 PM ET, before the decision, and
   carries `"before_0_3": true`. A trade-off Ryan closes (the NBA prop-picks price, fix E8 P5, Dec 5)
   gets no row.
4a. **One bar at the recheck (from Dec 7, 2026, Ryan).** Every live row in `"applied"` is judged at its
   recheck by the same bar as a waiting row: it stays on only if it passes the keep rule on the
   window it is judged on (better on every measure, the main one by at least 1 paired SE); anything
   less, or under about 100 scored games, moves it to waiting (switched off) for the next season. Its
   old "goes back if worse" text now only names the measures. `whats_live.json` `recheck.bar`.
4b. **A bundled test lists each part on its own (from Dec 29, 2026, Ryan; the same rule as
   fb-value-board "Model tests: the keep rule").** A test whose candidate changes more than one
   thing (two or more inputs, settings or steps that could each be switched on without the others,
   or one change that can be switched on for one stat, position or league alone) is a bundle. Its
   plan, saved before the run, lists each part as its own lettered version (that part alone against
   the current model) beside the whole bundle, and gives each its own measures and, where it can
   reach a prop, its own props check. A bundle is not run until its plan does. Each listed part is
   taken through the tuning seasons and the holdout on its own: "one version chosen on tuning"
   still applies between different forms of the same part, not between parts. A listed part that
   passes the keep rule alone is a clean keep (provisional like any other) even if the bundle or
   another part fails. The plan also says, before the run, what goes live when more than one
   version passes. If it doesn't: the whole bundle is kept when it passes; if it fails and exactly
   one part passes, that part is kept; if it fails and two or more parts pass, they are a trade-off
   and wait, because their combination was never scored. If the parts cannot be separated, the plan
   says so and the change is judged whole. A part pulled out after the results are seen is still a
   trade-off and waits. This is about parts of a change, not measures: a part must still pass every
   one of its own measures, and a measure dropped after the results are seen makes a trade-off.
   Plans saved before Dec 29, 2026 are not rewritten. Cost accepted: each listed part is one more
   read of the holdout.
4c. **No sealed window for basketball yet (Dec 29, 2026, Ryan; Second review tracker Q11).** Football
   seals its 2027 weeks 10 on for at most five named tests (fb-value-board "Model tests: the keep
   rule", "The sealed 2027 window"). The same wear applies to the basketball holdouts, but this
   repo is not covered: whether to seal a basketball window is decided at the April 2027 rechecks.
   Until then basketball tests run under this rule as before.
5. **Every model test includes a props check** where the change can reach a player prop.
6. A correction to how an input is read or a number is computed (a bug) is a fix, not a model
   change. If it moves what a board shows, Ryan still approves it first.

## What's live

- **One list of every provisional change:** `data/whats_live.json`. Each row has what the change
  is, where its setting lives, how to turn it off, the stretch it is judged on and the rule that
  decides it.
- **Every row has a `status`: `live` or `waiting` (Dec 4, 2026, fix D3; decision 0.3).** `applied`
  holds changes live on the boards (`"status": "live"`; one applied after Dec 3, 2026 also says
  `"kept": "rule"` or `"fix"`). `waiting` holds trade-offs recorded but not applied (`"status":
  "waiting"`, `since` = the day it was recorded): the switch is off, the flip turns it on, and the
  shadow column logs the board with it on until the recheck. When the recheck passes, the pull
  request that switches it on moves the row to `applied` with `"kept": "rule"`; when it fails, the
  row is removed. (The football list also has `fitted`, for fitted values due a check; basketball
  has none.)
  A change that passed its test but that Ryan holds back also sits in `waiting`, and its `basis` says so
  (Dec 22, 2026: `cbb-market-ratings`, review item I21, off until after the Apr 2027 reads).
- **Add a row in the same pull request that applies a provisional change or records a trade-off.**
  Remove or move it when the recheck decides it.
- **The page (Dec 9, 2026):** `python scripts/whats_live.py` writes `docs/whats-live/index.html`
  (live at /bb-value-board/docs/whats-live/), the football page's layout for this list, with each
  setting's current value read from the code. Regenerate and commit it in any pull request that
  changes a row or a listed setting. `--check` also fails when the committed page is stale; the
  What's live reach Action runs `--check` on pull requests. The tests don't check the page, because
  the NBA board build runs pytest and a stale page must never stop a board. The page and football's
  link to each other; the site bar's footer link still goes to football's.
- `python scripts/whats_live.py --list` prints the list with each setting's current value read from the
  code. `--check` fails if a listed setting is no longer in the code, or if a line under
  `nbamodel/`, `cbbmodel/` or `oddsapi/` says "provisional" without naming its row. Since fix D3 it
  also fails if a row's `status` doesn't match its list, if a `waiting` row has no flip to turn it
  on, if a row is listed twice, or if a row applied after Dec 3, 2026 has no `"kept": "rule"`/`"fix"`
  or a basis that says trade-off. `tests/test_whats_live.py` runs the same check (not the page).
- **Mark provisional code with its row (Dec 3, 2026, fix A4):** a comment or docstring that says
  "provisional" carries `[whats_live: <row id>]` on the same line or the next two, so a second
  provisional change in a file another row already names is caught too.
- **Model inputs count too (fix H26, Dec 14, 2026; review findings bb F-10, F-16).** An input added to
  a game model's feature list (`cbbmodel/backtest.FEATURES`, `blend.BASE`) after the season's model was
  last reviewed is provisional and needs a row, kept under the rule or not. The college long road trip
  (Ryan's call, Nov 17), missing regulars (kept Nov 17) and lineup strength (kept Nov 18) had none until
  Dec 14, so they had no shadow column and no April recheck. Their flips feed the input as 0 for
  tonight's games. The page tolerates a row with no `why` (it falls back to `basis`), and the reach check
  records each board's inputs before any row's `flip.fresh` baseline.
- **Every row has a `flip`, and the reach check proves it changes the board (Dec 3, 2026, fix A4).**
  Finding a setting in the code doesn't prove it reaches the board (the football college stacked
  margin was listed and found for two weeks while it never did). `scripts/whats_live_reach.py`
  applies each row's `flip` (the row's "off" written so a script can do it: text edits, JSON key
  edits or a file deleted), rebuilds the board (`flip.boards`: `nba` and/or `cbb`) from the same
  inputs and fails if nothing under `docs/` changed. The builds have no offline mode, so the first
  build of each board records every download and the rest replay them (`scripts/reach_net.py`);
  ODDS_API_KEY is removed and any Odds API request is refused, so it uses no credits. `flip.note`
  says when a flip is not exactly the "off"; `"flip": {"skip": reason}` is reported, never passed.
  `flip.fresh` lists saved files the build would otherwise reuse (both builds rebuild them);
  `flip.quiet` is for a setting that can do nothing in some weeks: no change is then QUIET, listed
  but neither passed nor a failure.
  Same script as rhyman7/fb-value-board's apart from the boards.
  - Adding or changing a row means writing or updating its flip in the same pull request.
    `--static` checks every flip still applies (seconds). The full run is a few minutes a build; it
    needs a clean git tree (it restores `docs/` and `data/` with git between builds).
  - The **What's live reach** Action (`whats-live-reach.yml`) runs it on pull requests that touch
    the models or the list, and on Mondays in season. It is not in pytest and not in the board
    builds: a red run never stops a board, but a FAILED row means the setting does nothing on the
    board, so fix the code or the row before merging.

## Shadow columns (`shadow-log` branch, Dec 4, 2026; fix D1)

Every provisional row in `data/whats_live.json` gets a **shadow column**: the board's numbers rebuilt
with that row switched, next to the live numbers, so its recheck can score it with and without on
games nobody had seen when it was decided. Same design as rhyman7/fb-value-board (its CONVENTIONS.md
"Shadow columns"); the football file is the fuller description.
- **What:** each row with its `flip` applied (**off** for a live row, **on** for `"status": "waiting"`),
  plus `all_off`. Only games not yet tipped (a game's last row is its pre-tip number): the model's own
  margin and total, the board's (`projection`, `projection_total`), win chance, the market line (live
  only), tip, and the arena assists number (`arena_assists`, only in the column of the waiting row
  `nba-arena-assists`, Dec 29, 2026: it is a tag waiting on its April 2027 read, not a model number); each player's projected minutes, points, rebounds, assists and threes (NBA and college);
  NBA the model's chance over at each player's main line (`nbamodel/propprob.py`), at the published
  board's lines (the shadow has no Odds API key) and the rebuilt projections. Tonight's prop picks
  need live prices and are not rebuilt; their blend can be redone from the model chance. College
  has no player prop lines.
- **Where:** `scripts/shadow_columns.py`, run by the **Shadow columns** Action (`shadow-columns.yml`)
  after each successful **Update NBA and college boards** run (from Jan 2, 2027 a build the Watchdog started too;
  see "An Action that follows the board build"). The first build records the downloads
  and the rest replay them (`scripts/reach_net.py`); no Odds API key, no credits. It commits only to
  the **`shadow-log` branch**: `<league>/<year>_w<WW>.csv.gz` by ISO week of the run, `runs.csv`,
  `runs_columns.csv`. It never writes `docs/` or `main`, and a red run never stops a board.
- **Limits:** the pre-tip loop (`pretip.yml`) moves numbers after the last board update; the shadow's
  last row before tip is from the last board update, not the pre-tip refresh. No provisional
  basketball fit uses this season (the CBB blend's weights and the NBA matchup adjustment were fit on
  earlier seasons), so no `shadow.variants` are needed.
- **Reading it:** `scripts/shadow_read.py` (`git worktree add ../shadow-log shadow-log`), snapshots
  `last` (last run before tip) and `hours:N`. It does not join results; the recheck does.
- A new provisional row gets a column automatically once its flip works; a row in `waiting`
  (`"status": "waiting"`, fix D3) gets an "on" column, so moving a live row there flips its column
  from off to on.

## Betting rules the boards follow

- **Staking and pick rules, and the records (Dec 18, 2026, Ryan).** A rule that decides which bets are
  flagged, staked or shown as picks is not changed from results. It changes only by Ryan's dated decision in
  `claude/fix-decisions.md`, with the condition that would reverse it set at the same time, and it is judged
  on closing line value at his books against Pinnacle's close first, return second (H-D4's release rule
  below is the pattern). Ledgers, pick logs, results and archives are append-only:
  a correction is a one-time, dated change Ryan approves first, with a before-and-after.
- **Ryan's books are DraftKings, FanDuel and Kalshi**, $10 units. Every book is still shown on the
  prop picks; a pick at another book is marked "Not your book" (`proppicks.MY_BOOKS`).
- **The Kalshi end date (`oddsapi/books.py` `KALSHI_UNTIL`; second review F19, Ryan's decision of Dec 29,
  2026).** Empty (`None`) today: Kalshi is one of his books and nothing below changes anything. It is set, to
  a US Eastern day, only by Ryan's dated decision in `claude/fix-decisions.md`, in the same pull request as
  the football setting (fb-value-board `nflmodel/ledger.py` `KALSHI_UNTIL`). From that day Kalshi is a price
  he sees, like BetMGM: still read, shown and logged, and still the "best price" when it is; never his price
  (`oddsapi.props._best` and `with_kalshi` leave it out of `mine_*`, so a new pick's `my_book` is DraftKings
  or FanDuel or empty), and a sharp flag at Kalshi is `mine: false` (`sharp.best`). Code that picks a book
  calls `books.my_books()` / `books.my_names()`; the `MY_BOOKS` constants are that list when the build
  starts. The logs are not touched: `books.mine_mask` counts a Kalshi row as his when its own day (the prop
  log's `date`, the sharp log's `fetched_at` in Eastern time) is before the end date, so `record.by_books`
  keeps old Kalshi rows under his books, and the release and stop rules already read each row's own
  `my_price`. The pages take the names from `my_books` in `prop_picks.json` (`myBooks` in `board.js`); the
  rule sentences (`RELEASE_RULE`, `STOP_RULE`) follow `books.books_text()`. When the date is set, also
  reword by hand the one sentence written into `docs/nba/index.html` (`picks-lede`, shown until the script
  runs). The condition that reverses it: Kalshi reopens to him, by a new dated decision; clear the date and
  note the gap here. Tests: `tests/test_kalshi_until.py`.
- **Kalshi prices are always after its fee** (`oddsapi.props.kalshi_net`). Kalshi's NBA player props
  exist only as alternate lines, so it is compared only where a player's line is one of its rungs.
  It is a place to bet and is never part of the consensus line or the market's no-vig chance.
- **Vig is removed by the power method** on the prop picks (`proppicks.no_vig_power`) and on the
  opening-line test's moneylines (`openers._moneyline`, fix H24, Dec 14, 2026; it divided by the sum
  before, overstating +300-and-longer dogs by about 2 points). The opening-line record leaves out exact
  ties (model == opener), which have no side.
- **The NBA board gives the model no weight against the spread** (`pipeline.LIVE_SIDE_WEIGHT = 0`):
  where a line is posted the projection is the line. The backtest's weight comes from a backtest
  that knows who played. Don't raise it without a backtest that only knows the injury report.
- **The NBA model's own total is not shown** (decision 0.4, Dec 3, 2026; fix A6). It ran about 6 pts
  above the line and missed the final by 2.5 ± 0.6 pts more than the line, and the board uses the
  line for totals (backtest totals weight negative, floored at 0). The feed keeps `total` for the
  totals-bias test (fix E7); no page shows it (`HIDE_MODEL_TOTAL` in `board.js`, `board-edge.js`,
  `game.js`), and Past nights stops grading NBA O/U after `archive.OU_GRADED_THROUGH` (Dec 3), with
  the record before that kept as history. It comes back only if E7 passes the keep rule. College
  still shows its total. The test sections that grade it (Opening-line test totals, live First-half
  totals) stay, headed "diagnostic only" with a note that the board does not show the number (fix H21,
  Dec 14, 2026); they are a record, not a lean.
- **The matchup report PDFs follow the same rules (fix H18, Dec 14, 2026; review finding bb F-01).**
  `mkt_spread` in the feeds is the market's home margin (+ = home favoured), so `reports/matchup_pdf.py`
  prints a market spread as the home team's line (`fmt_market_spread`: a home favourite by 8.5 reads
  "MEM -8.5"). The NBA PDF's total is the market total, or "-" with none (`fmt_total`); it never falls
  back to the model's `total`. College PDFs still show the model total. `tests/test_matchup_pdf.py`
  renders both PDFs and checks the text.
- **Prop picks are labelled as a blend with a claimed edge**, never "true probability" or "EV",
  while the blend has not beaten the market's own number.
- **NBA prop picks are shown as "Tracked props", not picks (decision H-D4, Dec 13, 2026; fix H-D4a).**
  At Ryan's books' price they closed 2.35 ± 0.26 points of chance worse than Pinnacle's close (86 picks,
  game-clustered, beat it 9%). While `prop_picks.json` `status` is "tracked": heading and bar link
  "Tracked props"; cards dashed and muted with Blend / Market / Price, no "Claimed edge", and a
  "Tracked, not a pick" tag; the section note and record give the closing-price result
  (`clv.vs_pinnacle`, `release`); the matchup PDF section is "Tracked props (not picks)" with a Market
  column instead of Edge. Logging, grading, closes, the blend, the 3% bar and the books are unchanged.
  **Release rule, set before more data:** `proppicks.release_stat` (CLV at his books' price against
  Pinnacle, `clv_pin_my`, clustered by game) above 0 by at least 1 SE on `RELEASE_N` = 100+ picks with a
  close sets `status` to "picks" at the morning grade, and today's pick layout returns with no code
  change; if it falls back, they are tracked again (once stopped under I13 below, stopped again).
  Don't change the rule after seeing the numbers.
- **NBA tracked props stop rule (decision I13, Dec 19, 2026; fix I13a).** At his books' price the tracked
  props closed 1.84 ± 0.20 points of chance worse than Pinnacle's close (222 picks, beat it 18%), with
  every stat, side and edge band negative (`claude/i13-nba-tracked-props-results-2026-12-19.md`).
  **Stop rule, set before the numbers that follow it:** while `release_stat` on every pick with a close has
  mean + 2 SE < 0 on `STOP_N` = 200+, the morning grade sets `status` "stopped" and writes `stopped_since`
  (`proppicks.prop_status`). While stopped: the board lists nothing for tonight (no table, cards or "My
  books only" switch), the section is "Tracked props: stopped" with the close figure and what brings them
  back, the Record table shows the all-sides figure and the after-the-stop figure (`stop`, `release`), and
  the matchup PDF section is one line with no table. Logging, closes, grading, the blend, the 3% bar and the
  books are unchanged (the close reads cost about 750 credits a month). **Once stopped**, only picks dated
  after `stopped_since` count: `status` is "picks" if H-D4's release rule passes on them, otherwise
  "stopped" (a release that falls back goes to stopped, not tracked). `stopped_since` lives only in
  `docs/nba/prop_picks.json` (a grade with no closes keeps it); if that file is ever lost, the next grade
  re-applies the stop from that day. The release check stays daily (Ryan, Dec 19, 2026). Don't change
  either bar after seeing the numbers.
- **First-seen time on each NBA prop pick (decision I13).** `nba_prop_picks.csv` ends with `first_seen`
  (UTC, `YYYY-MM-DDTHH:MMZ`): when `proppicks.log` rewrites a game's picks for the day, a pick already
  there (same date, game, player, stat, side and line) keeps its time and a new one gets the run's.
  Rows logged before Dec 19, 2026 keep a blank. Nothing grades on it yet.
- **Book names in the pick log (decision I13).** `proppicks.relabel_books` maps any feed key left in
  `book`/`my_book` to the name the page shows. It was a one-time correction approved Dec 19, 2026: 25 picks,
  Nov 20-29, read "circasports" and now read "Circa" (book field only; 1,297 rows before and after, no
  other cell changed). It is idempotent, so later runs change nothing.
- **The prop-picks record at Ryan's own price (fix G10, Dec 16, 2026).** `record.by_my_price` grades
  every logged pick his books quote (`my_price`: DraftKings, FanDuel or Kalshi's price for the same bet)
  at that price, with `roi_se` clustered by game; `record.by_my_price_bar` is the same for picks whose
  `my_edge` still clears `min_edge`. The board shows them as "At your books' price" and "…still 3%+ at
  your price". `record.by_books` grades at the best price anywhere and only says where it was ("Best
  price was at your books / other books"); don't read it as his result. Records only: which sides are
  listed, the status and the release rule are unchanged.
- **Sharp-price spreads follow the same books rule (fix H22, Dec 14, 2026; review finding bb F-07).**
  Every regulated book is still read and flagged; `sharp.best` marks a flag at a book other than
  DraftKings or FanDuel (`sharp.MY_BOOKS`, as `proppicks.MY_BOOKS`; Kalshi has no NBA spreads here)
  `mine: false`, with the best of his books' quotes that also clears the bar (`my_book`, `my_spread`,
  `my_price`, `my_ev`) or none, and the page shows "Not your book". `sharp.json` `record.by_books`
  splits the record: `mine` grades the first DraftKings/FanDuel flag of each game, `other` the games
  never flagged there; together every game once. The backtest line is read from
  `docs/sharp_price_test.json` for the bar in use (`sharp.backtest_text`, row `ev {MIN_EV}%+`), never
  hard-coded: until Dec 14 it quoted the 0%+ row (145 bets, +9.4%) for the 2% filter (39 bets, +2.5% ± 15.4%).
- **Sharp-price spreads are tracked, not bets (decision I17, Dec 22, 2026).** While `sharp.json` `status` is
  "tracked" the section and its header say "Tracked", the table says "Side" and a muted "Claimed edge", and
  the note says no stake. The record leads with `clv_pin`: what each flag's own spread and price were worth
  at Pinnacle's last no-vig line before tip (`sharp.pin_closes` reads the Pinnacle rows in
  `docs/lines/circa/nba_*.csv`, which store a side only when it changed, so each side is carried forward;
  `sharp.close_value` uses the flag's own maths). That log starts Dec 1, 2026, so earlier flags have no close.
  The points figure against the last US consensus line stays beside it. No log is rewritten.
  **Release rule, set with the decision:** `sharp.release` makes `status` "bets" when `clv_pin` at
  DraftKings/FanDuel is above 0 by at least 1 SE on `RELEASE_N` = 50+ flags with a close; if it falls back
  they are tracked again. It changes the label only, never a stake. The 2% bar and the books are unchanged.
  Don't change the rule after seeing the numbers.
- **Matchup grades are labelled "Descriptive only"** on the Best / Toughest list (`docs/nba/matchups.html`),
  never as a prediction or a pick, while live cards show no measurable link to results (Dec 3 review:
  correlation about 0 ± 0.07 on 820 cards; fix A7, Dec 4, 2026).
- **The matchup grade scales only the games it was built for** (today's): `matchup.apply(proj, feed,
  game_ids)` touches only those games' projections. The factors are keyed by player, so until Dec 14,
  2026 a player's later-day projections took today's opponent's grade too (fix H23, finding bb F-02).
- **The NBA grade is in two projections, and every page says so** (Outstanding tracker L23, finding BB-04, Jan 2,
  2027): points and rebounds take grade ** 0.15 (`matchup.APPLY`), assists and threes none. If `APPLY` changes,
  change the two notes in `docs/nba/matchups.html` and the feed's `note` in `nbamodel/matchup.py` with it.
- **"Games in the last 7 days" counts games still to play** (`pipeline.games_last_7`, L23, finding BB-02, Jan 2, 2027),
  as the rest days do, so a card two days out counts tonight's game and tomorrow's.
- **College matchup grades are display only** (`cbbmodel/matchup.py`, `docs/cbb/matchups.html`; Ryan
  approved the mockup Dec 16, 2026). Same method and code as the NBA's (`nbamodel/matchup.Kit` holds what
  differs): two position groups (guards; forwards and centers), Division I games only, no shot zones or
  play types. `apply` stays empty: the grade never enters the college projections unless a pre-set
  test for college says so. The page says "Never tested for college". A change to the NBA grade
  method changes college too; check both pages.

- **The college matchup PDF reads two position groups** (Outstanding tracker L24, Jan 2, 2027; Ryan's OK): the college
  dashboard ranks defense against guards, and against forwards and centers together, because ESPN lists few college
  centers. `reports/matchup_pdf.player_spots` reads a center as a forward when the dashboard has no center row, and
  says "forwards and centers". The NBA keeps three groups.

- **College market-implied ratings are switched off (`cbbmodel/market.MARKET_RATINGS`, review item I21, Dec 22, 2026).**
  They passed the pre-set test, but going live is Ryan's decision after the Apr 19, 2027 rechecks. Until then only
  the shadow column builds them. `data/cbb_11am_lines.csv.gz` (each game's 11 AM consensus home margin, 2020-21 to
  2025-26, made from `data/odds/`) is their fallback line; don't rebuild it with different matching. Before switching
  on: add them to `cbbmodel/backtest.py`, so the weekly backtest grades the model the board runs.

## All-Star weekend games (second review F11, Dec 29, 2026)

hoopR marks the All-Star weekend games `season_type` 2, the same as the regular season, played by teams
that exist for that weekend only (three in 2026: Stars, Stripes, World). They are never board games and
never count in a player's or a team's numbers.

- **One place decides which games they are:** `nbamodel/data.py` `exhibition_games(season)`. A team with
  fewer than half the usual number of games on the season's schedule is a weekend team, and every game
  it plays is dropped. The schedule lists the whole season from the start, so the rule does not depend
  on how many games have been played. `data.drop_exhibition(df, season)` takes those games out of any
  hoopR table with a `game_id`; if the schedule can't be read it prints a line and uses the table's
  own team counts.
- **Who uses it:** the slate (`pipeline.upcoming`), the player projections (`players.box`), the injury
  values (`availability.player_box`), the impact lineup step (`impact.today_by`; the impact fit itself is
  untouched, and already skips games under 200 team minutes), the matchup grades' pace and defence
  tables (`matchup.pace_table`, `matchup.defence_tables`, NBA only) and the play types
  (`playtypes.events`). A new loader of player or play rows goes through `drop_exhibition` too.
- **What it fixed.** An All-Star's last team in the player numbers was his All-Star team, so he had no
  projection, and his injury did not count, in his club's first game after the break (a replay of Feb
  19, 2026: 25 players on 18 clubs). The matchup grades' defence tables failed outright on a season
  holding those rows, and the pace average was 96.3 instead of 102.5.
- `data.games` keeps its own older rule (teams with under half the median games played so far); its
  result is the same. Not covered, and listed for Ryan: `shotzones.py`, `pbp_impact.py`,
  `gamepage.team_stats` and `formulas.py` still read those rows.
- Tests: `tests/test_exhibition.py`.

## Match games by team, not by game id alone (N4 part 1, Dec 30, 2026)

- ESPN sometimes swaps which team it lists as home, mostly on neutral floors, between one read and the next.
  Spreads and margins here are home minus away, so a number is only right for the listing it was made with.
  **Anything that joins a line, a model number or a score from two reads goes through `nbamodel/lines.side`**
  (same home team, swapped, or can't tell), and turns the number round when the teams are swapped.
- **The line log's `home` column** says which team a row's numbers belong to. Rows from before Dec 30, 2026 take
  theirs from `data/refs/cbb_line_homes.csv`, read once from the feeds published at the time (5,398 of 5,401
  rows). Read the log through `lines.read`: it puts every row of a game on one team's side.
- **Past nights** put the final on the team, whichever way the results list the game (`archive.points_for`).
- **Past nights, two grading rules (Outstanding tracker L29, Ryan, Jan 2, 2027).** A model margin of exactly 0.0 picked
  nobody, so that game has no straight-up grade (spread and total grades are unaffected); four were corrected once
  (1 NBA, 3 college; `data/corrections/l29-zero-projections.json`). A game moved to another day keeps its id and sits
  on both nights: only the last night it is on is graded.
- **The shadow log has no team in its keys.** A recheck that scores a logged college margin against a final takes
  the home team from the game's Past nights file (`docs/archive/cbb/`), which is frozen from the same board.
- Found on college games to Dec 29, 2026: 41 of 1,303 graded games had the final on the wrong team, and 8 games
  from Dec 1 had the market line on the wrong team. NBA: 0 of 268. `scripts/correct_cbb_swapped_games.py` is the
  one-time correction; it is run only with Ryan's OK of its list. `tests/test_match_by_team.py`.
- Not repaired: the wrong-team lines already in the line log (append-only), 8 games known in December.
- **Past seasons are a different fault: ESPN's own file has some neutral spreads on the wrong team** (2022-23: 36 of
  729 that can be checked; 0 of 92 this season), with no swap to detect. So a past neutral game is graded only
  against the books (`data/cbb_neutral_lines.csv.gz`: Pinnacle at 11 AM ET, else the US books' median, built by
  `scripts/build_cbb_neutral_lines.py`), never against ESPN's spread. 2018-19 and 2019-20 have no book line and are
  left out. This season's neutral games use ESPN's spread, matched by team. The 11 AM line is not the close.

## Injuries

- The list is ESPN's, then the NBA's official report (`nbamodel/injuryreport.py`).
  When the official report is the one read, the board and Players page say so: "injury report read (the NBA's
  official report; ESPN's list could not be read)" (Dec 9, 2026). ESPN's list, the usual case, is not named.
- **When neither can be read, the board build carries the last list read (Dec 9, 2026; Ryan's
  option C; `injuryreport.for_build`).** Every list a build reads is saved to
  `docs/nba/injuries_last.json` (under `docs/` because the build commits only `docs/`). A build that
  reads none uses the saved list if it is under `CARRY_HOURS` (18) old: the feed says
  `"injurySource": "carried"` and `injuryAsOf` holds when it was read, and the pages say "injury
  list from 2:05 PM ET (could not be re-read)". With nothing that recent it builds on full rosters
  and says so in capitals in the log, as before (Ryan, Dec 2, 2026). 18 hours is a judgment (a
  morning read carried to the evening build), not a fitted value.
  - **No prop picks are logged by a build that did not read a list itself** (`pipeline.picks_allowed`):
    not on a carried list, not on full rosters. Picks already logged that day stay.
  - An empty ESPN list with no official report counts as not read (it stood as "read, nobody out"
    before): in season the list is never empty.
  - The same file keeps a `misses` list, one row per build with no fresh list (`carried` or `none`,
    last 200), so how often it happens can be counted. None was recorded from Nov 18 to Dec 9, 2026.
  - The pre-tip loop reads the list itself (`pipeline.injuries`) and does not carry one.
  - This is how an input is read, not a model change: no row in `data/whats_live.json`.
- **Who counts as out is settled game by game** (`pipeline.game_outs`): tonight, everyone listed
  Out or Doubtful, less anyone in a posted starting five for a game tipping within 90 minutes;
  for a later day, less anyone ESPN expects back by then. Both inputs follow that list: missing
  players and lineup strength.

## Builds

- **When:** the NBA and college boards are built by the Update NBA board Action at 11:07 AM and
  5:07 PM New York time (the Watchdog's anchors, `watchdog.SLOTS_ET`), October to June. The crons are
  16:07 and 22:07 UTC, the same times in winter; in daylight time (from Mar 14, 2027) they fire an hour
  after the anchor and only back the Watchdog up. GitHub's scheduler runs late, so the **Watchdog** Action starts a
  build that is overdue and restarts itself (`scripts/watchdog.py`; set the repo variable
  `WATCHDOG_CHAIN=off` to stop it). The **Pre-tip updates** Action runs every 30 minutes before
  tips.
- **The schedule follows tip times (fix C5, Dec 4, 2026).** Every NBA and college game must have a
  build that starts 6 hours to 90 minutes before its tip (ESPN's scoreboards, free). For a game the
  two daily builds don't cover (noon college games, weekend afternoons, Hawaii late games) the
  Watchdog starts one 2 hours before its tip, not before 7 AM ET. A timed (cron) run first asks the
  same rule (`watchdog.py --gate`) and does nothing when no slot needs it, so a cron GitHub starts
  hours late builds nothing at 2 AM. A build started by hand, the Watchdog or the backstop always
  runs. If ESPN can't be read, only the two daily slots are watched.
- **A failed build is tried once more (Dec 22, 2026; Project doc plan-silent-failure-alerts-2026-12-22).** A build that
  failed or was cancelled no longer counts as covering its slot (`watchdog.decide`); after two such runs the slot is
  left alone. A retry can repeat the prop pull (about 6 credits a game) and the Circa log (6 credits).
- **Keeps failing (Dec 22, 2026):** the Watchdog pushes to the phone when the last two finished runs of the board
  build or the pre-tip loop both failed and nothing has worked since (cancelled runs and timed runs whose gate built
  nothing are ignored), and, January to June, when a sport's Prop Ladder prices have not been read for over 3 hours
  or its last two finished refreshes both failed (second review F18, Dec 23, 2026: a Kalshi, Pinnacle or Fixed step can
  fail while the prices stay fresh) (fb-value-board's Watchdog has August to December); each once more per further 24 hours. It checks at least
  hourly. Shadow columns is watched the same way since second review F31.
- **Stopped or unpublished (second review F17 and F31, Dec 23, 2026; `watchdog.quiet_alerts`):** the Watchdog pushes
  when football's Watchdog has had no run for 1.5 hours; when a board's live page is an older build than `main` for
  over an hour after the first build it missed; when the shadow log has had nothing new for 36 hours, or a league's
  Circa log for 24, while games are near (the Circa log hides its own errors, and a gap can't be filled in later).
  `tests/test_quiet_alerts.py`. The rules are in `scripts/fail_streaks.py`, the same file in both board repos, so change both together;
  `tests/test_fail_streaks.py`.
- **An Action that follows the board build (Outstanding tracker L25, Jan 2, 2027).** GitHub sends no `workflow_run`
  event for a build started with the Actions token, which is every build the Watchdog or the props backstop
  starts. From Dec 6 to Jan 1 none of those 80 builds was followed by the matchup PDFs or the shadow columns, so
  the PDFs could be a day old until evening. `update-nba.yml` now starts both itself after such a build
  (`github.actor == 'github-actions[bot]'`); any other build starts them by the event, so neither runs twice. A new
  Action meant to run after a build needs adding to that step too. `tests/test_after_build.py`.
- **The pre-tip loop runs whenever a game is near, not only in the evening (fix C5; corrected by
  fix H20, Dec 14, 2026).** C5 started it after any successful build, but GitHub sends no
  `workflow_run` event for a build the Watchdog started (the Actions token). So from Dec 5 to Dec 14
  none of the Watchdog's 38 builds started a loop. With GitHub's crons hours late, Dec 7 and Dec 11-14
  had no evening loop, and 304 of 432 NBA prop picks got no close. **Since H20 the Watchdog starts the
  loop itself** (`watchdog.loop_decide`):
  - when an NBA or college game tips within 3.5 hours and no loop is queued or running;
  - up to 60 minutes before a running loop reaches its cap, when games still tip after that, it queues
    the next one (it starts the moment the first ends);
  - while a game tips within 3.5 hours it checks at least every 30 minutes.
  - "a game" in these two rules means a game in the board feeds (`docs/feed/nba.json`, `cbb.json`;
    `watchdog.feed_tips`), the same list the loop reads, not every Division I game on ESPN (fix H25,
    Dec 15, 2026). On Dec 15 an 11 AM ET college game that was on ESPN but not on the board started
    loops at 7:31 and 8:01 AM ET, and the second sat idle until 1:32 PM. ESPN's full list still sets
    the build slots.
  A loop does its work only when a game tips within 3.5 hours (`watchdog.py --loop-due`). It ends by
  11:30 PM ET or after 5 h 30 min, and since H20 as soon as no game tips before its end time plus
  3.5 hours, so a late cron loop doesn't hold the concurrency group. The `workflow_run` trigger and the
  00:50 UTC cron stay as backups.
- **Clock times are New York times, not UTC hours (fix H25, Dec 14, 2026; review finding bb F-13).**
  Anything that means a time of day in the US is worked out in `America/New_York` (`zoneinfo` in Python,
  `watchdog.py` for the workflows), never by adding a fixed offset to a UTC hour, which breaks when
  daylight saving starts or ends. The pre-tip loop's end comes from `watchdog.py --loop-stop`
  (11:30 PM ET, `loop_stop`, or `LOOP_CAP` = 330 min, whichever is first), and its last sleep never runs
  past that end, so the job stays inside its 355-minute timeout. The props backstop and the Watchdog's slots
  ignore timed runs whose gate built nothing (`watchdog.gated_noop`; the Watchdog part is fix H25b). `tests/test_watchdog.py` checks a winter and
  a daylight-time day.
- **Prop lines are read within six hours of tip** (`oddsapi.props.WINDOW_HOURS`); the pre-tip loop
  starts a build when a game is within three hours of tip with no line logged
  (`scripts/props_backstop.py`), after its own props read (below) has failed.
- **Prop coverage (fix C3, Dec 4, 2026).** `scripts/props_coverage.py` writes
  `docs/nba/props_coverage.json` after each build and each pre-tip step: per NBA game on the feed,
  how many players have prop lines, when the pre-tip loop last read them, the build time and the
  newest read, and how many of the game's prop picks have a closing price (`picks`, `picks_closed`,
  `close_read`; fix B6). Its `judge()` holds the rules (lines missing from 90 minutes before tip;
  close `ok`, `partial`, `pending`, `missed` or `no_picks`); the status page (rhyman7.github.io/status/)
  repeats them in JavaScript, so change both together (its close row still says "not recorded until
  fix B6" until that page is updated, mockup first). The Watchdog raises, once, each NBA game that
  tipped since its previous run with no prop lines: its last step fails, and the alert goes to the
  phone through ntfy (secret `NTFY_TOPIC`, the football repo's topic, which this repo must have set
  too; review item B6, Dec 18, 2026: GitHub's failure email went to github-actions[bot], which starts
  every chained run, so it never reached Ryan). The chain carries on.
- **Past nights snapshots are also frozen by the pre-tip loop (fix C4, Dec 4, 2026)**: every run
  re-freezes the games tipping in its window, NBA and college (`nbamodel/pretip.py`), so the last
  snapshot before tip is at most about 30 minutes old. A snapshot is only replaced by a newer one
  and never after tip (`archive.freeze`). The NBA snapshot carries the loop's updated model margin
  and ESPN's line at that moment; college keeps the build's numbers with ESPN's line.
- **The pre-tip loop reads prop lines for games the build missed** (`nbamodel/pretip_props.py`): at
  most once an hour per game, each read in `docs/lines/nba_props_reads.csv`. It makes no prop picks
  for a game whose teams' injury list changed since the build's player projections (the feed's
  `outIds`). It is not a closing read; games with lines are not read again.
- **Every NBA prop pick gets a closing price (fix B6, Dec 5, 2026; records only).** Each pre-tip run
  reads, for games tipping within 35 minutes whose picks have no close yet, one Odds API call per game
  naming ten books (Pinnacle, the picks' books, DraftKings, FanDuel, then other US books; ten named
  books cost one region) and only the prop markets with a pick, plus Kalshi's alternate rungs when a
  pick is at Kalshi (`nbamodel/prop_close.py`). One row per pick is appended to
  `docs/lines/nba_prop_closes.csv`: the same book's price at the pick's line (or its new line if it
  moved), the same at Ryan's book, Pinnacle's line, prices and no-vig chance (power method, only when
  its line is the pick's), the US books' median close at the pick's line and its no-vig chance, and
  CLV in points of chance (no-vig close minus 1 / decimal price; pushes ignored). The morning grade
  adds a `clv` block to `docs/nba/prop_picks.json` (no page shows it yet). About 3 credits a game with
  picks, roughly 500-1,000 a month. `python -m nbamodel.prop_close [since]` prints coverage. A pick
  made after its game's close read gets its own read on the next run before tip; after tip there is
  no close. Nothing here changes a pick, a chance or a page.
- **A game's prop picks stop changing in its last 35 minutes (fix H20, Dec 14, 2026).** Once a game
  tips within `prop_close.CLOSE_MINUTES` (35), has tipped, or has a close row for the day
  (`prop_close.frozen_games`), a build or a pre-tip props read keeps its logged picks and drops new
  ones (`proppicks.log(..., frozen)`). Before this a build could re-pick a game after its close was
  read, leaving the close row with no pick (4 rows, Dec 5).
- **A build and the pre-tip loop can clash** on the same files. Both sides settle it with
  `scripts/resolve_clash.py`: the build as is, and the loop with `--loop` (fix H20; the sides swap,
  and the rules stay the same). The loop then pushes. Only if the clash can't be settled does the loop
  start again from the build's commit and redo the run, which loses that run's Circa rows. Each file
  has one rule
  (`RULES` in the script; fix H19, Dec 14, 2026, review finding bb F-03):
  - **nights** (`docs/archive/<league>/<date>.json`): both copies merged, newer snapshot per game.
  - **union**, the append-only logs (`docs/lines/circa/*.csv`, `nba_pretip.csv`, `nba_sharp.csv`,
    `nba_props_reads.csv`, `nba_soft.csv`, `nba_prop_closes.csv`): every row of both copies, a row
    both hold once; the loop's rows first, then the build's new rows, each in the order written.
    Before H19 these took the build's copy, which deleted the loop's new rows: Circa lost 89 NBA and
    331 college rows on Dec 6, 9 and 12, 2026, and `nba_soft.csv` 1 row on Dec 12.
  - **keyed**, logs where a later run replaces a game's rows (`nba_prop_picks.csv` by date and game,
    `docs/players/*_log.csv` by game): the build's rows per key, except keys only the loop changed
    since the base, which keep the loop's. Replaced rows never come back.
  - **build**, files rebuilt whole (`docs/feed/nba.json`, `docs/nba/sharp.json`, `prop_picks.json`,
    `props_coverage.json`) or written by the build only (`nba_prop_results.csv`, `nba_sharp_results.csv`, F34): the
    build's copy.
  Merged files keep their bytes, line endings included (the Circa logs end lines with `\r\n`; fix
  H19b). A file with no rule takes the build's copy and the script names it. A new file either one writes
  goes in `RULES` and in the loop's `FILES` list in `pretip.yml` (a test checks every `FILES` entry
  has a rule).
- **A build that can't load an input stops** once the season is under way (`nbamodel/guard.py`):
  nothing is committed, the last board stays live and the Action shows red. A stale but correct
  board beats a fresh one built without an input.
- **The tests run before every build** (`python -m pytest -q`). A failing test stops the board.
- **NBA market ratings must start like the backtest's (fix C8, Dec 5, 2026).** The live market
  ratings (`pipeline.live_market`) wait for `market.MIN_THIS_SEASON` (150) of this season's games with
  a close: hoopR's consensus close, else the line log, else `docs/lines/nba_lines_backfill.csv`. The
  backtest has hoopR's closes from opening night; live, the line log is the only current-season
  source, so it must run from opening night. If it misses games, the by-hand **NBA early-season lines
  backfill** Action (`oddsapi/nba_backfill.py`; run it with `plan_only` first, free) fills them with the
  Odds API consensus (median of US books) 10 minutes before each tip: 20 credits a tip time, so ask
  Ryan first. The build log and the feed's `marketRatingsGames` (`have`/`need`) say how many games the
  ratings have. Changing the 150 or counting last season's lines is a model change (pre-set test).
- **Odds API credits:** the main prop read is 6 credits a game and the Kalshi read 4. Ask before
  adding a call that runs on every build.
- **Credit log (review item B7, Dec 18, 2026):** every script run in Actions that called the Odds API
  through `oddsapi/client.py` appends one row at exit to `docs/lines/api_usage/<workflow>_<YYYY-MM>.csv`
  (time UTC, workflow, run id, script, calls, credits, remaining after the run). Each workflow has its
  own file, so the build and the pre-tip loop never edit the same one; the build commits it with
  `docs`, the pre-tip loop lists the folder in `FILES` (with a `union` rule in
  `scripts/resolve_clash.py`, never needed in practice), and the by-hand odds-history and
  lines-backfill Actions add it. odds-check commits nothing, so its runs aren't logged. The account
  total for all four repos is `python scripts/credit_use.py` in fb-value-board.

## Single points of failure (review item I27, Dec 22, 2026)

What stops more than one thing when it fails, and what covers it. Checked against the workflows and
scripts on Dec 22, 2026. The pieces shared with football (the Odds API key, the ntfy topic, the site bar,
GitHub) are described in full in rhyman7/fb-value-board CONVENTIONS.md, same heading. Update the row in
the same pull request when a piece or its backup changes.

| Piece | What stops | What covers it | How you'd know |
|---|---|---|---|
| **One workflow builds both boards** (`update-nba.yml`: tests, then NBA, then college, in one job) | Both boards. A failing test or an error in the NBA step stops college too | GitHub's crons and the Watchdog start it, but it is the same workflow, so the same error stops both. The page keeps the last good build. A failed run is tried once more (`watchdog.decide`, Dec 22, 2026); then the next try is the next slot, or the props backstop when an NBA game has no prop lines | Watchdog push after two failed builds in a row; status page, Basketball rows (amber 10 h, red 26 h) |
| **The Watchdog chain** (`watchdog.yml`; each run starts the next) | Late builds aren't started, and neither is the pre-tip loop | The start of the next run is tried 6 times; the board build and the pre-tip loop start it again if it has died (`scripts/watchdog_alive.py`, second review F17, Dec 23, 2026); its own cron every 2 hours, October to June, is the last resort. A build GitHub starts still starts a loop (`workflow_run`), and the loop has a 00:50 UTC cron | If it stops for 1.5 hours, football's Watchdog pushes (October to February; from March nothing does). Status page and the Actions tab |
| **The pre-tip loop** (`pretip.yml`) | Closing prices for prop picks, the last snapshot before tip and the props backstop | The three starters above. A close missed is not filled in later | Status page (NBA props rows); Watchdog push after two failed runs in a row, and for an NBA game that tips with no prop lines |
| **The Odds API key** (`ODDS_API_KEY`, shared with fb-value-board, prop-ladder and nfl) | NBA prop lines and closes, sharp-price spreads and the Circa log | Both boards still build: their game lines come from ESPN | Watchdog push for an NBA game that tips with no prop lines, and (January to June) when Prop Ladder's prices are over 3 hours old |
| **ESPN** (schedules, game lines, injuries, scores) | Lines, tip times and grading, both leagues | Injuries: the NBA's official report, then the last list read, if under 18 hours old. Slots: the two daily builds are still watched. Lines: none | Status page (NBA injury list row) |
| **The ntfy topic** (`NTFY_TOPIC`, football's topic) | This repo's only phone alert | The Watchdog run still goes red | Nothing says so: a failed push only logs "push failed" |

## Files

- **Logs are append-only and written by the Actions only:** `docs/lines/*.csv`,
  `docs/players/*_log.csv`. Never edit or delete a row by hand, and a local run must not commit
  its rows.
- **The records check (review item N9, Dec 23, 2026).** `scripts/records_check.py` compares the commit an
  Action is about to push with `main` and stops the push when a record was rewritten or a grade is wrong.
  The board build and the pre-tip loop run it right before they push, after any clash is settled; the
  **Records check** Action runs it on pull requests that touch these files.
  - **Rewrites** (`scripts/records_rules.py` `RECORDS`): no row of `docs/lines/` may change or go. The picks,
    King of the Court and player logs may replace a night's rows until 3 AM New York time the next day, then they are
    final. In Past nights a game's numbers are final once it has tipped (3 hours' grace for a run under way),
    and its grade once given.
  - **Consistency** (`CHECKS`): one pick per night, game, player, stat and side; every close has a pick; the
    straight-up and spread grades follow from the final score; a stored prop or sharp-price grade (below) has its
    pick, fits the stat or the margin, and pays its price.
  - **Flags** (`FLAGS`; Outstanding tracker F34, Jan 2, 2027): a prop pick graded with no close row, or a sharp-price
    flag graded with no Pinnacle close, from the night of Jan 1, 2027. A flag never stops a push: it is a warning in
    the run that adds it and one phone alert from the Watchdog (`watchdog.no_close_alerts`), 3 hours after the
    grading. A close row with a blank Pinnacle price is normal (about half the picks).
  - A problem the commit adds stops the push; one already on `main` only warns (4 closes of Dec 5 with no pick,
    from before fix H20). A stopped build ends red. The loop drops that run's rows, goes on, and ends red.
  - **An approved correction** adds `data/corrections/<name>.json` in the same commit, with `files` (the exact
    paths it rewrites), `decision` and `date`. It covers only those files, only in that commit.
  - A new log gets a line in `RECORDS` in the same pull request. `records_check.py` is the same file in
    rhyman7/fb-value-board, prop-ladder, nfl and cfb: change all five.
- **Stored NBA grades (F34, Jan 2, 2027; `nbamodel/gradelog.py`).** The prop picks and the sharp-price spreads are
  graded afresh from the box scores on every build; each grade is now also kept, in `docs/lines/nba_prop_results.csv`
  (one row per pick, at its logged price) and `nba_sharp_results.csv` (`record` first = the game's first flag at any
  book, mine = the first at Ryan's books). Only the board build writes them, never the pre-tip loop. A grade that later
  comes out differently (a stat correction) is added as a new row; the old one stays and the newest is the grade. The
  pages work their records out as before, so no shown number comes from these files. The first build after the merge
  stored the whole season in one go, so those rows share one `graded_at`.
- **Built files under `docs/` are rewritten by the builds.** Change the code or the page scripts,
  not the built JSON.
- **Research scripts live in `experiments/`** and never change a board. A look-back over the stored
  odds reads each game on its last snapshot day (`oddsapi/snapshots.last_day_per_event`).
  A pre-set test's script is committed before its final read with the rule in its docstring, copied
  from the plan and not changed after its window opens; it is not run on the judging window until
  the scheduled read. Example: `experiments/nba_assists_unders_test.py` (assists unders on tough
  matchups, committed Dec 15, 2026, read at the Apr 19, 2027 basketball rechecks).
- **Referee log (from Dec 3, 2026; moved here from rhyman7/prop-ladder):** `scripts/refs_log.py`, Action
  **Referee log** (daily 15:50 UTC; a by-hand `backfill` mode fills past NBA seasons). ESPN's free API, no
  Odds API credits, touches no board. Appends to `data/refs/`: `nba_games.csv` and `ncaab_games.csv`
  (officials, score, team fouls and free-throw attempts; `date` is the UTC start date), `nba_players.csv.gz`
  and `ncaab_players.csv.gz` (minutes, points, free throws, fouls), and `nba_assignments.csv` (every row of
  official.nba.com/referee-assignments as posted, with `fetched_at`, so a test can use only crews known
  before tip). Data for research only; using it on a board needs the keep rule and Ryan's OK.
  **Paused Dec 4, 2026 (fix D5):** the Action is disabled in the Actions tab (nothing uses the log since
  the Dec 3 look found nothing worth a test). Enable it there to restart; the `backfill` mode can fill the gap.
- **Downloads** are written to `<name>.part` and renamed when whole (`data._get`).

## The win chance on the basketball cards

- `win_prob` is what a card shows and follows the card's projection (`pipeline.win_fields`). `model_win_prob` is
  the raw model's chance. `win_prob_from` says which one `win_prob` is (`market`, `blend`, `model`).
- Anything labelled as the model's (the small "Model 61%" on a card, a Model column, the line log's `model_win_prob`, the
  opener record) reads `model_win_prob`, never `win_prob`.
- A page that shows `win_prob` says where it comes from when `win_prob_from` is not `model`.
- **NBA (fix H21, Dec 14, 2026; review item I16, Dec 22, 2026, Ryan chose option A).** Every NBA game card says
  where its win chances come from ("the market's, from the spread" / "…a blend…" / "the model's own (no market
  line yet)"), on screen (`board-edge.js` `winFrom`) and in print (`board.js` `WIN_FROM`). When the big % isn't
  the model's, the model's own chance (`model_win_prob`) is shown small under each team ("Model 61%"). The
  model's chance is **never turned into a fair price**: the screen card's top line is the market's moneyline (or
  "No moneyline yet" / "No market line yet"), the Model column's moneyline is "–", and the game page has a "Win
  chance (model's own)" row. The big % still follows the card's projection, not the moneyline. No page text says
  the win probabilities are all the model's. Reason: the model's chance is worse than the market's (Brier 0.2002
  against 0.1974, 2024-26) and its fair price invited moneyline bets. Display only. Tests:
  `tests/test_nba_page_wording.py`.
- **College (fix G9, Dec 16, 2026; Ryan chose option C).** The college feed's `win_prob` is the model's own
  chance (no market weight) and stays so; the archive, line log and grading read it unchanged. Each game also
  carries `mkt_win_prob` and `mkt_win_from` (`cbbmodel/pipeline.market_win`): ESPN's moneyline with the
  margin removed by the power method when both sides are posted, else the spread on the same 6.5 curve
  (`moneyline` / `spread`), else `none`. The college cards (screen `board-edge.js`, print `board.js`, game
  page `game.js`) lead with `mkt_win_prob`, show the model's chance small beside it ("model 40%"), say on
  every card where the big % comes from, and **never turn the model's chance into a fair price** (no
  "Model's fair price", Model-column moneyline "–"). With no market line the card shows the model's chance,
  labelled as the model's own. Reason: the model's chance is worse than the market's (Brier +0.0116 ±
  0.0036, Dec 7 check) and its fair price invited moneyline bets. Display only; a model test would only
  reproduce the market. Tests: `tests/test_cbb_market_win.py`.
- The screen cards carry the same injury notes as the printed cards: "Listed out but in the starting
  lineup…" (`missing.started`) and "Injuries as of today's report…" (`missing.later_day`).

## Retired workflows (fix D5, Dec 4, 2026)

Ryan approved the list in the Project doc `claude/d5-workflow-inventory-2026-12-04.md`. Workflow files
deleted; the scripts and the data they saved are kept, so any can be re-added from git history:
NBA.com probe (`experiments/nbacom_probe.py`, never run), Odds API 5M backfill (lines) (push to branch
`odds-5m`, `python -m oddsapi.history`), Odds API past props pull (push to `props-pull`,
`python -m oddsapi.prop_history`) and Odds API Pinnacle spreads pull (push to `sharp-pull`,
`python -m oddsapi.sharp_history`). The by-hand **Odds API history pull** (`odds-history.yml`) stays as
the backfill tool; its `keys` input pulls one season only. **`nba_2027` (F32, Dec 30, 2026; Ryan's OK):** the
April 2027 NBA tests read `data/odds/nba_2027.csv.gz`; a one-time scheduled task starts that pull on Apr 12,
2027 (174 days, about 3,500 credits). A day whose 11 AM snapshot is still to come is skipped. The **Referee log** is paused (see above).


## Branch cleanup (Dec 17, 2026)

Merged branches are not deleted automatically. To clear them, run the **Delete merged branches** Action (`delete-merged-branches.yml`) by hand from the Actions tab: leave "dry_run" ticked first to see the list, then run it again unticked. It deletes a branch only when every commit on it is already in main, or its head is the exact commit a merged pull request came from. It never touches main, gh-pages, a branch with an open pull request, or a branch in its "keep" input (default `shadow-log history-pull`: branches a workflow writes to or is started by). A deleted branch whose pull request merged can be restored from the PR page. Same workflow as rhyman7/fb-value-board, nfl, cfb and the hub, plus the "keep" input (audit item U31).
