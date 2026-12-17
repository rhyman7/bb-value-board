// The +EDGE look on the boards' Game, Players and Past nights pages (Nov 30, 2026; Ryan approved the
// mockup "The 17 pages left, in the new look"). Screen only: it runs when <html> has the class
// "edge-look", and everything it adds has the class pe-x, hidden in print, so paper is as before.
// It reads what game.js, players.js and archive.js have drawn, so every number is theirs.
// Team colours come from the dashboards' teamcolors.js when the page loads it (NBA game page only;
// college chips stay plain).
(function () {
  if (!document.documentElement.classList.contains("edge-look")) return;
  const MINUS = "−";
  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const hasTC = () => typeof teamColors === "function" && typeof teamVars === "function";
  const chip = (k) => hasTC() ? `<span class="wgb-chip" style="${teamVars(k)};--tc-on:${teamColors(k).on2}">${esc(k)}</span>` : `<span class="wgb-chip">${esc(k)}</span>`;
  const fill = (k, fb) => hasTC() ? teamColors(k).ink : fb;   // the team's readable-on-navy colour
  const on = (k) => hasTC() ? "#0a0f1e" : "#f4f5f7";
  const once = (el, fn) => { if (!el) return; const run = () => { if (el.children.length && !el.querySelector(".empty")) fn(); }; new MutationObserver(run).observe(el, { childList: true }); run(); };
  const path = location.pathname;

  /* ---------- Game ---------- */
  if (/game\.html$/.test(path)) {
    once(document.getElementById("page"), () => {
      const page = document.getElementById("page"), gh = page.querySelector(".gh");
      if (!gh || page.querySelector(".pe-gh")) return;
      const ts = [...gh.querySelectorAll(".gh-team")].map((t) => ({
        code: t.querySelector(".code").textContent, rec: t.querySelector(".rec").textContent, win: parseInt(t.querySelector(".win").textContent, 10) }));
      if (ts.length !== 2) return;
      const [a, h] = ts;
      gh.classList.add("pe-hide");
      gh.insertAdjacentHTML("afterend", `<section class="pe-x pe-card pe-gh">
        <div class="pe-teams"><div class="pe-t">${chip(a.code)}<span><b>${esc(a.code)}</b><small>${esc(a.rec)}</small></span></div><span class="pe-at">at</span>
        <div class="pe-t r">${chip(h.code)}<span><b>${esc(h.code)}</b><small>${esc(h.rec)}</small></span></div></div>
        <div class="pe-wp"><i style="flex:${a.win};background:${fill(a.code, "#28324f")};color:${on(a.code)}">${a.win}%</i><i style="flex:${h.win};background:${fill(h.code, "#3a4566")};color:${on(h.code)}">${h.win}%</i></div>
        <small class="pe-cap">${gh.dataset.winFrom === "cbb-moneyline" ? "The market's win chances, from the moneyline (no vig)" : gh.dataset.winFrom === "cbb-spread" ? "The market's win chances, from the spread" : gh.dataset.winFrom === "market" ? "Win chances from the projection (currently the market spread)" : gh.dataset.winFrom === "blend" ? "Win chances from the projection" : "The model's win chances"}</small></section>`);
      // the numbers table as three tiles
      const sec = [...page.querySelectorAll("section")].find((s) => /The numbers/.test(s.querySelector("h2") ? s.querySelector("h2").textContent : ""));
      const t = sec && sec.querySelector("table");
      if (t) {
        const tiles = [...t.tBodies[0].rows].map((r) => {
          const [lab, mk, md] = [...r.cells].map((c) => c.textContent.trim());
          return `<div class="pe-tile"><span>${esc(lab)}</span><b>${esc(md)}</b><small>Market: ${mk === "–" ? "no line yet" : esc(mk)}</small></div>`;
        }).join("");
        t.closest(".tbl-wrap").classList.add("pe-hide");
        t.closest(".tbl-wrap").insertAdjacentHTML("afterend", `<div class="pe-x pe-tiles">${tiles}</div>`);
      }
      // recent form as a W/L strip over each team's table
      page.querySelectorAll("section h3").forEach((h3) => {
        const m = /^(.+?): (\d+)-(\d+) last (\d+)/.exec(h3.textContent); if (!m) return;
        const tb = h3.parentNode.querySelector("tbody"); if (!tb) return;
        const res = [...tb.rows].map((r) => (r.cells[2] ? r.cells[2].textContent.trim().charAt(0) : ""));
        h3.insertAdjacentHTML("afterend", `<div class="pe-x pe-wl">${res.map((x) => `<i class="${x === "W" ? "w" : "l"}">${x}</i>`).join("")}</div>`);
      });
    });
  }

  /* ---------- Players ---------- */
  if (/players\.html$/.test(path)) {
    const mark = () => document.querySelectorAll("#tonight-body td").forEach((td) => {
      const sm = td.querySelector("small:not(.prop)"); if (!sm || sm.dataset.pe) return;
      sm.dataset.pe = "1";
      const p = parseFloat(td.firstChild && td.firstChild.textContent), s = parseFloat(sm.textContent);
      if (!isNaN(p) && !isNaN(s) && Math.abs(p - s) >= 1) sm.classList.add(p > s ? "pe-up" : "pe-dn");
    });
    const tb = document.getElementById("tonight-body");
    if (tb) { new MutationObserver(mark).observe(tb, { childList: true, subtree: true }); mark(); }
  }

  /* ---------- Past nights ---------- */
  if (/archive\.html$/.test(path)) {
    once(document.getElementById("season-body"), () => {
      const sb = document.getElementById("season-body");
      if (sb.querySelector(".pe-be")) return;
      sb.querySelectorAll(".tile").forEach((t, i) => {
        if (i > 2) return;
        const v = t.querySelector(".vs span") || t.querySelector(".vs"), p = parseFloat(v ? v.textContent : "");
        if (isNaN(p)) return;
        t.insertAdjacentHTML("beforeend", `<span class="pe-x pe-be${i === 2 ? " plain" : p >= 52.4 ? " up" : ""}"><i style="width:${Math.min(p, 100)}%"></i>${i < 2 ? '<b style="left:52.4%"></b>' : ""}</span>`);
      });
    });
    once(document.getElementById("nights-body"), () => {
      const nb = document.getElementById("nights-body");
      if (nb.querySelector(".pe-nights")) return;
      const rows = [...nb.querySelectorAll("tr[data-day]")].reverse();
      const data = rows.map((r) => { const m = /(\d+)-(\d+)/.exec(r.cells[2].textContent); return { d: r.dataset.day, w: m ? +m[1] : 0, l: m ? +m[2] : 0 }; });
      const mx = Math.max(4, ...data.map((x) => Math.max(x.w, x.l)));
      nb.insertAdjacentHTML("afterbegin", `<div class="pe-x pe-card pe-nights"><div class="pe-h"><b>Against the spread, night by night</b><small><i class="w"></i>won <i class="l"></i>lost · tap a night</small></div>
        <div class="pe-cols">${data.map((x) => `<button type="button" data-day="${x.d}" title="${x.w}-${x.l}"><span class="c"><i class="w" style="height:${(x.w / mx) * 100}%"></i><i class="l" style="height:${(x.l / mx) * 100}%"></i></span><small>${+x.d.slice(8)}</small></button>`).join("")}</div></div>`);
      const sync = () => { const cur = nb.querySelector("tr.on"); nb.querySelectorAll(".pe-cols button").forEach((b) => b.classList.toggle("on", !!cur && b.dataset.day === cur.dataset.day)); };
      new MutationObserver(sync).observe(nb, { subtree: true, attributes: true, attributeFilter: ["class"] }); sync();
    });
  }
})();
