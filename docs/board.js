// The NBA injury-list note. When the build could not read a list it carries the last one read
// (feed.injurySource "carried", feed.injuryAsOf; nbamodel/injuryreport.for_build, Dec 9, 2026).
function injuryListTime(iso) {
  const et = { timeZone: "America/New_York" }, d = new Date(iso);
  const sameDay = d.toLocaleDateString("en-US", et) === new Date().toLocaleDateString("en-US", et);
  return (sameDay ? "" : d.toLocaleDateString("en-US", { ...et, weekday: "short" }) + " ") +
    d.toLocaleTimeString("en-US", { ...et, hour: "numeric", minute: "2-digit" }) + " ET";
}
// Which list was read (Ryan, Dec 9, 2026): ESPN's is the usual one and is not named; the NBA's official report is.
function injuryReadNote(feed) { return feed.injurySource === "nba official report" ? "injury report read (the NBA's official report; ESPN's list could not be read)" : "injury report read"; }
function injuryCarried(feed) { return feed.injuryReport && feed.injurySource === "carried" && !!feed.injuryAsOf; }
// Basketball value board: reads the model feed, the backtest and the opening-line test and draws
// the page. LEAGUE ("nba" or "cbb") is set by the page. Nothing here is a bet signal: the backtests
// show the model trailing the closing line, and the page says so before anything else.
(function () {
  const L = window.LEAGUE;
  const BREAK_EVEN = 52.4;           // win rate needed at -110
  const $ = (s, el) => (el || document).querySelector(s);
  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const f1 = (x) => (x == null || isNaN(x) ? "–" : Number(x).toFixed(1));
  const minus = (s) => String(s).replace(/-/g, "−");
  const HIDE_MODEL_TOTAL = L === "nba";   // decision 0.4 (Dec 3, 2026); college still shows its total
  // fix H21 (review finding bb F-08): the NBA test sections still grade the model's own total; label those rows
  const DIAG_TOTAL = "<b>Totals rows are diagnostic only.</b> They grade the model's own total, which the board does not show (it has run about 6 points above the line, so the board uses the line for totals). They are kept as a record, not as a lean.";
  const NO_TOTAL = '<span title="The NBA model\'s own total is not shown: it has run about 6 points above the line, and the board uses the line for totals.">–</span>';

  async function get(url) {
    try {
      const r = await fetch(url, { cache: "no-cache" });
      return r.ok ? await r.json() : null;
    } catch (e) {
      return null;
    }
  }

  function dayLabel(iso, long) {
    const [y, m, d] = iso.split("-").map(Number);
    const dt = new Date(y, m - 1, d);
    return dt.toLocaleDateString("en-US", long ? { weekday: "long", month: "long", day: "numeric" } : { weekday: "short", month: "short", day: "numeric" });
  }

  // margins are home minus away (+ = home favored), the same sign as the market spread in the feed
  function spreadText(m, g) {
    if (m == null) return "–";
    if (Math.abs(m) < 0.05) return "Pick";
    return m > 0 ? `${esc(g.home)} ${minus("-" + f1(m))}` : `${esc(g.away)} ${minus("-" + f1(-m))}`;
  }

  function gapText(g) {
    const parts = [];
    if (g.mkt_spread != null) {
      const d = g.margin - g.mkt_spread;
      if (Math.abs(d) >= 0.05) parts.push(`spread ${f1(Math.abs(d))} pts toward ${esc(d > 0 ? g.home : g.away)}`);
      else parts.push("spread matches the market");
    }
    // NBA: the model's own total is not shown (decision 0.4, Dec 3, 2026): it ran about 6 pts above
    // the line and the board uses the line for totals. It comes back only if fix E7 passes.
    if (g.mkt_total != null && !HIDE_MODEL_TOTAL) {
      const d = g.total - g.mkt_total;
      parts.push(Math.abs(d) >= 0.05 ? `total ${f1(Math.abs(d))} ${d > 0 ? "higher" : "lower"}` : "total matches");
    }
    return parts.length ? "Model vs market: " + parts.join(", ") : "No market line yet";
  }

  const amText = (v) => (v > 0 ? "+" + v : minus(String(v)));
  // the favorite's price on the market's moneyline. The model's chance is never turned into a fair price
  // (college: fix G9, Dec 16, 2026; NBA: review item I16, Dec 22, 2026)
  function favHome(g) {
    if (g.mkt_ml_home != null && g.mkt_ml_away != null) return g.mkt_ml_home <= g.mkt_ml_away;
    return g.win_prob >= 0.5;
  }
  function mlText(g) {
    if (g.mkt_ml_home == null || g.mkt_ml_away == null) return "–";
    return favHome(g) ? `${esc(g.home)} ${amText(g.mkt_ml_home)}` : `${esc(g.away)} ${amText(g.mkt_ml_away)}`;
  }
  function gapSize(g) {
    return g.mkt_spread == null ? -1 : Math.abs(g.margin - g.mkt_spread);
  }

  // where the win chances come from (CONVENTIONS "The win chance on the basketball cards"; fix H21)
  const WIN_FROM = { market: "Win chances: the market's, from the spread. The model's own is worse than the market's.", blend: "Win chances: from the projection, a blend of the model and the market spread", model: "Win chances: the model's own (no market line yet). Worse than the market's on past games." };
  // College (fix G9, Dec 16, 2026): the big % is the market's chance (mkt_win_prob), the model's own
  // (win_prob) is shown small beside it, and the model's chance is never turned into a fair price.
  const CBB_FROM = { moneyline: "Win chances: the market's, from the moneyline (no vig). The model's own is worse than the market's.",
    spread: "Win chances: the market's, from the spread. The model's own is worse than the market's.",
    none: "Win chances: the model's own (no market line yet). Worse than the market's on past games." };
  function card(g) {
    const cbbMkt = L === "cbb" && g.mkt_win_prob != null;
    const ph = cbbMkt ? g.mkt_win_prob : g.win_prob, pa = 1 - ph, from = g.win_prob_from || "model";
    const winTitle = L === "cbb" ? CBB_FROM[cbbMkt ? g.mkt_win_from : "none"] : from === "model" ? "Model win probability" : WIN_FROM[from] || "Win probability";
    const ownPc = cbbMkt || (L === "nba" && g.model_win_prob != null && from !== "model"), mh = L === "nba" && g.model_win_prob != null ? g.model_win_prob : g.win_prob;
    const tags = [];
    if (g.neutral) tags.push('<span class="tag">Neutral site</span>');
    const team = (code, p, rest, fav, pm) => `
      <div class="bug-team${fav ? " fav" : ""}">
        <span class="code">${esc(code)}</span>
        <span class="rec">${[ownPc ? `Model ${Math.round(100 * pm)}%` : "", rest != null ? (rest === 0 ? "Back-to-back" : rest + (rest === 1 ? " day" : " days") + " rest") : ""].filter(Boolean).join(" · ")}</span>
        <span class="win" title="${winTitle}">${Math.round(100 * p)}%</span>
      </div>`;
    const foot = [`<span>${gapText(g)}</span>`];
    if (L === "cbb") foot.push(`<span>${winTitle}</span>`);
    else foot.push(`<span>${WIN_FROM[from] || ""}</span>`);
    if (g.missing) {
      const out = [];
      if (g.missing.away_names && g.missing.away_names.length) out.push(`${esc(g.away)}: ${g.missing.away_names.map(esc).join(", ")}`);
      if (g.missing.home_names && g.missing.home_names.length) out.push(`${esc(g.home)}: ${g.missing.home_names.map(esc).join(", ")}`);
      if (out.length) foot.push(`<span class="out">Out: ${out.join("; ")}</span>`);
      if (g.missing.started && g.missing.started.length) foot.push(`<span class="out">Listed out but in the starting lineup, counted as playing: ${g.missing.started.map(esc).join(", ")}</span>`);
      if (g.missing.later_day) foot.push(`<span class="out">Injuries as of today's report. Players expected back by this game are counted as playing.</span>`);
    }
    if (g.spots && g.spots.length) foot.push(`<ul class="spots" aria-label="Situational spots">${g.spots.map((t) => `<li>${esc(t)}</li>`).join("")}</ul>`);
    return `
    <a class="bug" href="game.html?id=${encodeURIComponent(g.id)}">
      <div class="bug-top"><span>${dayLabel(g.date)}</span><span>${tags.join(" ")}</span></div>
      ${team(g.away, pa, g.rest && g.rest.away, pa > ph, 1 - mh)}
      ${team(g.home, ph, g.rest && g.rest.home, ph >= pa, mh)}
      <div class="bug-lines">
        <span class="h"></span><span class="h r">Market</span><span class="h r">Model</span>
        <span>Spread</span><span class="r b">${spreadText(g.mkt_spread, g)}</span><span class="r">${spreadText(g.margin, g)}</span>
        <span>Total</span><span class="r b">${g.mkt_total == null ? "–" : f1(g.mkt_total)}</span><span class="r">${HIDE_MODEL_TOTAL ? NO_TOTAL : f1(g.total)}</span>
        <span>Moneyline</span><span class="r b">${mlText(g)}</span><span class="r">–</span>
      </div>
      <div class="bug-foot">${foot.join("")}<span class="go">Game page &rarr;</span></div>
    </a>`;
  }


  // Shown only when the board is out of date: built more than 4 hours ago with a game still to tip
  // (GitHub started the builds 13 to 22 hours late from Nov 30 to Dec 2, 2026 and the page gave no sign).
  function staleNote(feed) {
    const old = document.getElementById("stale-note");
    if (old) old.remove();
    const built = Date.parse(feed.generatedAt), now = Date.now();
    const toTip = (feed.games || []).some((g) => g.tip && Date.parse(g.tip) > now);
    if (!(now - built > 4 * 3600e3) || !toTip) return;
    const et = { timeZone: "America/New_York" };
    const d = new Date(built);
    const sameDay = d.toLocaleDateString("en-US", et) === new Date(now).toLocaleDateString("en-US", et);
    const when = (sameDay ? "" : d.toLocaleDateString("en-US", { ...et, weekday: "short" }) + " ") +
      d.toLocaleTimeString("en-US", { ...et, hour: "numeric", minute: "2-digit" }) + " ET";
    $("#stamp").insertAdjacentHTML("afterend", `<p class="stamp" id="stale-note"><strong>Board last built ${when}.</strong> Injuries and lines may have changed since. Props are read within six hours of tip.</p>`);
  }

  function drawGames(feed) {
    const box = $("#games-body");
    if (!feed || !feed.games) {
      box.innerHTML = '<p class="empty">The projections feed could not be loaded. It updates twice a day during the season.</p>';
      return;
    }
    const games = feed.games;
    const days = [...new Set(games.map((g) => g.date))].sort();
    // open on the first day with a game still to tip off (the late update runs after some games start)
    const now = Date.now();
    const upcomingDay = days.find((d) => games.some((g) => g.date === d && (!g.tip || Date.parse(g.tip) > now)));
    const state = { day: upcomingDay || days[days.length - 1] || null, sort: "time", q: "" };
    const withLine = games.filter((g) => g.mkt_spread != null).length;
    const notes = [`${games.length} games over ${days.length} day${days.length === 1 ? "" : "s"}`, `${withLine} with a market line`];
    if (L === "nba") notes.push(injuryCarried(feed) ? `injury list from ${injuryListTime(feed.injuryAsOf)} (could not be re-read)` : feed.injuryReport ? injuryReadNote(feed) : "injury report not read, so full rosters are assumed");
    $("#games-counts").textContent = notes.join(" · ");
    $("#stamp").textContent = "Updated " + new Date(feed.generatedAt).toLocaleString("en-US", { weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit", timeZoneName: "short" });
    if (L === "nba") staleNote(feed);

    const daySeg = $("#day-seg");
    daySeg.innerHTML = days.map((d) => `<button type="button" data-day="${d}">${dayLabel(d)}</button>`).join("") + '<button type="button" data-day="">All</button>';
    const sortSeg = $("#sort-seg");
    const q = $("#team-q");

    function render() {
      daySeg.querySelectorAll("button").forEach((b) => b.setAttribute("aria-pressed", String((b.dataset.day || null) === state.day)));
      sortSeg.querySelectorAll("button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.sort === state.sort)));
      let list = games.filter((g) => !state.day || g.date === state.day);
      if (state.q) {
        const t = state.q.toUpperCase();
        list = list.filter((g) => g.home.toUpperCase().includes(t) || g.away.toUpperCase().includes(t));
      }
      if (state.sort === "gap") list = [...list].sort((a, b) => gapSize(b) - gapSize(a));
      // the +EDGE look (board-edge.js): cards with a market/model track on screen, these for print
      const EB = window.BBEDGE && window.BBEDGE.on;
      box.innerHTML = list.length ? `${EB ? window.BBEDGE.games(list) : ""}<div class="cards${EB ? " eb-print-only" : ""}">${list.map((g) => card(g)).join("")}</div>` : '<p class="empty">No games match.</p>';
    }
    daySeg.addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) { state.day = b.dataset.day || null; render(); } });
    sortSeg.addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) { state.sort = b.dataset.sort; render(); } });
    if (q) q.addEventListener("input", () => { state.q = q.value.trim(); render(); });
    render();
  }

  const rec = (r) => (r && r.pct != null ? `${r.w}-${r.l}${r.p ? "-" + r.p : ""}` : "–");
  const pctCell = (r) => (r && r.pct != null ? `<span class="${r.pct >= BREAK_EVEN ? "above" : "below"}">${r.pct.toFixed(1)}%</span>` : "–");
  const vsBE = (r) => (r && r.pct != null ? `${r.pct >= BREAK_EVEN ? "+" : minus("-")}${Math.abs(r.pct - BREAK_EVEN).toFixed(1)}` : "–");

  function gapTable(title, buckets, unit) {
    const rows = Object.entries(buckets || {}).map(([k, r]) => `
      <tr><td>${esc(k.replace("+", ""))}+ ${unit}</td><td>${rec(r)}</td><td>${pctCell(r)}</td><td>${r && r.se != null ? "±" + r.se.toFixed(1) : "–"}</td><td>${vsBE(r)}</td></tr>`).join("");
    return `<div><h3>${title}</h3><div class="tbl-wrap"><table>
      <thead><tr><th>Model off the line by</th><th>W-L-P</th><th>Win %</th><th>Std. error</th><th>vs ${BREAK_EVEN}%</th></tr></thead>
      <tbody>${rows}</tbody></table></div></div>`;
  }

  function tile(big, vs, lab) {
    return `<div class="tile"><b>${big}</b><span class="vs">${vs}</span><span class="lab">${lab}</span></div>`;
  }

  function drawRecordNBA(bt) {
    const box = $("#model-body");
    if (!bt) { box.innerHTML = '<p class="empty">The backtest summary could not be loaded.</p>'; return; }
    const ae = bt.ats_every_game, te = bt.totals_every_game;
    $("#model-lede").innerHTML = `Every game from ${esc(bt.seasons)} (${bt.games.toLocaleString()} games), each projected only from what was known before tip-off, then graded against the consensus closing line.`;
    const season = (bt.by_season || []).map((s) => `<tr><td>${s.season - 1}-${String(s.season).slice(2)}</td><td>${s.games.toLocaleString()}</td><td>${f1(s.model)}</td><td>${f1(s.close)}</td><td>${rec(s.ats)}</td><td>${pctCell(s.ats)}</td></tr>`).join("");
    box.innerHTML = `
      <div class="tiles">
        ${tile(f1(bt.margin_mae.model), `vs ${f1(bt.margin_mae.close)} for the closing line`, "Average miss on the final margin, points")}
        ${tile(f1(bt.total_mae.model), `vs ${f1(bt.total_mae.close)} for the closing total`, "Average miss on the total, points")}
        ${tile(`<span class="below">${ae.pct.toFixed(1)}%</span>`, `${rec(ae)} against the spread`, `Taking the model's side every game at the close (${BREAK_EVEN}% breaks even)`)}
        ${tile(`<span class="below">${te.pct.toFixed(1)}%</span>`, `${rec(te)} on totals`, "Taking the model's over or under every game")}
      </div>
      <div class="two">
        ${gapTable("Spreads, by how far the model was off the close", bt.ats_by_gap, "pts")}
        ${gapTable("Totals, by how far the model was off the close", bt.totals_by_gap, "pts")}
      </div>
      <div><h3>By season</h3><div class="tbl-wrap"><table>
        <thead><tr><th>Season</th><th>Games</th><th>Model miss</th><th>Close miss</th><th>ATS W-L-P</th><th>Win %</th></tr></thead>
        <tbody>${season}</tbody></table></div></div>
      <p class="note">The market weight is how much of the gap between the model and the close is worth taking: ${minus(bt.market_weight.side.toFixed(2))} on spreads (±${bt.market_weight.side_se.toFixed(2)}) and ${minus(bt.market_weight.total.toFixed(2))} on totals (±${bt.market_weight.total_se.toFixed(2)}). Zero or below means the best guess is the market's number on its own. The spread figure comes from a backtest that knows who played each game, so the live board does not use it: where a line is posted, the projection is the line.</p>`;
  }

  // Ryan's situational spots, each tested against the line on its own
  function spotTable(sp) {
    if (!sp) return "";
    const cell = (t) => (t && t.pts != null ? `${t.pts > 0 ? "+" : ""}${minus(t.pts.toFixed(2))} <span class="muted">±${t.se.toFixed(2)}</span>` : "–");
    const ats = (t) => (t && t.ats ? pctCell(t.ats) + ` <span class="muted">(${t.games.toLocaleString()})</span>` : "–");
    const rows = Object.values(sp).map((v) => `<tr><td>${esc(v.label)}</td><td>${cell(v.tune)}</td><td>${cell(v.holdout)}</td><td>${ats(v.holdout)}</td><td>${cell(v.this_season)}</td></tr>`).join("");
    return `<div><h3>Situational spots against the line</h3><div class="tbl-wrap"><table>
      <thead><tr><th>Spot</th><th>Pts vs line, 2016-18</th><th>Pts vs line, 2019-23</th><th>Taking the spot's side, 2019-23</th><th>This season</th></tr></thead>
      <tbody>${rows}</tbody></table></div>
      <p class="note">Points each spot was worth against ESPN's spread in the direction the idea says (positive means it worked, for example the team in a letdown spot fell short of the line), with the standard error. To be worth adding, a spot has to move the result the same way in both periods by more than its standard error. Most flip sign between the two periods. Long road trips (2+ time zones) point the same way both times, by about half a point, but that is within about one standard error, and taking that side won 52.4%, exactly break-even. So the line mostly prices these spots. Long road trips are in the model as a small adjustment (about 1.3 points against the traveling team) and are being watched; the rest are listed on the game cards for context only. Tempo and opponent-adjusted efficiency are already the base of the ratings.</p></div>`;
  }

  // moneylines: the backtest against the closing spread's win probability, plus real prices once logged
  function mlSection(ml) {
    const x = ml && ml[L];
    if (!x) return "";
    const a = x.accuracy;
    const edges = Object.entries(x.by_edge).map(([k, v]) => `<tr><td>${k === "0%+" ? "Every game" : esc(k.replace("+", "")) + "+ better"}</td><td>${v.with_hold.bets.toLocaleString()}</td><td>${v.with_hold.win_pct.toFixed(1)}%</td><td><span class="${v.with_hold.roi_pct > 0 ? "above" : "below"}">${v.with_hold.roi_pct > 0 ? "+" : ""}${minus(v.with_hold.roi_pct.toFixed(1))}%</span> <span class="muted">±${v.with_hold.roi_se.toFixed(1)}</span></td></tr>`).join("");
    const prices = Object.entries(x.by_price).map(([k, v]) => `<tr><td>${esc(k)}</td><td>${v.bets.toLocaleString()}</td><td>${v.win_pct.toFixed(1)}%</td><td>${amText(v.avg_price_american)}</td><td><span class="${v.roi_pct > 0 ? "above" : "below"}">${v.roi_pct > 0 ? "+" : ""}${minus(v.roi_pct.toFixed(1))}%</span> <span class="muted">±${v.roi_se.toFixed(1)}</span></td></tr>`).join("");
    return `<div class="sub"><h3>Moneylines</h3>
      <p class="note">${esc(x.seasons)}, ${x.games.toLocaleString()} games. The market's win probability is more accurate than the model's (Brier score ${a.p_mkt.brier.toFixed(3)} vs ${a.p_model.brier.toFixed(3)}; lower is better), and betting the model's side whenever it rates a team higher than the price does not make money once the book's hold is paid.</p>
      <div class="two">
        <div><div class="tbl-wrap"><table><thead><tr><th>Model's win % above the price by</th><th>Bets</th><th>Won</th><th>Return</th></tr></thead><tbody>${edges}</tbody></table></div></div>
        <div><div class="tbl-wrap"><table><thead><tr><th>Price, 4%+ edge</th><th>Bets</th><th>Won</th><th>Typical price</th><th>Return</th></tr></thead><tbody>${prices}</tbody></table></div></div>
      </div>
      <p class="note">hoopR keeps closing spreads but no moneylines, so the market price here is the win probability the closing spread implies, with a standard 4.5% hold. Real moneylines are logged from now on and graded in the opening-line test below.</p></div>`;
  }

  function drawRecordCBB(bt) {
    const box = $("#model-body");
    if (!bt) { box.innerHTML = '<p class="empty">The backtest summary could not be loaded.</p>'; return; }
    const h = bt.home_games, ts = bt.this_season_so_far;
    $("#model-lede").innerHTML = `Every Division I game with a home team from ${esc(bt.holdout_seasons)} (${h.games.toLocaleString()} games), each projected only from what was known before tip-off, then graded against ESPN's spread. ESPN has no spreads in the data for 2024 to 2026.`;
    const bs = Object.entries(bt.by_season || {}).map(([s, x]) => `<tr><td>${s - 1}-${String(s).slice(2)}</td><td>${x.games.toLocaleString()}</td><td>${f1(x.model_mae)}</td><td>${f1(x.line_mae)}</td><td>${rec(x.ats_every_game)}</td><td>${pctCell(x.ats_every_game)}</td></tr>`).join("");
    const tsRow = ts && ts.games ? `<tr><td>This season</td><td>${ts.games.toLocaleString()}</td><td>${f1(ts.model_mae)}</td><td>${f1(ts.line_mae)}</td><td>${rec(ts.ats_every_game)}</td><td>${pctCell(ts.ats_every_game)}</td></tr>` : "";
    const g6 = (h.ats_by_gap || {})["6+"];
    box.innerHTML = `
      <div class="tiles">
        ${tile(f1(h.model_mae), `vs ${f1(h.line_mae)} for the line`, "Average miss on the final margin, points")}
        ${tile(`<span class="below">${h.ats_every_game.pct.toFixed(1)}%</span>`, `${rec(h.ats_every_game)} against the spread`, `Taking the model's side every game (${BREAK_EVEN}% breaks even)`)}
        ${ts && ts.games ? tile(f1(ts.model_mae), `vs ${f1(ts.line_mae)} for the line, ${ts.games} games`, "This season so far, average miss") : ""}
      </div>
      <div class="two">
        ${gapTable("Spreads, by how far the model was off the line", h.ats_by_gap, "pts")}
        <div><h3>By season</h3><div class="tbl-wrap"><table>
          <thead><tr><th>Season</th><th>Games</th><th>Model miss</th><th>Line miss</th><th>ATS W-L-P</th><th>Win %</th></tr></thead>
          <tbody>${bs}${tsRow}</tbody></table></div></div>
      </div>
      ${spotTable(bt.spots)}
      <p class="note">${g6 ? `The biggest disagreements (6+ points) went ${rec(g6)}, ${g6.pct.toFixed(1)}%. That is above ${BREAK_EVEN}% by less than one standard error (±${g6.se.toFixed(1)}), so it reads as noise, and the other buckets sit at or below break-even. ` : ""}Neutral-site games are left out: ESPN's lines for them are sometimes listed for the wrong side, which makes any record against them look far better than it is.</p>`;
  }

  function drawRatings(feed) {
    const box = $("#ratings-body");
    if (!box) return;
    if (!feed || !feed.teams) { box.innerHTML = '<p class="empty">No ratings in the feed.</p>'; return; }
    const rows = Object.entries(feed.teams).sort((a, b) => b[1].net - a[1].net)
      .map(([t, r], i) => `<tr><td>${i + 1}</td><td class="l team">${esc(t)}</td><td>${f1(r.off)}</td><td>${f1(r.def)}</td><td>${r.net > 0 ? "+" : ""}${minus(f1(r.net))}</td><td>${f1(r.pace)}</td></tr>`).join("");
    box.innerHTML = `<div class="tbl-wrap"><table>
      <thead><tr><th>Rank</th><th class="l">Team</th><th>Offense</th><th>Defense</th><th>Net</th><th>Pace</th></tr></thead>
      <tbody>${rows}</tbody></table></div>
      <p class="note">Points scored and allowed per 100 possessions against an average opponent on a neutral floor (lower defense is better), and possessions per 48 minutes. Home court is worth about ${f1(feed.homeCourt)} points.</p>`;
  }

  function drawOpeners(op) {
    const box = $("#openers-body");
    const x = op && op[L];
    if (!x || !x.games) {
      box.innerHTML = `<p class="empty">Lines have been saved since November 18, 2026, the first time and every update after, so the model can be graded at the opening line and against how the line moves. Results show here once games finish, and are read at 300+ games.</p>`;
      return;
    }
    const part = (title, s, unit) => {
      if (!s || !s.games) return "";
      const rows = Object.entries(s.by_gap || {}).map(([k, r]) => `<tr><td>${k === "0+" ? "All games" : esc(k.replace("+", "")) + "+ " + unit}</td><td>${rec(r.record_at_open)}</td><td>${pctCell(r.record_at_open)}</td><td>${r.line_moved_toward_model_pct == null ? "–" : r.line_moved_toward_model_pct.toFixed(1) + "%"}</td><td>${r.avg_move_toward_model == null ? "–" : minus(f1(r.avg_move_toward_model))}</td></tr>`).join("");
      return `<div><h3>${title}</h3><div class="tbl-wrap"><table>
        <thead><tr><th>Model off the opener by</th><th>W-L-P at open</th><th>Win %</th><th>Line moved toward model</th><th>Avg move</th></tr></thead>
        <tbody>${rows}</tbody></table></div>
        <p class="note">Average miss: model ${f1(s.mae.model_at_open)}, opener ${f1(s.mae.open)}, close ${f1(s.mae.close)}.</p></div>`;
    };
    const m = x.moneyline;
    const mlLive = m && m.games && m.by_edge ? `<div><h3>Moneylines at the last logged price</h3><div class="tbl-wrap"><table>
        <thead><tr><th>Model's win % above the no-vig price by</th><th>Bets</th><th>Won</th><th>Return</th></tr></thead>
        <tbody>${Object.entries(m.by_edge).map(([k, v]) => `<tr><td>${k === "0%+" ? "Any" : esc(k)}</td><td>${v.bets}</td><td>${v.won}</td><td>${v.roi_pct == null ? "–" : minus(v.roi_pct.toFixed(1)) + "%"} <span class="muted">${v.roi_se == null ? "" : "±" + v.roi_se.toFixed(1)}</span></td></tr>`).join("")}</tbody></table></div></div>` : "";
    box.innerHTML = `${x.note ? `<p class="note"><strong>${esc(x.note)}.</strong></p>` : ""}
      <div class="two">${part("Spreads", x.side, "pts")}${part(HIDE_MODEL_TOTAL ? "Totals: diagnostic only" : "Totals", x.total, "pts")}</div>
      ${HIDE_MODEL_TOTAL && x.total && x.total.games ? `<p class="note">${DIAG_TOTAL}</p>` : ""}
      ${mlLive}
      <p class="note">If the line keeps moving toward the model more than half the time, the model is seeing something before the market does. That is the first sign of an edge, and it shows up long before a win-loss record means anything.</p>`;
  }

  // NBA only: does the model beat the line when injury news breaks before tip (pretip.py)
  function drawPretip(pt) {
    const box = $("#openers-body");
    if (!box) return;
    const body = pt && pt.news_events ? `<div class="tbl-wrap"><table><thead><tr><th></th><th>Result</th></tr></thead><tbody>
        <tr><td>Times injury news moved the model 0.5+ points</td><td>${pt.news_events}</td></tr>
        <tr><td>Line then moved toward the model</td><td>${pt.line_moved_toward_model_pct == null ? "–" : pt.line_moved_toward_model_pct.toFixed(1) + "%"}</td></tr>
        <tr><td>Average move toward the model</td><td>${pt.avg_move_toward_model == null ? "–" : minus(f1(pt.avg_move_toward_model)) + " pts"}</td></tr>
        <tr><td>Model's side at the line when the news broke</td><td>${rec(pt.record_at_news_line)} ${pctCell(pt.record_at_news_line)}</td></tr>
        <tr><td>Same side at the last line before tip</td><td>${rec(pt.record_at_close_same_side)} ${pctCell(pt.record_at_close_same_side)}</td></tr></tbody></table></div>
        <p class="note">${pt.runs} pre-tip runs over ${pt.games_logged} games. Too early to read before a couple of hundred news events.</p>`
      : `<p class="empty">From November 18, 2026 the board re-reads the injury report every 30 minutes before tip-off, updates the model's number and logs the line. Results show here once news has moved the model and the games are over.</p>`;
    box.insertAdjacentHTML("beforeend", `<h3 style="margin-top:24px">When injury news breaks before tip</h3>
      <p class="note">If the model reacts to a late scratch before the books do, the line should keep moving its way after the news. This is where an edge is most likely to show.</p>${body}`);
  }

  // NBA only: tests on past lines (Odds API) and the live first-half record
  function drawSoft(past, tt, sm) {
    const box = $("#soft-body");
    if (!box) return;
    const r = (x) => x ? `${rec(x)}` : "–";
    const p = (x) => x && x.pct != null ? x.pct.toFixed(1) + "%" : "–";
    const fair = past && past.nba_without_injury_hindsight, t = tt && tt.nba_without_injury_hindsight;
    const pastRows = [
      fair ? `<tr><td>Spread at the morning line (2024-26)</td><td>${r(fair.side.vs_opener["0+"])}</td><td>${p(fair.side.vs_opener["0+"])}</td></tr>` : "",
      fair ? `<tr><td>Total at the morning line (2024-26)</td><td>${r(fair.total.vs_opener["0+"])}</td><td>${p(fair.total.vs_opener["0+"])}</td></tr>` : "",
      t ? `<tr><td>Team totals implied by the closing spread and total (2021-26)</td><td>${r(t.by_gap["0+"])}</td><td>${p(t.by_gap["0+"])}</td></tr>` : ""].join("");
    const live = (title, s, unit) => {
      if (!s || !s.games) return "";
      const rows = Object.entries(s.by_gap).map(([k, x]) => `<tr><td>${k === "0+" ? "Every game" : esc(k.replace("+", "")) + "+ " + unit}</td><td>${rec(x)}</td><td>${pctCell(x)}</td><td>${x.roi == null ? "–" : minus(x.roi.toFixed(1)) + "%"}</td></tr>`).join("");
      return `<div><h3>${title}</h3><div class="tbl-wrap"><table><thead><tr><th>Model off the line by</th><th>W-L-P</th><th>Win %</th><th>Return</th></tr></thead><tbody>${rows}</tbody></table></div>
        <p class="note">Average miss: model ${f1(s.mae.model)}, line ${f1(s.mae.line)}.</p></div>`;
    };
    const liveHtml = sm && sm.games ? `<div class="two">${live("First-half spreads", sm.h1_spread, "pts")}${live(HIDE_MODEL_TOTAL ? "First-half totals: diagnostic only" : "First-half totals", sm.h1_total, "pts")}</div>
      ${HIDE_MODEL_TOTAL && sm.h1_total && sm.h1_total.games ? `<p class="note">${DIAG_TOTAL}</p>` : ""}
      <p class="note">${sm.games} games through ${esc(sm.last_night)}. Taking the model's side of the consensus first-half line at its median price, read on the late-afternoon update. Too early to read before a few hundred games.</p>`
      : `<p class="empty">First-half lines are read on the late-afternoon update from November 18, 2026 and graded the next morning. The record shows here once games finish.</p>`;
    box.innerHTML = `${pastRows ? `<h3>Tested on past lines: no edge</h3><div class="tbl-wrap"><table><thead><tr><th>Taking the model's side</th><th>W-L-P</th><th>Win %</th></tr></thead><tbody>${pastRows}</tbody></table></div>
      <p class="note">The model here leaves out who sat, which it can't know at the morning line. The morning line is a noon ET consensus, about 9 hours before tip. 52.4% breaks even at −110.</p>` : ""}
      <h3 style="margin-top:20px">First half, live</h3>${liveHtml}`;
  }

  // NBA only: King of the Court, each player's chance to lead tonight's slate in PRA (nbamodel/kotc.py)
  function drawKotc(k) {
    const box = $("#kotc-body");
    if (!box) return;
    if (!k) { box.innerHTML = `<p class="empty">Starts with the next board update.</p>`; return; }
    const et = (iso) => new Date(iso).toLocaleTimeString("en-US", { timeZone: "America/New_York", hour: "numeric", minute: "2-digit" }) + " ET";
    const pct = (x) => (100 * x < 1 ? "<1" : (100 * x).toFixed(0)) + "%";
    const t = k.players || [];
    let tonight;
    if (!t.length) tonight = `<p class="empty">No games ${k.date ? "on " + esc(dayLabel(k.date, true)) : "today"}.</p>`;
    else {
      const locked = k.first_tip && new Date(k.first_tip) <= new Date();
      const games = (k.games || []).map((g) => `${esc(g.away)} at ${esc(g.home)}, ${et(g.tip)}`).join(" · ");
      const outs = (k.games || []).flatMap((g) => [...(g.out.away || []), ...(g.out.home || [])]);
      const row = (r, i) => `<tr${i === 0 ? ' class="hl"' : ""}><td><b>${esc(r.name)}</b> <span class="muted">${esc(r.team)} vs ${esc(r.opp)}, ${et(r.tip)}</span></td>
        <td><b>${pct(r.chance)}</b></td><td>${f1(r.proj)} <span class="muted">${f1(r.pts)}/${f1(r.reb)}/${f1(r.ast)}</span></td><td>${f1(r.avg)}</td></tr>`;
      tonight = `<h3>${esc(dayLabel(k.date, true))}: ${(k.games || []).length} game${(k.games || []).length === 1 ? "" : "s"}</h3>
        <p class="note">${games}. ${locked ? "Locked at the first tip." : `Place it before the first tip, ${et(k.first_tip)}; DraftKings sets the actual cutoff.`}
        The winning number is usually about <b>${Math.round(k.median_winning_pra)}</b> PRA.${outs.length ? " Listed out: " + outs.map(esc).join(", ") + "." : ""}</p>
        ${window.BBEDGE ? window.BBEDGE.kotc(k) : ""}
        <div class="tbl-wrap${window.BBEDGE && window.BBEDGE.on ? " eb-print-only" : ""}"><table><thead><tr><th>Player</th><th>Chance to lead</th><th>Projected PRA <span class="muted">pts/reb/ast</span></th><th>Season avg PRA</th></tr></thead>
        <tbody>${t.map(row).join("")}</tbody></table></div>`;
    }
    const rc = k.record;
    const rec = rc && rc.nights ? `<p class="note">Top pick won ${rc.top_pick_won} of ${rc.nights} night${rc.nights === 1 ? "" : "s"} (the chances said ${rc.expected}). The night's leader was in our top ten ${rc.leader_in_top10} time${rc.leader_in_top10 === 1 ? "" : "s"}.</p>
      <div class="tbl-wrap"><table><thead><tr><th>Night</th><th>Our pick</th><th>Leader</th></tr></thead><tbody>
      ${rc.recent.map((x) => `<tr><td>${esc(dayLabel(x.date))}</td><td>${esc(x.pick)} <span class="muted">${pct(x.pick_chance)}, ${x.pick_pra == null ? "did not play" : x.pick_pra + " PRA"}</span></td>
        <td>${x.won ? "<b>" : ""}${esc(x.leader)}${x.won ? "</b>" : ""} <span class="muted">${x.leader_pra} PRA</span></td></tr>`).join("")}</tbody></table></div>`
      : `<p class="note">No graded nights yet.</p>`;
    box.innerHTML = `<p class="note"><strong>Not proven.</strong> ${esc(k.backtest || "")}</p>${tonight}<h3 style="margin-top:20px">Record</h3>${rec}`;
  }

  // NBA only: tonight's prop picks and their record (nbamodel/proppicks.py)
  const STAT = { points: "points", rebounds: "rebounds", assists: "assists", threes: "3-pointers" };
  // A pick as shown: at its best price anywhere, or (My books only) at DraftKings' or FanDuel's price
  // when that still clears the bar. `mine` says whether the price shown is at one of his books.
  let PICKS_MINE_ONLY = false;
  // His books in words, from the build (prop_picks.json my_books; oddsapi/books.py). Second review F19: Kalshi drops
  // out of the list from the day it closes to him, and the wording follows. The fallback is for an older file.
  const myBooks = (pp, join) => { const m = (pp && pp.my_books) || ["DraftKings", "FanDuel", "Kalshi"]; return m.length > 1 ? m.slice(0, -1).join(", ") + " " + join + " " + m[m.length - 1] : (m[0] || ""); };
  function pickView(p, pp, mineOnly) {
    const my = pp.my_books || ["DraftKings", "FanDuel", "Kalshi"], bar = pp.min_edge == null ? 0.03 : pp.min_edge;
    if (my.includes(p.book)) return { ...p, mine: true };
    if (!mineOnly) return { ...p, mine: false };
    if (p.my_price == null || p.my_edge == null || p.my_edge < bar) return null;
    return { ...p, price: p.my_price, book: p.my_book, edge: p.my_edge, mine: true };
  }
  // Decision H-D4 (Dec 13, 2026; fix H-D4a): while pp.status is not "picks" the section is
  // "Tracked props": no claimed edge headline, the market's chance beside the blend, and the
  // closing-price result with the rule for showing them as picks again (pp.release).
  const LEDE_PICKS = (pp) => "Player props where a blended chance beats the best price at a US-regulated book by 3% or more. The blend is 30% the model's chance and 70% the market's own, because the model alone is overconfident. So far the blend has not beaten the market's number, so read \"claimed edge\" as the blend's claim, not a proven one. Every book is shown; a pick at a book other than " + myBooks(pp, "or") + " is marked. Kalshi prices are after its fee, and Kalshi is only compared where a player's line is one of its rungs. Picks post once prop lines are read, within six hours of tip, and are graded the next morning.";
  const ptsTxt = (x) => (x > 0 ? "+" : x < 0 ? "−" : "") + Math.abs(x).toFixed(1);
  // Decision I13 (Dec 19, 2026; fix I13a): while pp.status is "stopped" nothing is listed for tonight
  // (no table, cards or switch); the lede gives the close result that stopped them and what brings
  // them back, and the record stays.
  function stoppedLede(pp) {
    const st = pp.stop || {}, rl = pp.release || {};
    const when = pp.stopped_since ? ` on ${esc(dayLabel(pp.stopped_since, true))}` : "";
    const why = st.n ? ` At ${myBooks(pp, "or")}'s price they closed ${Math.abs(st.mean_pts).toFixed(1)} ± ${st.se_pts.toFixed(1)} points of chance worse than Pinnacle's closing price on average, beating it ${Math.round(st.beat_pct)}% of the time (${st.n} with a close).` : "";
    const back = rl.n ? ` Since the stop: ${ptsTxt(rl.mean_pts)}${rl.se_pts != null ? " ± " + rl.se_pts.toFixed(1) : ""} pts on ${rl.n} (${rl.need} needed).` : ` Since the stop: none with a close yet (${rl.need || 100} needed).`;
    return `<b>Stopped${when}, so none are listed.</b>${esc(why)} Every side is still logged, graded and closed so the record keeps building. They come back as picks only if sides made after the stop beat Pinnacle's close by more than 1 standard error over 100 or more with a close.${esc(back)}`;
  }
  function picksHead(pp) {
    const tracked = !pp || pp.status !== "picks", rl = pp && pp.release;
    const stopped = !!pp && pp.status === "stopped";
    const title = $("#picks-title"), link = $("#picks-link"), lede = $("#picks-lede");
    if (title) title.textContent = stopped ? "Tracked props: stopped" : tracked ? "Tracked props" : "Prop picks";
    if (link) link.textContent = tracked ? "Tracked props" : "Prop picks";
    if (!lede) return tracked;
    if (stopped) { lede.innerHTML = stoppedLede(pp); return tracked; }
    if (!tracked) { lede.textContent = LEDE_PICKS(pp); return tracked; }
    const close = rl && rl.n ? ` At ${myBooks(pp, "or")}'s price they have closed ${Math.abs(rl.mean_pts).toFixed(1)} points of chance ${rl.mean_pts < 0 ? "worse" : "better"} than Pinnacle's closing price on average, beating it ${Math.round(rl.beat_pct)}% of the time (${rl.n} with a close).` : "";
    lede.innerHTML = `Player props where the blend (30% the model's chance, 70% the market's own) sits 3% or more above the best price at a US-regulated book. <b>These are tracked, not picks.</b>${esc(close)} Every side is still logged, graded and closed so the record keeps building. ${esc((rl && rl.rule) || "")} Every book is shown; a side at a book other than ${myBooks(pp, "or")} is marked. Kalshi prices are after its fee, and Kalshi is only compared where a player's line is one of its rungs.`;
    return tracked;
  }
  // decision I13: the two close figures while stopped, the one that stopped them and the one since
  function stopRows(pp, pts) {
    const st = pp.stop || {}, rl = pp.release || {};
    const a = st.n ? `<tr><td>Against Pinnacle's close, at your books' price, every side</td><td>${pts(st.mean_pts)} ± ${st.se_pts.toFixed(1)} pts, beat it ${Math.round(st.beat_pct)}% (${st.n}). Stopped below 0 by 2 SE on ${st.need}+</td></tr>` : "";
    const b = `<tr><td>…sides made after the stop</td><td>${rl.n ? `${pts(rl.mean_pts)}${rl.se_pts != null ? " ± " + rl.se_pts.toFixed(1) : ""} pts, beat it ${Math.round(rl.beat_pct)}% (${rl.n})` : "none with a close yet"}. Shown as picks again above 0 by 1 SE on ${rl.need || 100}+</td></tr>`;
    return a + b;
  }
  function drawPicks(pp) {
    const box = $("#picks-body");
    if (!box) return;
    const tracked = picksHead(pp);
    if (!pp) { box.innerHTML = `<p class="empty">Prop picks start with the next late-afternoon update.</p>`; return; }
    const price = (p) => (p > 0 ? "+" : "−") + Math.abs(p);
    const pct = (x) => (100 * x).toFixed(0) + "%";
    const row = (r) => `<tr><td><b>${esc(r.name)}</b> <span class="muted">${esc(r.team)} vs ${esc(r.opp)}</span></td>
      <td><b>${r.side === "over" ? "Over" : "Under"} ${f1(r.line)}</b> ${STAT[r.stat] || esc(r.stat)}</td>
      <td>${price(r.price)} <span class="muted">${esc(r.book || "")}${r.book === "Kalshi" ? " after fee" : ""}</span>${r.mine ? "" : ` <span class="muted">(not your book${r.my_price != null ? "; " + esc(r.my_book) + " " + price(r.my_price) : ""})</span>`}</td>
      <td>${pct(r.chance)} <span class="muted">model ${pct(r.model_chance)}, market ${pct(r.market_chance)}</span></td>
      <td>${tracked ? pct(r.market_chance) : `<b>+${(100 * r.edge).toFixed(1)}%</b>`}</td><td>${f1(r.projection)}</td></tr>`;
    const stopped = pp.status === "stopped";
    const all = stopped ? [] : (pp.tonight || []);
    const t = all.map((p) => pickView(p, pp, PICKS_MINE_ONLY)).filter(Boolean).sort((a, b) => b.edge - a.edge);
    const sw = all.length ? `<p class="note" id="picks-switch"><label><input type="checkbox" id="picks-mine"${PICKS_MINE_ONLY ? " checked" : ""}> My books only (${myBooks(pp, "and")})</label>${PICKS_MINE_ONLY ? ` <span class="muted">${t.length} of ${all.length} clear the bar there</span>` : ""}</p>` : "";
    const head = `<thead><tr><th>Player</th><th>Bet</th><th>Best price</th><th>Blend</th><th>${tracked ? "Market" : "Claimed edge"}</th><th>Projection</th></tr></thead>`;
    const SHOW = 15;
    const noun = (n) => tracked ? `${n} tracked side${n === 1 ? "" : "s"}` : `${n} pick${n === 1 ? "" : "s"}`;
    const tonight = t.length ? `<h3>${esc(dayLabel(pp.generated, true))}: ${noun(t.length)}</h3>
      <div class="tbl-wrap"><table>${head}<tbody id="picks-rows">${t.slice(0, SHOW).map(row).join("")}</tbody></table></div>
      ${t.length > SHOW ? `<p><button type="button" id="picks-more">Show all ${t.length}</button></p>` : ""}`
      : stopped ? ""
      : all.length ? `<p class="empty">No ${tracked ? "side" : "pick"} clears the bar at ${myBooks(pp, "or")}.</p>`
      : `<p class="empty">None for ${esc(dayLabel(pp.generated, true))} yet. They post once prop lines are read, within six hours of tip.</p>`;
    const rc = pp.record, line = (x) => x && x.picks ? `${x.w}-${x.l}${x.p ? "-" + x.p : ""}, ${x.units >= 0 ? "+" : "−"}${Math.abs(x.units).toFixed(2)} units (${minus(x.roi.toFixed(1))}%)` : "none yet";
    // fix G10: the record at his own price carries a game-clustered ± on the return
    const lineSe = (x) => x && x.picks ? `${x.w}-${x.l}${x.p ? "-" + x.p : ""}, ${x.units >= 0 ? "+" : "−"}${Math.abs(x.units).toFixed(2)} units (${minus(x.roi.toFixed(1))}%${x.roi_se != null ? " ± " + x.roi_se.toFixed(1) : ""})` : "none yet";
    const cv = pp.clv || {}, rl = pp.release || {}, vp = cv.vs_pinnacle;
    const closeRows = (vp && vp.n ? `<tr><td>Against Pinnacle's close</td><td>${ptsTxt(vp.mean_pts)} pts on average, beat it ${Math.round(vp.beat_pct)}% of the time (${vp.n})</td></tr>` : "")
      + (stopped ? stopRows(pp, ptsTxt)
      : rl.n ? `<tr><td>Against Pinnacle's close, at your books' price</td><td>${ptsTxt(rl.mean_pts)}${rl.se_pts != null ? " ± " + rl.se_pts.toFixed(1) : ""} pts, beat it ${Math.round(rl.beat_pct)}% (${rl.n}). ${tracked ? `Shows as picks again above 0 by 1 SE on ${rl.need}+` : "Above 0 by 1 SE: shown as picks"}</td></tr>` : "");
    const record = rc ? `<div class="tbl-wrap"><table><thead><tr><th>Record (1 unit a ${tracked ? "side" : "pick"})</th><th>W-L-P, units, return</th></tr></thead><tbody>
        <tr><td>Season (best price anywhere)</td><td>${line(rc.season)}</td></tr>${closeRows}
        ${rc.by_my_price && rc.by_my_price.picks ? `<tr><td>At your books' price</td><td>${lineSe(rc.by_my_price)} (${rc.by_my_price.picks} ${tracked ? "sides" : "picks"} ${myBooks(pp, "or")} quote, each at your price)</td></tr>` : ""}
        ${rc.by_my_price_bar && rc.by_my_price_bar.picks ? `<tr><td>…still ${Math.round(100 * (pp.min_edge || 0.03))}%+ at your price</td><td>${lineSe(rc.by_my_price_bar)} (${rc.by_my_price_bar.picks})</td></tr>` : ""}
        ${rc.by_books ? `<tr><td>Best price was at your books</td><td>${line(rc.by_books.mine)}</td></tr><tr><td>Best price was at other books</td><td>${line(rc.by_books.other)}</td></tr>` : ""}
        <tr><td>Last night (${esc(rc.last_night_date)})</td><td>${line(rc.last_night)}</td></tr>
        ${Object.entries(rc.by_stat || {}).map(([s, x]) => `<tr><td>${esc((STAT[s] || s).replace(/^./, (c) => c.toUpperCase()))}</td><td>${line(x)}</td></tr>`).join("")}</tbody></table></div>
      ${rc.by_my_price && rc.by_my_price.picks ? `<p class="note">"At your books' price" grades each ${tracked ? "side" : "pick"} ${myBooks(pp, "or")} quotes at that price, the one you would actually bet (± is one standard error, by game). "Best price was at…" rows grade at the best price anywhere and only say where it was.</p>` : ""}`
      : `<p class="note">No graded picks yet.</p>`;
    box.innerHTML = `<p class="note"><strong>Not proven.</strong> ${esc(pp.backtest)}</p>${sw}${tonight}<h3 style="margin-top:20px">Record</h3>${record}`;
    const mineBox = $("#picks-mine");
    if (mineBox) mineBox.addEventListener("change", () => { PICKS_MINE_ONLY = mineBox.checked; drawPicks(pp); });
    const more = $("#picks-more");
    if (more) more.addEventListener("click", () => { $("#picks-rows").innerHTML = t.map(row).join(""); more.remove(); });
    if (window.BBEDGE && window.BBEDGE.on && t.length) {
      // on screen the picks are cards (board-edge.js); the table above stays for print
      const tw = box.querySelector(".tbl-wrap"); if (tw) tw.classList.add("eb-print-only");
      if (more) more.parentElement.classList.add("eb-print-only");
      const h = box.querySelector("h3"); if (h) h.classList.add("eb-print-only");
      window.BBEDGE.picks({ ...pp, tonight: t, tracked }, box);
    }
  }

  // NBA only: US-book spreads that beat Pinnacle's fair price (nbamodel/sharp.py)
  function drawSharp(sp) {
    const box = $("#sharp-body");
    if (!box) return;
    if (!sp) { box.innerHTML = `<p class="empty">Starts with the next pre-tip update.</p>`; return; }
    const price = (p) => (p > 0 ? "+" : "−") + Math.abs(p);
    const pts = (x) => (x > 0 ? "+" : x < 0 ? "−" : "") + Math.abs(x);
    const etDay = (iso) => new Date(iso).toLocaleDateString("en-US", { timeZone: "America/New_York" });
    const fresh = sp.read_at && etDay(sp.read_at) === etDay(new Date().toISOString());
    const t = fresh ? (sp.tonight || []) : [];
    const when = sp.read_at ? new Date(sp.read_at).toLocaleTimeString("en-US", { timeZone: "America/New_York", hour: "numeric", minute: "2-digit" }) + " ET" : "";
    // review item I17: tracked, not bets, until the release rule passes (sharp.release)
    const tracked = sp.status !== "bets", tag = `<span class="eb-tag">Tracked, not a bet</span>`;
    if (!tracked) document.querySelectorAll('#sharp h2, a[href="#sharp"], [aria-controls="sharp"] span').forEach((e) => { e.textContent = e.textContent.replace(/^Tracked: (.)/, (_, c) => c.toUpperCase()); });
    const row = (r) => `<tr><td>${tracked ? `${esc(r.team)} ${pts(r.spread)}` : `<b>${esc(r.team)} ${pts(r.spread)}</b>`} <span class="muted">${esc(r.away)} at ${esc(r.home)}</span></td>
      <td>${price(r.price)} <span class="muted">${esc(r.book)}</span>${r.mine === false ? `<br><span class="muted">Not your book. ${r.my_book ? `${esc(r.my_book)} ${pts(r.my_spread)} ${price(r.my_price)}, +${(100 * r.my_ev).toFixed(1)}%` : "Nothing at DraftKings or FanDuel clears 2%"}</span>` : ""}</td>
      <td>${(100 * r.fair).toFixed(0)}%</td><td>${tracked ? `<span class="muted">+${(100 * r.ev).toFixed(1)}%</span>` : `<b>+${(100 * r.ev).toFixed(1)}%</b>`}</td>
      <td><span class="muted">${esc(r.home)} ${pts(r.pin_spread)}, ${price(r.pin_home_price)}/${price(r.pin_away_price)}</span></td></tr>`;
    const tonight = t.length ? `<h3>As of ${esc(when)}: ${t.length} spread${t.length === 1 ? "" : "s"}${tracked ? " " + tag : ""}</h3>
      <div class="tbl-wrap"><table><thead><tr><th>${tracked ? "Side" : "Bet"}</th><th>Price</th><th>Fair chance</th><th>Claimed edge</th><th>Pinnacle</th></tr></thead><tbody>${t.map(row).join("")}</tbody></table></div>`
      : `<p class="empty">${fresh ? `None as of ${esc(when)}.` : "None yet today. The check runs every 30 minutes from the late-afternoon update until tip."}</p>`;
    // split by where Ryan bets (fix H22, Dec 14, 2026; review finding bb F-07): DraftKings and FanDuel
    // (Kalshi has no NBA spreads here) against games flagged only at other books
    const rc = sp.record, bb = (rc && rc.by_books) || {};
    const cp = (c) => c && c.n ? `${minus((c.mean > 0 ? "+" : "") + c.mean.toFixed(1))}%${c.se != null ? " ± " + c.se.toFixed(1) : ""}, beat it ${Math.round(c.beat_pct)}% (${c.n})` : "–";
    const rl = sp.release;
    const relTxt = rl ? `They show as bets only once the value against Pinnacle's close at DraftKings and FanDuel is above zero by 1 standard error on ${rl.need}+ spreads. Now: ${rl.n ? cp({ ...rl, beat_pct: bb.mine.clv_pin.beat_pct }) : "none yet"}.` : "";
    const recRow = (label, x) => `<tr><td>${label}</td><td>${cp(x && x.clv_pin)}</td><td>${x && x.bets ? `${x.w}-${x.l}${x.p ? "-" + x.p : ""}` : "none yet"}</td>
        <td>${x && x.bets ? `${x.units >= 0 ? "+" : "−"}${Math.abs(x.units).toFixed(2)} (${minus(x.roi.toFixed(1))}%)` : "–"}</td>
        <td>${x && x.avg_clv_pts != null ? `${pts(x.avg_clv_pts)} pts, better ${Math.round(x.beat_close_pct)}% of the time` : "–"}</td></tr>`;
    const record = rc && rc.bets ? `<div class="tbl-wrap"><table><thead><tr><th>First flag of each game, 1 unit</th><th>Against Pinnacle's close</th><th>W-L-P</th><th>Units, return</th><th>Versus the last US line before tip</th></tr></thead><tbody>
        ${rc.by_books ? recRow("At DraftKings or FanDuel", bb.mine) + recRow("Only at other books", bb.other) : ""}
        ${recRow(rc.by_books ? "All books" : "Every flag", rc)}</tbody></table></div>
        ${rc.by_books ? `<p class="note">"At DraftKings or FanDuel" grades the first flag there in each game; "Only at other books" grades games never flagged there. Together they are every game once. "Against Pinnacle's close" is what the spread and price were worth, per $1, at Pinnacle's last no-vig line before tip (± is one standard error). Games before Dec 1 have no logged close.</p>` : ""}`
      : `<p class="note">No graded spreads yet.</p>`;
    box.innerHTML = `<p class="note"><strong>${tracked ? "Tracked, not bets. No stake." : "Not proven."}</strong> ${tracked ? relTxt + " " : ""}${esc(sp.backtest || "")}</p>${tonight}<h3 style="margin-top:20px">Record</h3>${record}`;
  }

  // fill the warning's numbers from the latest backtest so it never goes stale
  function drawCaveat(bt) {
    const set = (id, v) => { const el = document.getElementById(id); if (el && v != null) el.textContent = v; };
    if (!bt) return;
    const m = L === "nba" ? bt.margin_mae : { model: bt.home_games.model_mae, close: bt.home_games.line_mae };
    const a = L === "nba" ? bt.ats_every_game : bt.home_games.ats_every_game;
    set("cv-model", f1(m.model)); set("cv-close", f1(m.close)); set("cv-ats", a.pct.toFixed(1) + "%");
  }

  // Second review F12 (Dec 29, 2026): a page opened at a section's address (the bar's Prop picks, Team ratings
  // and Model record links, from another page) landed short of it or on a folded section, because the browser
  // jumps before the sections above are drawn and before the folds exist. So move to the named section once the
  // board is drawn, and again as each late piece arrives. It stops for good at the reader's first scroll, tap or
  // key, so the page never pulls them back. Screen only; nothing is worked out here.
  let JUMP = true;
  ["wheel", "touchstart", "keydown", "mousedown"].forEach((ev) =>
    window.addEventListener(ev, () => { JUMP = false; }, { once: true, passive: true, capture: true }));
  function jump() {
    if (!JUMP) return;
    const id = (location.hash || "").slice(1);
    if (!/^[a-z][a-z0-9-]*$/i.test(id)) return;
    const s = document.getElementById(id);
    if (!s || s.tagName !== "SECTION") return;
    if (window.BBEDGE && window.BBEDGE.openFold) window.BBEDGE.openFold(id);
    s.scrollIntoView({ block: "start" });
  }
  const then = (draw) => (x) => { draw(x); jump(); };

  // On a phone the warning's text opens from "Read why" (review item I15, Dec 30, 2026); board.css hides it there only.
  const why = document.getElementById("cv-more");
  if (why) {
    document.documentElement.classList.add("cv-fold");
    why.addEventListener("click", () => {
      const open = why.getAttribute("aria-expanded") !== "true";
      why.setAttribute("aria-expanded", String(open));
      why.textContent = open ? "Hide" : "Read why";
    });
  }

  async function boot() {
    const [feed, bt, op, ml] = await Promise.all([get(`../feed/${L}.json`), get(`../${L}/backtest.json`), get("../openers.json"), get("../moneyline.json")]);
    drawCaveat(bt);
    drawGames(feed);
    if (L === "nba") { get("kotc.json").then(then(drawKotc)); get("prop_picks.json").then(then(drawPicks)); get("sharp.json").then(then(drawSharp)); }
    if (L === "nba") { drawRecordNBA(bt); drawRatings(feed); } else drawRecordCBB(bt);
    const mlHtml = mlSection(ml);
    if (mlHtml) $("#model-body").insertAdjacentHTML("beforeend", mlHtml);
    drawOpeners(op);
    if (window.BBEDGE) window.BBEDGE.folds([
      ["sharp", "Tracked: sharp-price spreads", "US-book spreads that beat Pinnacle's fair price"],
      ["ratings", "Team ratings", "Every team, adjusted for who they have played"],
      ["model", "Model record", "The backtest against the closing line"],
      ["openers", "Opening-line test", "Graded against the first line posted"],
      ["soft", "Softer markets", "First halves, team totals and props"],
    ]);
    jump();
    if (L === "nba") {
      const [past, tt, sm, pt] = await Promise.all([get("../opening_lines_test.json"), get("../team_totals_test.json"), get("soft_markets.json"), get("pretip.json")]);
      drawSoft(past, tt, sm);
      drawPretip(pt);
      jump();
    }
  }
  boot();
})();
