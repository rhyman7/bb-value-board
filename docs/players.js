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
// NBA player projections page: tonight's projections from the feed, the nightly grades, and the
// backtest. On the NBA page each projection shows the consensus prop line next to it once the
// late-afternoon update has read the books, and the graded section keeps the record against those lines.
(function () {
  const L = window.LEAGUE || "nba";
  const $ = (s) => document.querySelector(s);
  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const f1 = (x) => (x == null || isNaN(x) ? "–" : Number(x).toFixed(1));
  const f2 = (x) => (x == null || isNaN(x) ? "–" : Number(x).toFixed(2));
  const STATS = [["minutes", "Min"], ["points", "Pts"], ["rebounds", "Reb"], ["assists", "Ast"], ["threes", "3PM"]];
  async function get(url) {
    try { const r = await fetch(url, { cache: "no-cache" }); return r.ok ? await r.json() : null; } catch (e) { return null; }
  }
  function dayLabel(iso) {
    const [y, m, d] = iso.split("-").map(Number);
    return new Date(y, m - 1, d).toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric" });
  }

  // the consensus line, and which side the projection is on
  function propCell(r, s) {
    const p = r.props && r.props[s];
    if (!p || p.line == null || r[s] == null) return "";
    const side = r[s] > p.line ? "O" : r[s] < p.line ? "U" : "–";
    return `<small class="prop" title="Consensus line from ${p.books} book${p.books === 1 ? "" : "s"}, over ${p.over > 0 ? "+" : ""}${p.over} / under ${p.under > 0 ? "+" : ""}${p.under}">${side} ${f1(p.line)}</small>`;
  }

  function propTable(title, pr) {
    if (!pr || !Object.keys(pr).length) return "";
    const lab = Object.fromEntries(STATS);
    const rows = Object.entries(pr).flatMap(([k, tiers]) => Object.entries(tiers).map(([g, x], i) =>
      `<tr><td>${i ? "" : lab[k]}</td><td>${g === "0+" ? "Every line" : "Off by " + esc(g.replace("+", "")) + "+"}</td><td>${x.picks ? x.w + "-" + x.l : "–"}</td><td>${x.pct == null ? "–" : f1(x.pct) + "%"}</td><td>${x.roi == null ? "–" : (x.roi > 0 ? "+" : "") + f1(x.roi) + "%"}</td></tr>`)).join("");
    return `<div><h3>${esc(title)}</h3><div class="tbl-wrap"><table>
      <thead><tr><th>Stat</th><th>Projection vs line</th><th>Record</th><th>Won</th><th>Return</th></tr></thead><tbody>${rows}</tbody></table></div></div>`;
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

  function drawTonight(feed) {
    const box = $("#tonight-body");
    if (!feed || !feed.games) { box.innerHTML = '<p class="empty">The projections feed could not be loaded.</p>'; return; }
    $("#stamp").textContent = "Updated " + new Date(feed.generatedAt).toLocaleString("en-US", { weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit", timeZoneName: "short" });
    if (L === "nba") staleNote(feed);
    const rows = [];
    for (const g of feed.games) {
      if (!g.players) continue;
      for (const side of ["away", "home"]) for (const p of g.players[side] || []) rows.push({ ...p, date: g.date, gid: g.id, site: side === "home" ? "vs" : "at" });
    }
    if (!rows.length) { box.innerHTML = '<p class="empty">No player projections in this update.</p>'; return; }
    const days = [...new Set(rows.map((r) => r.date))].sort();
    const st = { day: days[0], q: "", key: "points", asc: false, all: false };
    $("#counts").textContent = `${rows.length} players over ${days.length} day${days.length === 1 ? "" : "s"} · ` +
      (L === "cbb" ? `no college injury report: ${feed.inferredOut != null ? feed.inferredOut + " regulars" : "regulars"} who sat their team's last 2 games are counted out` : injuryCarried(feed) ? `injury list from ${injuryListTime(feed.injuryAsOf)} (could not be re-read)` : feed.injuryReport ? injuryReadNote(feed) : "injury report not read, so full rosters are assumed");
    const seg = $("#day-seg");
    seg.innerHTML = days.map((d) => `<button type="button" data-day="${d}">${dayLabel(d)}</button>`).join("");
    const head = `<thead><tr><th class="l"><button class="sort" data-k="name">Player</button></th><th class="l"><button class="sort" data-k="team">Game</button></th>` +
      STATS.map(([k, lab]) => `<th><button class="sort" data-k="${k}">${lab}</button></th>`).join("") + "</tr></thead>";
    function render() {
      seg.querySelectorAll("button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.day === st.day)));
      let list = rows.filter((r) => r.date === st.day);
      if (st.q) { const t = st.q.toLowerCase(); list = list.filter((r) => r.name.toLowerCase().includes(t) || r.team.toLowerCase() === t || r.opp.toLowerCase() === t); }
      const k = st.key;
      list.sort((a, b) => { const x = a[k], y = b[k]; const c = typeof x === "string" ? x.localeCompare(y) : x - y; return st.asc ? c : -c; });
      const more = !st.all && list.length > 50 ? list.length - 50 : 0;
      if (more) list = list.slice(0, 50);
      const body = list.map((r) => `<tr><td class="l">${esc(r.name)}</td><td class="l"><a href="game.html?id=${encodeURIComponent(r.gid)}">${esc(r.team)} ${r.site} ${esc(r.opp)}</a></td>` +
        STATS.map(([s]) => `<td>${f1(r[s])}${r.avg && r.avg[s] != null ? `<small>${f1(r.avg[s])}</small>` : ""}${propCell(r, s)}</td>`).join("") + "</tr>").join("");
      box.innerHTML = list.length ? `<div class="tbl-wrap"><table class="pl">${head}<tbody>${body}</tbody></table></div>${more ? `<p><button type="button" class="more" id="show-all">Show ${more} more players</button></p>` : ""}` : '<p class="empty">No players match.</p>';
      box.querySelectorAll("th").forEach((th) => { const b = th.querySelector("button"); if (b && b.dataset.k === st.key) th.setAttribute("aria-sort", st.asc ? "ascending" : "descending"); });
    }
    seg.addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) { st.day = b.dataset.day; render(); } });
    $("#q").addEventListener("input", (e) => { st.q = e.target.value.trim(); render(); });
    box.addEventListener("click", (e) => {
      if (e.target.closest("#show-all")) { st.all = true; render(); return; }
      const b = e.target.closest("button.sort"); if (!b) return;
      if (st.key === b.dataset.k) st.asc = !st.asc; else { st.key = b.dataset.k; st.asc = b.dataset.k === "name" || b.dataset.k === "team"; }
      render();
    });
    render();
  }

  function gradeTable(title, g) {
    if (!g || !g.player_games) return "";
    const rows = STATS.map(([k, lab]) => { const x = g[k]; const better = x.model_mae < x.season_avg_mae;
      return `<tr><td>${lab}</td><td class="${better ? "w" : ""}">${f2(x.model_mae)}</td><td>${f2(x.season_avg_mae)}</td><td>${f1(x.model_closer_pct)}%</td></tr>`; }).join("");
    return `<div><h3>${esc(title)} · ${g.player_games} players</h3><div class="tbl-wrap"><table>
      <thead><tr><th>Stat</th><th>Projection missed by</th><th>Season avg missed by</th><th>Closer</th></tr></thead><tbody>${rows}</tbody></table></div></div>`;
  }

  function drawGraded(gr) {
    const box = $("#graded-body");
    if (!gr || !gr.nights) { box.innerHTML = '<p class="empty">The first grades come the morning after the first logged night. Projections are saved before tip-off each day.</p>'; return; }
    const top = (gr.last_night_top || []).map((r) => `<tr><td class="l">${esc(r.name)}</td><td class="l">${esc(r.team)} vs ${esc(r.opp)}</td>
      <td>${f1(r.p_points)}</td><td class="w">${f1(r.a_points)}</td><td>${f1(r.p_rebounds)}</td><td class="w">${f1(r.a_rebounds)}</td>
      <td>${f1(r.p_assists)}</td><td class="w">${f1(r.a_assists)}</td><td>${f1(r.p_threes)}</td><td class="w">${f1(r.a_threes)}</td></tr>`).join("");
    box.innerHTML = `<div class="grades">${gradeTable("Last night (" + dayLabel(gr.lastNight) + ")", gr.last_night)}${gradeTable("Last 7 days", gr.last_7_days)}${gradeTable(`Season (${gr.nights} night${gr.nights === 1 ? "" : "s"})`, gr.season)}</div>
      ${top ? `<h3 style="margin-top:20px">Last night's top projected scorers: projection, then result</h3><div class="tbl-wrap"><table>
      <thead><tr><th class="l">Player</th><th class="l">Game</th><th colspan="2">Pts (proj · actual)</th><th colspan="2">Reb</th><th colspan="2">Ast</th><th colspan="2">3PM</th></tr></thead><tbody>${top}</tbody></table></div>` : ""}
      ${gr.props && Object.keys(gr.props).length ? `<h3 style="margin-top:20px">Against the prop lines</h3><p class="note">Taking the projection's side of each consensus line (median of US books, read on the late-afternoon update) at its median price. Pushes are left out. Return is per 1-unit bet. Lines move after we read them, so this is not a closing-line test.</p>
      <div class="grades">${propTable("Last night", gr.props_last_night)}${propTable("Season", gr.props)}</div>` : ""}`;
  }

  function drawBacktest(bt) {
    const box = $("#bt-body");
    if (!bt || !bt.holdout) { box.innerHTML = '<p class="empty">The backtest file could not be loaded.</p>'; return; }
    const h = bt.holdout;
    $("#cv-model").textContent = f2(h.points.model_mae) + " points";
    $("#cv-avg").textContent = f2(h.points.season_avg_mae);
    $("#bt-note").textContent = `Every regular-season game ${bt.holdout_seasons}, using only what was known before tip-off; settings were fitted on ${bt.tune_seasons}. ` +
      `Players who played and average 15+ minutes when they play (${h.player_games.toLocaleString()} player-games). ${L === "cbb" ? "In the backtest the model knows which regulars sat. On the live board it only knows who has sat his team's last 2 games (there is no college injury report), so live results should run a little worse. See the injury test below." : "In the backtest the model knows which regulars sat, the way it would from the injury report."}`;
    const rows = STATS.map(([k, lab]) => { const x = h[k];
      return `<tr><td>${lab}</td><td class="w">${f2(x.model_mae)}</td><td>${f2(x.season_avg_mae)}</td><td>${x.gain != null ? f2(x.gain) + " ± " + (x.gain_se < 0.005 ? "<0.01" : f2(x.gain_se)) : "–"}</td><td>${f1((100 * (x.season_avg_mae - x.model_mae)) / x.season_avg_mae)}%</td></tr>`; }).join("");
    const t = bt.teammates_out;
    const rows2 = t ? STATS.map(([k, lab]) => `<tr><td>${lab}</td><td class="w">${f2(t[k].model_mae)}</td><td>${f2(t[k].season_avg_mae)}</td></tr>`).join("") : "";
    box.innerHTML = `<div class="two"><div><h3>All player-games, ${esc(bt.holdout_seasons)}</h3><div class="tbl-wrap"><table>
      <thead><tr><th>Stat</th><th>Projection miss</th><th>Season avg miss</th><th>Gain</th><th>Better by</th></tr></thead><tbody>${rows}</tbody></table></div></div>
      ${t ? `<div><h3>With a regular teammate out (${t.player_games.toLocaleString()} player-games)</h3><div class="tbl-wrap"><table>
      <thead><tr><th>Stat</th><th>Projection missed by</th><th>Season avg missed by</th></tr></thead><tbody>${rows2}</tbody></table></div>
      <p class="note">This is where the projections earn most of their keep: the season average does not know who is missing.${L === "cbb" ? " On the college board this only helps once a player has already missed recent games." : ""}</p></div>` : ""}</div>`;
  }

  // college only: how well "sat the last k games in a row" picks who is out
  function drawInjuryTest(t) {
    if (!t || !t.modes) return;
    const box = document.createElement("div");
    const r = (k) => t[`miss${k}_rule`];
    const rows = [1, 2, 3].map((k) => `<tr><td>${k} game${k > 1 ? "s" : ""}${k === 2 ? " (used)" : ""}</td><td>${r(k).flagged.toLocaleString()}</td><td>${f1(r(k).flagged_sat_pct)}%</td><td>${f1(r(k).absences_caught_pct)}%</td><td>${f2(t.modes["miss" + k].minutes.model_mae)}</td></tr>`).join("");
    box.innerHTML = `<h3 style="margin-top:24px">Who is out, without an injury report (${esc(t.seasons)})</h3><div class="tbl-wrap"><table>
      <thead><tr><th>Sat this many in a row</th><th>Flagged</th><th>Flagged who sat</th><th>Absences caught</th><th>Minutes missed by</th></tr></thead><tbody>${rows}
      <tr><td>Nobody out</td><td>–</td><td>–</td><td>–</td><td>${f2(t.modes.none.minutes.model_mae)}</td></tr>
      <tr><td>Perfect injury report</td><td>–</td><td>–</td><td>–</td><td>${f2(t.modes.truth.minutes.model_mae)}</td></tr></tbody></table></div>
      <p class="note">Most college absences are one game and give no warning, so a perfect report would help more than this rule can. Points projections barely move either way; minutes do.</p>`;
    $("#bt-body").appendChild(box);
  }

  (async function boot() {
    const [feed, bt] = await Promise.all([get(L === "nba" ? "../feed/nba.json" : "../feed/cbb_players.json"), get("players_backtest.json")]);
    // the college file keys games by id and has no game list: rebuild one from the players
    if (feed && !Array.isArray(feed.games) && feed.games) {
      feed.games = Object.entries(feed.games).map(([id, e]) => ({ id, players: e, date: e.date }));
    }
    drawTonight(feed);
    drawGraded(feed && feed.playerGrades);
    drawBacktest(bt);
    if (L === "cbb") drawInjuryTest(await get("injury_test.json"));
  })();
})();
