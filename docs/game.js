// The NBA injury-list note. When the build could not read a list it carries the last one read
// (feed.injurySource "carried", feed.injuryAsOf; nbamodel/injuryreport.for_build, Dec 9, 2026).
function injuryListTime(iso) {
  const et = { timeZone: "America/New_York" }, d = new Date(iso);
  const sameDay = d.toLocaleDateString("en-US", et) === new Date().toLocaleDateString("en-US", et);
  return (sameDay ? "" : d.toLocaleDateString("en-US", { ...et, weekday: "short" }) + " ") +
    d.toLocaleTimeString("en-US", { ...et, hour: "numeric", minute: "2-digit" }) + " ET";
}
function injuryCarried(feed) { return feed.injuryReport && feed.injurySource === "carried" && !!feed.injuryAsOf; }
// Game page: one game from the feed, with how the model's number is built, how the two teams
// match up on the four factors, and each team's last ten games. LEAGUE is set by the page.
(function () {
  const L = window.LEAGUE;
  const HIDE_MODEL_TOTAL = L === "nba";   // decision 0.4 (Dec 3, 2026): the NBA model total is not shown
  const $ = (s) => document.querySelector(s);
  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const f1 = (x) => (x == null || isNaN(x) ? "–" : Number(x).toFixed(1));
  const minus = (s) => String(s).replace(/-/g, "−");
  const sgn = (x, d = 1) => (x > 0 ? "+" : x < 0 ? "−" : "") + Math.abs(x).toFixed(d);
  const amText = (v) => (v > 0 ? "+" + v : minus(String(v)));
  const american = (p) => (p >= 0.5 ? Math.round((-100 * p) / (1 - p)) : Math.round((100 * (1 - p)) / p));

  function dayLabel(iso) {
    const [y, m, d] = iso.split("-").map(Number);
    return new Date(y, m - 1, d).toLocaleDateString("en-US", { weekday: "long", month: "long", day: "numeric" });
  }
  function spreadText(m, g) {
    if (m == null) return "–";
    if (Math.abs(m) < 0.05) return "Pick";
    return m > 0 ? `${esc(g.home)} ${minus("-" + f1(m))}` : `${esc(g.away)} ${minus("-" + f1(-m))}`;
  }

  function contrib(pieces, total, unitNote, signed) {
    const max = Math.max(1, ...pieces.map((p) => Math.abs(p.pts)));
    const rows = pieces.map((p) => {
      const w = (100 * Math.abs(p.pts)) / max;
      const bar = signed
        ? `<span class="cbar"><i class="${p.pts >= 0 ? "pos" : "neg"}" style="${p.pts >= 0 ? "left:50%" : "right:50%"};width:${w / 2}%"></i></span>`
        : `<span class="cbar u"><i class="pos" style="left:0;width:${w}%"></i></span>`;
      return `<span class="lab">${esc(p.label)}</span>${bar}<span class="v">${signed ? sgn(p.pts) : f1(p.pts)}</span>`;
    }).join("");
    return `<div class="contrib">${rows}<span class="sep"></span><span class="lab sum">Model</span><span class="cap">${unitNote}</span><span class="v sum">${signed ? sgn(total) : f1(total)}</span></div>`;
  }

  function rk(r, n) {
    if (r == null) return "";
    const q = Math.min(5, 1 + Math.floor(((r - 1) * 5) / n));
    return `<span class="rk q${q}">${r}</span>`;
  }

  function matchTable(offTeam, defTeam, T, labels, nTeams) {
    const o = T[offTeam] && T[offTeam].stats, d = T[defTeam] && T[defTeam].stats;
    if (!o || !d) return "";
    const rows = Object.entries(labels).map(([k, lab]) => `<tr><td>${esc(lab)}</td>
        <td>${f1(o.off[k])} ${rk(o.ranks["off_" + k], nTeams)}</td><td>${f1(d.def[k])} ${rk(d.ranks["def_" + k], nTeams)}</td></tr>`).join("");
    return `<div><h3>${esc(offTeam)} offense vs ${esc(defTeam)} defense</h3><div class="tbl-wrap"><table>
      <thead><tr><th>Stat</th><th>${esc(offTeam)} offense</th><th>${esc(defTeam)} allows</th></tr></thead><tbody>${rows}</tbody></table></div></div>`;
  }

  function formTable(team, list) {
    if (!list || !list.length) return "";
    const su = list.filter((x) => x.result === "W").length;
    const ats = list.filter((x) => x.ats), aw = ats.filter((x) => x.ats === "W").length, al = ats.filter((x) => x.ats === "L").length;
    const rows = list.map((x) => `<tr><td>${x.date.slice(5).replace("-", "/")}</td><td class="l">${esc(x.site)} ${esc(x.opp)}</td>
        <td class="${x.result === "W" ? "w" : "dim"}">${x.result} ${esc(x.score)}</td><td>${x.line == null ? "–" : x.line > 0 ? "+" + f1(x.line) : x.line === 0 ? "PK" : minus(f1(x.line))}</td><td>${x.ats || "–"}</td></tr>`).join("");
    return `<div><h3>${esc(team)}: ${su}-${list.length - su} last ${list.length}${ats.length ? `, ${aw}-${al} against the spread` : ""}</h3><div class="tbl-wrap"><table>
      <thead><tr><th>Date</th><th class="l">Opponent</th><th>Result</th><th>Line</th><th>ATS</th></tr></thead><tbody>${rows}</tbody></table></div></div>`;
  }

  // player projections: model next to the player's season average (small, under it)
  function playerTable(team, list, out) {
    if (!list || !list.length) return "";
    const cell = (p, k) => `<td>${f1(p[k])}${p.avg && p.avg[k] != null ? `<small>${f1(p.avg[k])}</small>` : ""}</td>`;
    const rows = list.map((p) => `<tr><td class="l">${esc(p.name)}</td>${["minutes", "points", "rebounds", "assists", "threes"].map((k) => cell(p, k)).join("")}</tr>`).join("");
    return `<div><h3>${esc(team)}</h3>${out && out.length ? `<p class="note">Out: ${out.map(esc).join(", ")}</p>` : ""}<div class="tbl-wrap"><table class="pl">
      <thead><tr><th class="l">Player</th><th>Min</th><th>Pts</th><th>Reb</th><th>Ast</th><th>3PM</th></tr></thead><tbody>${rows}</tbody></table></div></div>`;
  }

  async function boot() {
    const id = new URLSearchParams(location.search).get("id");
    let feed = null;
    try { const r = await fetch(`../feed/${L}.json`, { cache: "no-cache" }); feed = r.ok ? await r.json() : null; } catch (e) { feed = null; }
    const g = feed && feed.games.find((x) => x.id === id);
    if (!g) { $("#page").innerHTML = '<p class="empty">This game is not on the board any more. <a href="./">Back to the board</a>.</p>'; return; }
    document.title = `${g.away} at ${g.home} · ${L === "nba" ? "NBA" : "College"} value board · Nightly Hardwood Slate`;
    const T = feed.teams || {};
    const nTeams = feed.nTeams || Object.keys(T).length || 30;
    // College (fix G9, Dec 16, 2026): the header leads with the market's chance (mkt_win_prob), the
    // model's own chance gets its own row, and the model's chance is never turned into a fair price.
    const CBB = L === "cbb", cbbMkt = CBB && g.mkt_win_prob != null;
    const ph = cbbMkt ? g.mkt_win_prob : g.win_prob, pa = 1 - ph;
    // the Model column of the moneyline row is the raw model's chance, not the headline win chance
    const mh = CBB ? g.win_prob : g.model_win_prob != null ? g.model_win_prob : ph, ma = 1 - mh;
    const fairCell = CBB ? "–" : `${esc(g.away)} ${amText(american(Math.min(0.995, Math.max(0.005, ma))))} · ${esc(g.home)} ${amText(american(Math.min(0.995, Math.max(0.005, mh))))}`;
    const pc = (p) => Math.round(100 * p) + "%";
    const winRow = CBB ? `<tr><td>Win chance (model's own)</td><td>${cbbMkt ? `${esc(g.away)} ${pc(pa)} · ${esc(g.home)} ${pc(ph)}` : "–"}</td><td>${esc(g.away)} ${pc(ma)} · ${esc(g.home)} ${pc(mh)}</td></tr>` : "";
    const cbbFrom = { moneyline: "the moneyline with the vig taken out", spread: "the spread (no moneyline yet)" }[g.mkt_win_from];
    const cbbNote = !CBB ? "" : cbbMkt
      ? ` The win chances above are the market's, from ${cbbFrom || "the market line"}. The model's own chance is in the table below; on past games it is worse than the market's, so it isn't turned into a fair price.`
      : " There's no market line yet, so the win chances above are the model's own, which on past games are worse than the market's.";
    const mlRow = g.mkt_ml_home != null && g.mkt_ml_away != null
      ? `<tr><td>Moneyline</td><td>${esc(g.away)} ${amText(g.mkt_ml_away)} · ${esc(g.home)} ${amText(g.mkt_ml_home)}</td><td>${fairCell}</td></tr>`
      : `<tr><td>Moneyline${CBB ? "" : " (fair)"}</td><td>–</td><td>${fairCell}</td></tr>`;
    const team = (code, p, rest, fav) => `<div class="gh-team${fav ? " fav" : ""}"><span class="code">${esc(code)}</span>
      <span class="rec">${T[code] && T[code].net != null ? `Net ${sgn(T[code].net)} per 100` : ""}${rest != null ? ` · ${rest === 0 ? "back-to-back" : rest + (rest === 1 ? " day" : " days") + " rest"}` : ""}</span>
      <span class="win">${Math.round(100 * p)}%</span></div>`;
    const labels = { efg: "Effective FG%", tov: "Turnover %", orb: "Off. rebound %", ftr: "FT rate (FTM per FGA)", tpr: "3-point rate", ortg: "Points per 100", pace: "Pace" };
    const b = g.build || { margin: [], total: [] };
    if (!g.players && L === "cbb") {   // college player projections live in their own file
      try { const r = await fetch("../feed/cbb_players.json", { cache: "no-cache" }); const pf = r.ok ? await r.json() : null; g.players = pf && pf.games && pf.games[g.id]; } catch (e) { g.players = null; }
    }
    $("#page").innerHTML = `
      <p class="crumbs"><a href="./">&larr; All games</a><span>${dayLabel(g.date)}${g.neutral ? " · neutral site" : ""}</span><a href="/${L === "cbb" ? "cbb" : "nba"}/matchup.html?game=${encodeURIComponent(g.id)}">Full matchup breakdown: luck, form, schedule, Four Factors &rarr;</a></p>
      <div class="gh" data-win-from="${esc(cbbMkt ? "cbb-" + g.mkt_win_from : g.win_prob_from || "model")}">${team(g.away, pa, g.rest && g.rest.away, pa > ph)}${team(g.home, ph, g.rest && g.rest.home, ph >= pa)}</div>
      <aside class="caveat slim"><p>The model trails the closing line (see the <a href="./#model">model record</a>). Its number is shown next to the market's for context, not as a bet.${g.win_prob_from === "market" ? " The win chances above come from the projection, which is currently the market spread." : ""}${cbbNote}</p></aside>
      <section><div class="section-head"><h2>The numbers</h2></div><div class="tbl-wrap"><table>
        <thead><tr><th>Line</th><th>Market</th><th>Model</th></tr></thead><tbody>
        <tr><td>Spread</td><td>${spreadText(g.mkt_spread, g)}</td><td>${spreadText(g.margin, g)}</td></tr>
        <tr><td>Total</td><td>${g.mkt_total == null ? "–" : f1(g.mkt_total)}</td><td>${HIDE_MODEL_TOTAL ? "–" : f1(g.total)}</td></tr>
        ${mlRow}${winRow}</tbody></table></div>${HIDE_MODEL_TOTAL ? `<p class="note">The model's own total is not shown: this season it has run about 6 points above the line and missed the final total by more than the line does, so the board uses the line for totals.</p>` : ""}</section>
      ${b.margin.length ? `<section><div class="section-head"><h2>How the spread is built</h2>
        <p class="note">Every input of the game model in points, toward ${esc(g.home)} (+) or ${esc(g.away)} (−). They add up to the model's margin.</p></div>
        ${contrib(b.margin, g.margin, `+ favors ${esc(g.home)}`, true)}</section>` : ""}
      ${b.total.length && !HIDE_MODEL_TOTAL ? `<section><div class="section-head"><h2>How the total is built</h2></div>${contrib(b.total, g.total, "points", false)}</section>` : ""}
      ${T[g.home] && T[g.home].stats ? `<section><div class="section-head"><h2>How they match up</h2>
        <p class="note">Season to date. Ranks are out of ${nTeams} (1 = best for that side of the ball; pace and 3-point rate rank highest first).</p></div>
        <div class="two">${matchTable(g.away, g.home, T, labels, nTeams)}${matchTable(g.home, g.away, T, labels, nTeams)}</div></section>` : ""}
      ${T[g.home] && T[g.home].last10 ? `<section><div class="section-head"><h2>Recent form</h2>
        <p class="note">Lines are ESPN's, from the team's side (negative = favored).</p></div>
        <div class="two">${formTable(g.away, T[g.away] && T[g.away].last10)}${formTable(g.home, T[g.home] && T[g.home].last10)}</div></section>` : ""}
      ${g.players && (g.players.home.length || g.players.away.length) ? `<section><div class="section-head"><h2>Player projections</h2>
        <p class="note">The model's projection, with the player's season average under it. Minutes come from his recent minutes and who is out${L === "cbb" ? " (there is no college injury report, so a regular who has sat his team's last 2 games is counted out, plus anyone ESPN lists)" : injuryCarried(feed) ? ` (the injury list could not be re-read for this update, so the one from ${injuryListTime(feed.injuryAsOf)} is used)` : feed.injuryReport ? "" : " (the injury report could not be read for this update, so full rosters are assumed)"}; production per minute is adjusted for the opponent. <a href="players.html">All players tonight and how the projections have done</a>.</p></div>
        <div class="two">${playerTable(g.away, g.players.away, g.players.out && g.players.out.away)}${playerTable(g.home, g.players.home, g.players.out && g.players.out.home)}</div></section>` : ""}`;
  }
  boot();
})();
