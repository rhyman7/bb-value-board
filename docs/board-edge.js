// The +EDGE look on the basketball value boards (Nov 30, 2026; Ryan approved the mockup "Basketball,
// in the +EDGE look" the same day). A page is in the look when its site-bar.js tag has
// data-look="edge" (site-bar.js puts the class "edge-look" on <html>). Screen only and display
// only: board.js draws its tables as before (they print), and calls these to draw the same numbers
// as cards beside them. Nothing new is worked out here.
// Team colours come from the dashboards' teamcolors.js (same site), loaded by the page.
(function () {
  const EDGE = document.documentElement.classList.contains("edge-look");
  const MINUS = "−";
  // NBA: the model's own total is not shown (decision 0.4, Dec 3, 2026); college still shows it
  const HIDE_MODEL_TOTAL = window.LEAGUE === "nba";
  // College: the cards lead with the market's chance, the model's own beside it, and no fair price
  // (fix G9, Dec 16, 2026; CONVENTIONS "The win chance on the basketball cards")
  const CBB = window.LEAGUE === "cbb";
  const CBB_FROM = { moneyline: "Win chances: the market's, from the moneyline (no vig). The model's own is worse than the market's.",
    spread: "Win chances: the market's, from the spread. The model's own is worse than the market's.",
    none: "Win chances: the model's own (no market line yet). Worse than the market's on past games." };
  const cbbHasMkt = (g) => g.mkt_win_prob != null;
  const topLine = (g) => g.mkt_ml_home != null && g.mkt_ml_away != null
    ? `Moneyline ${esc(g.away)} ${am(g.mkt_ml_away)} · ${esc(g.home)} ${am(g.mkt_ml_home)}`
    : g.mkt_spread != null ? "No moneyline yet" : "No market line yet";
  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const f1 = (x) => (x == null || isNaN(x) ? "–" : Number(x).toFixed(1));
  const pct = (x) => (100 * x < 1 ? "<1" : Math.round(100 * x)) + "%";
  const am = (o) => (o > 0 ? "+" : MINUS) + Math.abs(Math.round(o));
  const hasTC = () => typeof teamColors === "function" && typeof teamVars === "function";
  const ink = (k) => (hasTC() ? teamColors(k).ink : "#9ba3b8");
  function chip(k, cls) {
    if (!hasTC()) return `<span class="wgb-chip ${cls || ""}">${esc(k)}</span>`;
    return `<span class="wgb-chip ${cls || ""}" style="${teamVars(k)};--tc-on:${teamColors(k).on2}">${esc(k)}</span>`;
  }
  function lineTxt(m, g) {
    if (m == null) return "–";
    if (Math.abs(m) < 0.05) return "Pick";
    return m > 0 ? `${esc(g.home)} ${MINUS}${f1(m)}` : `${esc(g.away)} ${MINUS}${f1(-m)}`;
  }
  const tipTxt = (g) => (g.tip ? new Date(g.tip).toLocaleString("en-US", { weekday: "short", hour: "numeric", minute: "2-digit" }) : "");
  const outOf = (g, k) => (g.missing && (Array.isArray(g.missing[k]) ? g.missing[k] : g.missing[k + "_names"])) || [];

  // Games: the market spread and the model's on one track, the model's win chance for each team.
  // Where each card's win chances come from (CONVENTIONS "The win chance on the basketball cards"; fix H21)
  const winFrom = (g) => g.win_prob_from === "market" ? "Win chances: the market's, from the spread. The model's own is worse than the market's."
    : g.win_prob_from === "blend" ? "Win chances: from the projection, a blend of the model and the market spread"
    : "Win chances: the model's own (no market line yet). Worse than the market's on past games.";
  function gameCard(g) {
    const mkt = CBB && cbbHasMkt(g);
    const ph = mkt ? g.mkt_win_prob : g.win_prob, pa = 1 - ph;
    const restTxt = (rest) => rest == null ? "" : rest === 0 ? "Back-to-back" : rest + (rest === 1 ? " day" : " days") + " rest";
    // college with a market line: the model's own chance sits under the team's name (fix G9)
    // NBA (review item I16, Dec 22, 2026): the same under the name whenever the big % isn't the model's
    const own = mkt || (!CBB && g.model_win_prob != null && g.win_prob_from && g.win_prob_from !== "model");
    const mh = !CBB && g.model_win_prob != null ? g.model_win_prob : g.win_prob;
    const sub = (rest, pm) => [own ? `Model ${Math.round(100 * pm)}%` : "", restTxt(rest)].filter(Boolean).join(" · ");
    const team = (k, p, rest, fav, pm) => `<div class="eb-tr">${chip(k)}<div><b>${esc(k)}</b><small>${sub(rest, pm)}</small></div><span class="eb-pc${fav ? " fav" : ""}">${Math.round(100 * p)}%</span></div>`;
    const big = Math.max(Math.abs(g.margin), g.mkt_spread == null ? 0 : Math.abs(g.mkt_spread));
    const R = Math.max(8, Math.ceil((big + 2) / 4) * 4), x = (v) => 50 + 48 * v / R;
    const track = `<div class="eb-track"><div class="lab"><span>${esc(g.away)} by ${R}</span><span>Spread</span><span>${esc(g.home)} by ${R}</span></div><div class="ln"><span class="z" style="left:50%"></span>${
      g.mkt_spread != null ? `<span class="s" style="left:${Math.min(x(g.mkt_spread), x(g.margin))}%;width:${Math.abs(x(g.mkt_spread) - x(g.margin))}%"></span><span class="mk" style="left:${x(g.mkt_spread)}%"></span>` : ""
    }<span class="md" style="left:${x(g.margin)}%"></span></div></div>`;
    const d = g.mkt_spread == null ? null : g.margin - g.mkt_spread;
    const gap = g.mkt_spread == null
      ? `No market line yet. Model ${lineTxt(g.margin, g)}${HIDE_MODEL_TOTAL ? "" : `, total ${f1(g.total)}`}.`
      : `Market <b>${lineTxt(g.mkt_spread, g)}</b>, model <b>${lineTxt(g.margin, g)}</b>: ${Math.abs(d) < 0.05 ? "the same." : `${f1(Math.abs(d))} pts toward ${esc(d > 0 ? g.home : g.away)}.`}${HIDE_MODEL_TOTAL ? (g.mkt_total != null ? ` Total ${f1(g.mkt_total)}.` : "") : g.mkt_total != null ? ` Total ${f1(g.mkt_total)}, model ${f1(g.total)}.` : ` Model total ${f1(g.total)}.`}`;
    const out = [...outOf(g, "away"), ...outOf(g, "home")];
    // the same injury notes as the printed card (board.js card); fix H21, review finding bb F-08
    const ms = g.missing || {}, started = ms.started || [];
    return `<a class="eb-card" href="game.html?id=${encodeURIComponent(g.id)}">
      <div class="eb-top"><span>${esc(tipTxt(g))}${g.neutral ? " · Neutral site" : ""}</span><span>${topLine(g)}</span></div>
      ${team(g.away, pa, g.rest && g.rest.away, pa > ph, 1 - mh)}${team(g.home, ph, g.rest && g.rest.home, ph >= pa, mh)}
      ${CBB ? `<div class="eb-src">${CBB_FROM[mkt ? g.mkt_win_from : "none"] || CBB_FROM.none}</div>`
        : `<div class="eb-src">${winFrom(g)}</div>`}
      ${track}<div class="eb-gap">${gap}</div>
      ${out.length ? `<div class="eb-out"><b>Out:</b> ${out.map(esc).join(", ")}</div>` : ""}
      ${started.length ? `<div class="eb-out">Listed out but in the starting lineup, counted as playing: ${started.map(esc).join(", ")}</div>` : ""}
      ${ms.later_day ? `<div class="eb-out">Injuries as of today's report. Players expected back by this game are counted as playing.</div>` : ""}
      ${g.spots && g.spots.length ? `<div class="eb-spots">${g.spots.map((t) => `<span class="eb-tag">${esc(t)}</span>`).join("")}</div>` : ""}
      <span class="eb-go">Game page →</span></a>`;
  }
  const mixedFrom = (list) => new Set(list.map((g) => g.win_prob_from || "model")).size > 1;
  function games(list) {
    if (!EDGE) return "";
    return `<div class="eb-screen"><div class="eb-key"><span><i class="mk"></i>Market spread</span><span><i class="md"></i>Model</span><span>${CBB ? "Big %: the market's chance. Under each team: the model's own. Each card says where the big % comes from" : mixedFrom(list) ? "Each card says where its win chances come from" : list.some((g) => g.win_prob_from === "market") ? "Win chances come from the market spread" : list.some((g) => g.win_prob_from === "blend") ? "Win chances come from the projection" : "Win chances are the model's"}</span></div>
      <div class="eb-games">${list.map((g) => gameCard(g)).join("")}</div></div>`;
  }

  // King of the Court: each player's chance as a bar.
  function kotc(k) {
    if (!EDGE || !k || !(k.players || []).length) return "";
    const top = k.players, mx = top[0].chance || 1;
    return `<div class="eb-screen eb-kp">${top.map((p) => `<div class="r">${chip(p.team, "sm")}<div><b>${esc(p.name)}</b><small>${f1(p.proj)} projected (${f1(p.pts)}/${f1(p.reb)}/${f1(p.ast)}), season ${f1(p.avg)} · vs ${esc(p.opp)}</small><div class="eb-bar"><i style="width:${(100 * p.chance / mx).toFixed(1)}%"></i></div></div><span class="pc">${pct(p.chance)}</span></div>`).join("")}</div>`;
  }

  // Prop picks: one card each, with the blend's chance, the price and the claimed edge. Until
  // Dec 3, 2026 these read "True prob", "Fair odds" and "EV per $1"; the picks had won 50% where
  // the blend said 54%, so the labels now say what the numbers are.
  const STAT = { points: "points", rebounds: "rebounds", assists: "assists", threes: "3-pointers" };
  // While tracked (decision H-D4, fix H-D4a) a card has no claimed edge: Blend, Market and Price,
  // a muted dashed card and a "Tracked, not a pick" tag. pp.tracked comes from board.js.
  function pickCard(p, tracked) {
    return `<article class="eb-pk${tracked ? " tracked" : ""}"><div class="h">${chip(p.team, "sm")}<div><b>${esc(p.name)}</b><small>${esc(p.team)} vs ${esc(p.opp)} · projected ${f1(p.projection)}</small></div></div>
      <div class="bet">${p.side === "over" ? "Over" : "Under"} ${f1(p.line)} ${STAT[p.stat] || esc(p.stat)}<small>${am(p.price)} ${esc(p.book || "")}${p.book === "Kalshi" ? " after fee" : ""}</small></div>
      ${p.mine === false ? `<div class="src"><span class="eb-tag warn">Not your book</span> ${p.my_price != null ? `${esc(p.my_book)} has it at ${am(p.my_price)}${p.my_book === "Kalshi" ? " after fee" : ""}` : "No price at DraftKings, FanDuel or Kalshi"}</div>` : ""}
      ${tracked
        ? `<div class="nums n3"><div><span>Blend</span><b>${Math.round(100 * p.chance)}%</b></div><div><span>Market</span><b>${Math.round(100 * p.market_chance)}%</b></div><div><span>Price</span><b>${am(p.price)}</b></div></div>`
        : `<div class="nums n3"><div><span>Blend</span><b>${Math.round(100 * p.chance)}%</b></div><div><span>Price</span><b>${am(p.price)}</b></div><div><span>Claimed edge</span><b>+${(100 * p.edge).toFixed(1)}%</b></div></div>`}
      <div class="src">Blend = 30% model (${Math.round(100 * p.model_chance)}%) + 70% market (${Math.round(100 * p.market_chance)}%)${tracked ? `. <span class="eb-tag">Tracked, not a pick</span>` : ""}</div></article>`;
  }
  function picks(pp, box) {
    if (!EDGE || !pp || !(pp.tonight || []).length) return;
    const t = pp.tonight, SHOW = 6, s = pp.record && pp.record.season, tr = pp.tracked !== false;
    const cv = (pp.clv || {}).vs_pinnacle, rl = pp.release || {};
    const pts = (x) => (x > 0 ? "+" : x < 0 ? MINUS : "") + Math.abs(x).toFixed(1);
    const closeTxt = tr && ((cv && cv.n) || rl.n) ? ` Against the close:${cv && cv.n ? ` <b>${pts(cv.mean_pts)} pts</b> vs Pinnacle` : ""}${rl.n ? `${cv && cv.n ? "," : ""} <b>${pts(rl.mean_pts)} pts</b> at your books' price` : ""}.` : "";
    const card = (p) => pickCard(p, tr);
    const wrap = document.createElement("div");
    wrap.className = "eb-screen";
    wrap.innerHTML = `${s && s.picks ? `<p class="eb-rec">This season: <b>${s.w}-${s.l}${s.p ? "-" + s.p : ""}</b>, ${s.roi >= 0 ? "+" : MINUS}${Math.abs(s.roi).toFixed(1)}% over ${s.picks}${tr ? "" : " picks"}.${tr ? closeTxt : (s.said != null && s.won != null ? ` The blend said ${Math.round(100 * s.said)}%; they won ${Math.round(100 * s.won)}%; the market said ${Math.round(100 * s.market)}%.` : "")} <span class="eb-tag warn">${tr ? "Tracked, not picks" : "Not proven"}</span></p>` : ""}
      <div class="eb-picks">${t.slice(0, SHOW).map(card).join("")}</div>
      ${t.length > SHOW ? `<button type="button" class="eb-btn">Show all ${t.length}${tr ? "" : " picks"}</button>` : ""}`;
    const note = box.querySelector("#picks-switch") || box.querySelector("p.note");   // the cards sit under the My books only switch
    if (note) note.after(wrap); else box.prepend(wrap);
    const b = wrap.querySelector(".eb-btn");
    if (b) b.addEventListener("click", () => { wrap.querySelector(".eb-picks").innerHTML = t.map(card).join(""); b.remove(); });
  }

  // The longer sections fold behind headers on screen; they stay in place, so print is unchanged.
  let openFold = () => {};
  function folds(items) {
    if (!EDGE) return;
    const host = document.createElement("section");
    host.className = "eb-screen eb-folds";
    host.setAttribute("aria-label", "More on the board");
    const live = items.filter(([id]) => document.getElementById(id));
    host.innerHTML = `<div class="section-head"><h2>More on the board</h2><p class="note">Tap a header to open it.</p></div>
      <div>${live.map(([id, label, sub]) => `<button type="button" class="eb-fold" aria-expanded="false" aria-controls="${id}"><span>${label}</span><small>${sub}</small></button>`).join("")}</div>`;
    live.forEach(([id]) => document.getElementById(id).classList.add("eb-shut"));
    const first = document.getElementById(live[0] && live[0][0]);
    if (first) first.before(host);
    host.addEventListener("click", (e) => {
      const b = e.target.closest(".eb-fold"); if (!b) return;
      const s = document.getElementById(b.getAttribute("aria-controls"));
      const open = b.getAttribute("aria-expanded") !== "true";
      b.setAttribute("aria-expanded", open);
      if (s) { s.classList.toggle("eb-shut", !open); if (open) s.scrollIntoView({ behavior: "smooth", block: "start" }); }
    });
    // Second review F12 (Dec 29, 2026): open a fold without the smooth scroll, for a page that was opened at a
    // section's address (/nba/#ratings from another page). board.js then moves to it (jump()).
    openFold = (id) => {
      const b = host.querySelector(`[aria-controls="${id}"]`), s = document.getElementById(id);
      if (!b || !s) return;
      b.setAttribute("aria-expanded", "true");
      s.classList.remove("eb-shut");
    };
    // a link to a folded section (the bar's section links) opens it
    document.addEventListener("click", (e) => {
      const a = e.target.closest('a[href^="#"]'); if (!a) return;
      const id = a.getAttribute("href").slice(1), b = host.querySelector(`[aria-controls="${id}"]`);
      if (b && b.getAttribute("aria-expanded") !== "true") b.click();
    });
  }

  window.BBEDGE = { on: EDGE, games, kotc, picks, folds, openFold: (id) => openFold(id) };
})();
