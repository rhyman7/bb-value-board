"""What's live (basketball): the list of every model change that is live but provisional.

    python scripts/whats_live.py          # rewrite docs/whats-live/index.html
    python scripts/whats_live.py --list   # print the list with each setting's current value
    python scripts/whats_live.py --check  # exit 1 if the list and the code disagree, or the page is stale

data/whats_live.json is the list: each provisional change, where its setting lives and the rule
that decides it (the keep rule in CONVENTIONS.md). --check fails when:
  - a setting in the list can't be found in the code any more (renamed, removed, moved);
  - a line under nbamodel/, cbbmodel/ or oddsapi/ says "provisional" without "[whats_live: <row id>]"
    naming a row of the list (a provisional change applied without adding it here, including a second
    one in a file another row already names; Dec 3, 2026, fix A4), or names a row that isn't there;
  - a row's "status" doesn't match its list ("applied" rows are "live", "waiting" rows are "waiting":
    a trade-off recorded but not applied; decision 0.3, Dec 3, 2026; fix D3), a "waiting" row has no
    flip that turns it on (its shadow column), or a row is listed twice;
  - a row applied on or after Dec 3, 2026 (not "before_0_3") doesn't say how it was kept ("kept": "rule" or "fix") or its
    basis calls it a trade-off: a trade-off waits, it is never applied.
scripts/whats_live_reach.py is the other half: it proves each listed setting changes the board.
It is deliberately not a pytest test of the board builds' own run: tests/test_whats_live.py calls
check() so a pull request shows it, but a board build never depends on this file.

Standard library only: settings are read as text, nothing is imported.

The page (docs/whats-live/index.html, Dec 9, 2026) is the football repo's page for basketball's list:
the same layout and styles, each setting's current value read from the code when the page is
written. --check also fails when the committed page is not what this script would write now (a
setting or a row changed and the page was not regenerated); the What's live reach Action runs it on
pull requests. check() leaves the page out, because the NBA board build runs pytest and a stale page
must never stop a board. No board build writes or reads the page.
"""
from __future__ import annotations

import html
import json
import re
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIST = ROOT / "data" / "whats_live.json"
PAGE = ROOT / "docs" / "whats-live" / "index.html"
REPO = "https://github.com/rhyman7/bb-value-board"
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
SECTIONS = ("applied", "waiting", "fitted")     # live changes, changes waiting (switched off), fitted values due a check
STATUS = {"applied": "live", "waiting": "waiting", "fitted": "live"}
WAITING_FROM = "2026-12-03"                     # decision 0.3: rows applied on or after this date can't be trade-offs
#   (from Dec 7, 2026; it was "after"). nba-win-chance-from-projection was applied Dec 3 at 6:33 PM ET, before the
#   decision (about 10:10 PM ET); it carries "before_0_3": true and is exempt (decision 0.3 is not retroactive).


def value(s: dict):
    """A setting's current value, read from its file. None if it is not there."""
    f = ROOT / s["file"]
    if not f.is_file():
        return None
    text = f.read_text()
    if "json" in s:
        v = json.loads(text)
        for k in s["json"]:
            if not isinstance(v, dict) or k not in v:
                return None
            v = v[k]
        return v
    m = re.search(s["regex"], text, re.M | re.S)
    return re.sub(r"\s+", " ", m.group(1)).strip() if m else None


def shown(s: dict, v) -> str:
    if v is None:
        return "NOT FOUND"
    if s.get("show") == "points":                    # a long table of pairs: say how many, not all of them
        return str(str(v).count("(")) + " points, from 0 to 1"
    return json.dumps(v) if not isinstance(v, str) else v


def day(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{MONTHS[d.month - 1]} {d.day}, {d.year}"


def problems(data: dict) -> list[str]:
    out, named, seen = [], set(), set()
    for sec in SECTIONS:
        for e in data.get(sec, []):
            if e.get("id") in seen:
                out.append(f"{e['id']}: listed twice")
            seen.add(e.get("id"))
            if e.get("status") != STATUS[sec]:
                out.append(f"{e.get('id', '?')}: \"status\" is {e.get('status')!r}; rows in \"{sec}\" are {STATUS[sec]!r}")
            if sec == "waiting" and (not e.get("flip") or "skip" in e["flip"]):
                out.append(f"{e.get('id', '?')}: a waiting row needs a flip that turns it on (its shadow column), not a skip")
            if sec == "applied" and e.get("since", "") >= WAITING_FROM and not e.get("before_0_3"):
                if e.get("kept") not in ("rule", "fix"):
                    out.append(f"{e.get('id', '?')}: applied on or after Dec 3, 2026 without \"kept\": \"rule\" or \"fix\"; a trade-off waits (decision 0.3)")
                if "trade-off" in e.get("basis", "").lower():
                    out.append(f"{e.get('id', '?')}: its basis says trade-off; since Dec 3, 2026 a trade-off goes in \"waiting\", switched off")
            named.update(e.get("code", []))
            for s in e["settings"]:
                named.add(s["file"])
                if value(s) is None:
                    out.append(f"{e['id']}: setting {s['label']} was not found in {s['file']}")
            for k in ("id", "league", "since", "title", "what", "off", "unseen", "rule"):
                if sec in ("applied", "waiting") and not e.get(k):
                    out.append(f"{e.get('id', '?')}: no {k}")
    ids = {e["id"] for sec in SECTIONS for e in data.get(sec, [])}
    for pkg in ("nbamodel", "cbbmodel", "oddsapi"):
        for f in sorted((ROOT / pkg).glob("*.py")):
            rel = f.relative_to(ROOT).as_posix()
            lines = f.read_text().splitlines()
            for i, line in enumerate(lines):
                if not re.search(r"provisional", line, re.I):
                    continue
                # Each mention names its row (Dec 3, 2026, fix A4): a second provisional change in a file
                # another row already names is caught too. The tag may sit on the next two lines.
                tags = re.findall(r"whats_live: ([\w-]+)", " ".join(lines[i:i + 3]))
                if not tags:
                    out.append(f'{rel}:{i + 1} says "provisional" without naming its row: add "[whats_live: <row id>]"')
                for t in tags:
                    if t not in ids:
                        out.append(f"{rel}:{i + 1} names whats_live row {t}, which is not in data/whats_live.json")
                    elif rel not in named:
                        out.append(f"{rel} is tagged for {t} but that row's settings or code don't name the file")
    return out


def esc(x) -> str:
    return html.escape(str(x), quote=True)


def doc_link(d: str) -> str:
    """A repo document as a link; a Project doc (claude/...) as plain text, since it is private."""
    if d.startswith("claude/"):
        return f'<span class="doc">{esc(d)}</span>'
    name, _, section = d.partition(": ")
    label = f"{name}, “{section}”" if section else name
    return f'<a href="{REPO}/blob/main/{esc(name)}">{esc(label)}</a>'


def settings_html(e: dict) -> str:
    rows = "".join(f'<div><dt>{esc(s["label"])}</dt><dd>{esc(shown(s, value(s)))}</dd><dd class="where">{esc(s["file"])}</dd></div>'
                   for s in e["settings"])
    return f'<dl class="set">{rows}</dl>'


def edge_extras(applied: list, rc: dict, by: dict) -> tuple[str, str]:
    """The +EDGE look's screen-only pieces (class wl-x, hidden in print): a timeline of when each
    change went live, up to the recheck, and the league filter over the cards."""
    days = sorted({e["since"] for e in applied})
    if not days:
        return "", ""
    d0, d1 = date.fromisoformat(days[0]), date.fromisoformat(days[-1])
    span = max((d1 - d0).days, 1)
    def x(iso: str) -> float:  # first change at 4%, last at 82%; the recheck sits past a break at 96%
        return 4 + (date.fromisoformat(iso) - d0).days / span * 78
    dots, labs, last = [], [], -99.0
    for iso in days:
        here = [e for e in applied if e["since"] == iso]
        for i, e in enumerate(here):
            dots.append(f'<span class="wl-pt {esc(e["league"].lower())}" style="left:{x(iso):.1f}%;bottom:{30 + i * 16}px" title="{esc(e["title"])}"></span>')
        if x(iso) - last >= 12:
            last = x(iso)
            labs.append(f'<span class="wl-lab" style="left:{x(iso):.1f}%">{day(iso).split(",")[0]}</span>')
    rows = max(sum(1 for e in applied if e["since"] == iso) for iso in days)
    end = day(rc["date"])
    timeline = (f'<section class="wl-x wl-when" aria-label="When each went live"><h2>When each went live</h2>'
                f'<div class="wl-time" style="height:{60 + rows * 16}px"><span class="wl-axis"></span>{"".join(dots)}{"".join(labs)}'
                f'<span class="wl-gap"></span><span class="wl-endmark"></span><span class="wl-end"><b>{end.split(",")[0]}</b> recheck</span></div>'
                '<p class="wl-key"><span><i class="nba"></i>NBA</span><span><i class="college"></i>College</span></p></section>')
    btn = lambda f, label, n, on: f'<button type="button" data-f="{f}" aria-pressed="{"true" if on else "false"}">{label} <small>{n}</small></button>'
    filters = ('<div class="wl-x wl-filter" role="group" aria-label="League">' + btn("", "All", len(applied), True) +
               btn("NBA", "NBA", by["NBA"], False) + btn("College", "College", by["College"], False) + "</div>")
    return timeline, filters


def render(data: dict) -> str:
    applied, waiting = data["applied"], data.get("waiting", [])
    rc = data["recheck"]
    order = {"NBA": 0, "College": 1}
    cards = []
    for e in sorted(applied, key=lambda e: (order[e["league"]], e["since"])):
        prs = " ".join(f'<a href="{REPO}/pull/{n}">#{n}</a>' for n in e.get("prs", []))
        docs = "".join(f"<li>{doc_link(d)}</li>" for d in e.get("docs", []))
        cards.append(f"""
<article class="item" id="{esc(e['id'])}" data-lg="{esc(e['league'])}">
  <header><span class="chip {esc(e['league'].lower())}">{esc(e['league'])}</span><span class="area">{esc(e['area'])}</span>
    <h3>{esc(e['title'])}</h3><p class="since">Live since {day(e['since'])} · {esc(e['basis'])}</p></header>
  <p>{esc(e['what'])}</p>
  <div class="cols">
    <div><h4>Setting now</h4>{settings_html(e)}<p class="off"><strong>To turn it off:</strong> {esc(e['off'])}</p></div>
    <div><h4>What decides it</h4><p class="rule">{esc(e['rule'])}</p><p class="unseen"><strong>Judged on:</strong> {esc(e['unseen'])}</p></div>
  </div>
  <footer><ul>{docs}</ul>{f'<span class="prs">Pull requests {prs}</span>' if prs else ''}</footer>
</article>""")
    held_rows = "".join(f"""<tr id="{esc(e['id'])}"><td class="l"><span class="chip {esc(e['league'].lower())}">{esc(e['league'])}</span></td>
<td class="l t"><strong>{esc(e['title'])}</strong><br><small>Waiting since {day(e['since'])}</small></td><td class="l">{settings_html(e)}</td>
<td class="w">{esc(e.get('why') or e.get('basis', ''))}</td><td class="w">{esc(e['rule'])}</td></tr>""" for e in waiting)
    by = {k: sum(1 for e in applied if e["league"] == k) for k in order}
    held = (f'<div class="scroll"><table class="m-cards"><thead><tr><th></th><th>Change</th><th>Value now</th><th>Why it waits</th><th>What decides it</th></tr></thead><tbody>{held_rows}</tbody></table></div>'
            if waiting else '<p class="note"><strong>None right now.</strong></p>')
    timeline, filters = edge_extras(applied, rc, by)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<meta name="robots" content="noindex">
<link rel="icon" href="/favicon.ico" sizes="32x32">
<title>What's live: basketball · +EDGE</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Archivo:wdth,wght@62..125,400..800&display=swap">
<link rel="stylesheet" href="/site.css?v=20261128">
<style>
/* GENERATED by scripts/whats_live.py from data/whats_live.json (the football repo's page, for basketball). Don't edit this file: edit the
   list or the script and run it. Same dark look as the rest of the site. */
:root {{
  --page: #131416; --surface: #1b1d21; --raised: #24272c; --ink: #f2f1ee; --ink-2: #9da2ab;
  --grid: #2a2e35; --axis: #4a505a; --rule: #353a42; --turf: #1b5e3a; --chalk: #f6f8f3;
  --flag: #fbbf24; --flag-ink: #241d00; --link: #f2f1ee;
  --display: "Archivo", "Helvetica Neue", Arial, sans-serif;
  --sans: "Archivo", "Helvetica Neue", Arial, system-ui, sans-serif;
  --mono: ui-monospace, "SF Mono", Menlo, Consolas, monospace;
  --gutter: clamp(16px, 4vw, 40px);
  color-scheme: dark;
}}
h1, h2, .tile .value {{ font-stretch: 75%; }}
h1 {{ font-size: clamp(36px, 8vw, 64px); line-height: 0.95; }}
*, *::before, *::after {{ box-sizing: border-box; }}
body {{ margin: 0; background: var(--page); color: var(--ink); font: 400 15px/1.5 var(--sans); font-variant-numeric: tabular-nums; -webkit-font-smoothing: antialiased; }}
h1, h2, h3, h4, p, ul, dl, dd {{ margin: 0; }}
a {{ color: var(--link); }}
.wrap {{ max-width: 1180px; margin-inline: auto; padding: 0 var(--gutter) 72px; display: grid; gap: 48px; }}
header.top {{ display: grid; gap: 14px; padding-top: 40px; }}
/* The shared page frame (Nov 28, 2026; rhyman7.github.io's DESIGN.md and /site.css). Screen only. */
@media screen {{
  :root {{ --gutter: 22px; }}
  .wrap {{ max-width: 1280px; gap: 32px; }}
  header.top.wgb-title {{ display: flex; }}
  h1.wgb-h1 {{ font: 800 48px/1.08 var(--sans); font-stretch: normal; letter-spacing: -0.01em; }}
  header.top-note {{ margin-top: -16px; }}
}}
@media screen and (max-width: 760px) {{
  :root {{ --gutter: 16px; }}
  header.top.wgb-title {{ padding-top: 24px; }}
  h1.wgb-h1 {{ font-size: 28px; }}
}}
h1 {{ font: 800 clamp(36px, 10.5vw, 112px)/0.86 var(--display); letter-spacing: 0.005em; }}
h2 {{ font: 800 34px/1 var(--display); letter-spacing: 0.01em; }}
h3 {{ font-size: 19px; line-height: 1.25; font-weight: 750; }}
h4 {{ font-size: 12.5px; font-weight: 700; letter-spacing: 0.07em; text-transform: uppercase; color: var(--ink-2); margin-bottom: 8px; }}
.lede {{ font-size: 18px; line-height: 1.45; max-width: 66ch; color: var(--ink-2); }}
.note {{ font-size: 13.5px; line-height: 1.5; color: var(--ink-2); max-width: 80ch; }}
section {{ display: grid; gap: 18px; min-width: 0; }}
.tiles {{ display: flex; flex-wrap: wrap; border-top: 2px solid var(--ink); border-bottom: 1px solid var(--rule); }}
.tile {{ flex: 1 1 200px; padding: 14px 20px 16px 0; display: grid; gap: 2px; align-content: start; }}
.tile + .tile {{ padding-left: 20px; border-left: 1px solid var(--rule); }}
.tile .label {{ font-size: 13px; color: var(--ink-2); font-weight: 600; }}
.tile .value {{ font: 800 44px/1 var(--display); white-space: nowrap; }}
.tile .sub {{ font-size: 13px; color: var(--ink-2); }}
@media (max-width: 520px) {{ .tile + .tile {{ padding-left: 0; border-left: 0; border-top: 1px solid var(--rule); }} }}
.items {{ display: grid; gap: 14px; }}
.item {{ background: var(--surface); border: 1px solid var(--rule); border-radius: 6px; padding: 18px 20px; display: grid; gap: 12px; }}
.item header {{ display: grid; grid-template-columns: auto 1fr; gap: 4px 10px; align-items: center; }}
.item header h3, .item header .since {{ grid-column: 1 / -1; }}
.area {{ font-size: 12.5px; font-weight: 700; letter-spacing: 0.07em; text-transform: uppercase; color: var(--ink-2); }}
.since {{ font-size: 13px; color: var(--ink-2); }}
.cols {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 300px), 1fr)); gap: 16px 32px; border-top: 1px solid var(--grid); padding-top: 12px; }}
.set {{ display: grid; gap: 6px; }}
.set div {{ display: grid; grid-template-columns: minmax(0, auto) 1fr; gap: 0 12px; align-items: baseline; }}
.set dt {{ font: 600 13px/1.4 var(--mono); overflow-wrap: anywhere; }}
.set dd {{ font: 700 13.5px/1.4 var(--mono); overflow-wrap: anywhere; }}
.set dd.where {{ grid-column: 1 / -1; font: 400 12px/1.4 var(--mono); color: var(--ink-2); }}
.off, .unseen {{ font-size: 13.5px; color: var(--ink-2); margin-top: 8px; }}
.rule {{ font-size: 14.5px; }}
.item footer {{ display: flex; flex-wrap: wrap; gap: 6px 24px; justify-content: space-between; border-top: 1px solid var(--grid); padding-top: 10px; font-size: 12.5px; color: var(--ink-2); }}
.item footer ul {{ list-style: none; padding: 0; display: flex; flex-wrap: wrap; gap: 4px 18px; }}
.doc {{ font-family: var(--mono); font-size: 12px; }}
.chip {{ display: inline-block; padding: 2px 9px; border-radius: 3px; font-weight: 800; font-size: 12px; letter-spacing: 0.02em; border: 1.5px solid var(--ink); justify-self: start; }}
.chip.nba {{ background: var(--ink); color: var(--page); }}
.chip.college {{ background: var(--turf); border-color: var(--turf); color: var(--chalk); }}
.chip.both {{ background: var(--raised); }}
.item.group {{ border-style: dashed; }}
.scroll {{ overflow-x: auto; }}
/* Phones: each waiting change is a card. Labels are set here by column position, so a column added,
   removed or reordered in the table means updating them. */
@media screen and (max-width: 760px) {{
  table.m-cards, table.m-cards > tbody {{ display: block; }}
  table.m-cards > thead {{ display: none; }}
  table.m-cards > tbody > tr {{ display: grid; gap: 8px; margin-top: 10px; padding: 12px 14px; background: var(--surface); border: 1px solid var(--rule); border-radius: 10px; }}
  table.m-cards > tbody > tr > td {{ display: block; min-width: 0; max-width: none; width: auto; padding: 0; border: 0; text-align: left; white-space: normal; }}
  table.m-cards > tbody > tr > td::before {{ display: block; font-size: 12px; line-height: 1.3; color: var(--ink-2); }}
  table.m-cards > tbody > tr > td:nth-child(2) {{ font-size: 16px; }}
  table.m-cards > tbody > tr > td:nth-child(3)::before {{ content: "Value now"; }}
  table.m-cards > tbody > tr > td:nth-child(4)::before {{ content: "Why it waits"; }}
  table.m-cards > tbody > tr > td:nth-child(5)::before {{ content: "What decides it"; }}
}}
table {{ border-collapse: collapse; width: 100%; font-size: 14px; }}
th, td {{ padding: 10px 12px 10px 0; text-align: left; vertical-align: top; border-bottom: 1px solid var(--grid); }}
th {{ font-weight: 600; color: var(--ink-2); font-size: 12.5px; border-bottom: 2px solid var(--ink); }}
td.t {{ min-width: 200px; }} td .set {{ min-width: 250px; }} td.w {{ min-width: 230px; color: var(--ink-2); font-size: 13.5px; }}
footer.page {{ font-size: 13px; color: var(--ink-2); display: grid; gap: 6px; }}
/* The sweep, round 2 (Nov 28, 2026): on screen no label or note is under 13px, and on a phone
   buttons and controls are 44px tall. Print is not touched. */
@media screen {{
  .doc, dd.where, code, h4, .prs, .prs a, .area, .chip, footer p {{ font-size: 13px !important; }}
}}
/* The +EDGE look (Nov 30, 2026; mockup approved by Ryan): screen only. Navy cards, league tags,
   each change's setting and rule as two boxes, a timeline of when each went live and a league
   filter (.wl-x, hidden in print). Print is the page as before. */
.wl-x {{ display: none; }}
@media screen {{
  html.edge-look {{ --page: var(--wgb-bg); --surface: var(--wgb-panel); --raised: var(--wgb-raised); --ink: var(--wgb-text); --ink-2: var(--wgb-dim);
    --grid: var(--wgb-border); --rule: var(--wgb-border); --link: var(--wgb-text); }}
  html.edge-look .wl-x {{ display: flex; }}
  html.edge-look section.wl-x {{ display: grid; }}
  html.edge-look h2 {{ font: 800 24px/1.15 var(--sans); }}
  html.edge-look .tiles {{ border: 0; gap: 8px; }}
  html.edge-look .tile, html.edge-look .tile + .tile {{ padding: 12px 16px; border: 1px solid var(--wgb-border); border-radius: 14px; background: var(--wgb-panel); }}
  html.edge-look .tile .value {{ font: 700 36px/1.1 var(--wgb-narrow); }}
  html.edge-look .item {{ border-radius: 16px; padding: 18px; }}
  html.edge-look .item.wl-hide {{ display: none; }}
  html.edge-look .chip {{ border-radius: 999px; padding: 2px 10px; border-width: 1px; font-weight: 700; }}
  html.edge-look .chip.nba {{ background: rgba(143,180,255,.12); color: #8fb4ff; border-color: rgba(143,180,255,.35); }}
  html.edge-look .chip.college {{ background: rgba(242,180,90,.14); color: #f2b45a; border-color: rgba(242,180,90,.35); }}
  html.edge-look .chip.both {{ background: rgba(129,243,147,.14); color: #81f393; border-color: rgba(129,243,147,.35); }}
  html.edge-look .item .area {{ display: inline-flex; align-items: center; justify-self: start; height: 24px; padding: 0 10px; border-radius: 999px; background: var(--wgb-raised); border: 1px solid var(--wgb-border); color: var(--wgb-text); letter-spacing: 0; text-transform: none; }}
  html.edge-look .item header {{ grid-template-columns: auto auto 1fr; }}
  html.edge-look .item h3 {{ font-size: 19px; font-weight: 800; }}
  html.edge-look .cols {{ border-top: 0; padding-top: 0; gap: 10px; }}
  html.edge-look .cols > div {{ background: var(--wgb-bg); border: 1px solid var(--wgb-border); border-radius: 12px; padding: 12px 14px; }}
  html.edge-look .set div {{ background: var(--wgb-raised); border: 1px solid var(--wgb-border); border-radius: 8px; padding: 5px 8px; }}
  html.edge-look .set dd {{ color: var(--wgb-good); }}
  html.edge-look .set dd.where {{ color: var(--wgb-dim); }}
  html.edge-look .item footer {{ border-top-color: var(--wgb-border); }}
  html.edge-look .wl-filter {{ width: max-content; max-width: 100%; overflow-x: auto; border: 1px solid var(--wgb-border); border-radius: 999px; padding: 3px; gap: 2px; background: var(--wgb-bg); }}
  html.edge-look .wl-filter button {{ min-height: 36px; padding: 0 14px; border: 0; border-radius: 999px; background: none; color: var(--wgb-dim); font: 600 14px var(--sans); cursor: pointer; white-space: nowrap; }}
  html.edge-look .wl-filter button small {{ font-size: 13px; color: var(--wgb-dim); }}
  html.edge-look .wl-filter [aria-pressed="true"] {{ background: var(--wgb-raised); color: var(--wgb-text); box-shadow: inset 0 0 0 1px var(--wgb-border); }}
  html.edge-look .wl-when {{ background: var(--wgb-panel); border: 1px solid var(--wgb-border); border-radius: 16px; padding: 18px; gap: 6px; }}
  html.edge-look .wl-when h2 {{ font-size: 20px; }}
  html.edge-look .wl-time {{ position: relative; margin: 0 6px; }}
  html.edge-look .wl-axis {{ position: absolute; left: 0; right: 0; bottom: 36px; height: 2px; background: var(--wgb-border); }}
  html.edge-look .wl-pt {{ position: absolute; width: 14px; height: 14px; margin-left: -7px; border-radius: 50%; border: 2px solid var(--wgb-panel); }}
  html.edge-look .wl-pt.nba, html.edge-look .wl-key i.nba {{ background: #8fb4ff; }}
  html.edge-look .wl-pt.college, html.edge-look .wl-key i.college {{ background: #f2b45a; }}
  html.edge-look .wl-pt.both, html.edge-look .wl-key i.both {{ background: #81f393; }}
  html.edge-look .wl-lab {{ position: absolute; bottom: 8px; transform: translateX(-50%); font-size: 13px; color: var(--wgb-dim); white-space: nowrap; }}
  html.edge-look .wl-gap {{ position: absolute; left: 86%; width: 5%; bottom: 32px; height: 10px; background: var(--wgb-panel); border-left: 2px solid var(--wgb-border); border-right: 2px solid var(--wgb-border); transform: skewX(-20deg); }}
  html.edge-look .wl-endmark {{ position: absolute; right: 0; bottom: 26px; width: 3px; height: 22px; border-radius: 2px; background: var(--wgb-text); }}
  html.edge-look .wl-end {{ position: absolute; right: 0; bottom: 52px; font-size: 13px; color: var(--wgb-dim); text-align: right; }}
  html.edge-look .wl-end b {{ display: block; color: var(--wgb-text); }}
  html.edge-look .wl-key {{ display: flex; flex-wrap: wrap; gap: 6px 16px; font-size: 13px; color: var(--wgb-dim); }}
  html.edge-look .wl-key i {{ display: inline-block; width: 9px; height: 9px; border-radius: 50%; margin-right: 6px; }}
  html.edge-look table.m-cards > tbody > tr {{ border-radius: 14px; }}
}}
@media print {{ html.edge-look {{ background: none; color-scheme: normal; }} html.edge-look body {{ background: var(--page); }} }}
</style>
</head>
<body>
<script src="/site-bar.js" data-shell="2" data-look="edge"></script>
<div class="wrap" role="main">
<header class="top wgb-title">
  <div>
  <div class="wgb-eyebrow">The model</div>
  <h1 class="wgb-h1">What's live: basketball</h1>
  <p class="wgb-lede">Every change to the basketball models that is live on the boards but still provisional: what it does, the setting it runs on today, and the rule that decides whether it stays.</p>
  </div>
</header>
<header class="top-note">
  <p class="note">The settings are read from the code each time this page is built, so they are what the boards are running. The rules were written before each test and are judged in the <strong>{esc(rc['task'])}</strong> run on {day(rc['date'])}. Football's list is on its own page: <a href="/fb-value-board/docs/whats-live/">What's live: football</a>.</p>
</header>
<section aria-label="Summary">
  <div class="tiles">
    <div class="tile"><span class="label">Provisional changes live</span><span class="value">{len(applied)}</span><span class="sub">{by['NBA']} NBA · {by['College']} college</span></div>
    <div class="tile"><span class="label">Changes waiting</span><span class="value">{len(waiting)}</span><span class="sub">switched off; shadow column until the recheck</span></div>
    <div class="tile"><span class="label">Rechecked</span><span class="value">{day(rc['date']).split(',')[0]}</span><span class="sub">{day(rc['date']).split(', ')[1]}, after the NBA regular season</span></div>
  </div>
</section>
{timeline}
<section id="applied">
  <h2>Provisional changes</h2>
  {filters}
  <div class="items">{''.join(cards)}</div>
</section>
<section id="waiting">
  <h2>Waiting (switched off)</h2>
  <p class="note">Changes that are switched off and waiting for a recheck. Most are trade-offs: since Dec 3, 2026 a mixed, flat or under-1-SE result, or a piece split out after the results, is recorded here instead of going live. A change that passed its test can wait here too, by Ryan's choice, when the seasons that passed it are the ones that suggested it. Each row's "Why it waits" says which. The setting stays off; at each board build the shadow log records the board's number with it on. It goes live only if its recheck on games it never saw passes the keep rule.</p>
  {held}
</section>
<script>
  // +EDGE look, screen only: the league filter over the cards.
  (function () {{
    var f = document.querySelector(".wl-filter");
    if (!f) return;
    f.addEventListener("click", function (e) {{
      var b = e.target.closest("button"); if (!b) return;
      f.querySelectorAll("button").forEach(function (x) {{ x.setAttribute("aria-pressed", x === b ? "true" : "false"); }});
      document.querySelectorAll("#applied .item").forEach(function (c) {{ c.classList.toggle("wl-hide", !!b.dataset.f && c.dataset.lg !== b.dataset.f); }});
    }});
  }})();
</script>
<footer class="page">
  <p>Built by <code>scripts/whats_live.py</code> from <code>data/whats_live.json</code>. Tests that were not kept, leads and forward-only records are not here: they are in the README and the test results ({', '.join(esc(r) for r in rc['reads'])}).</p>
  <p>For information only. Nothing on this page is a bet.</p>
</footer>
</div>
</body>
</html>
"""


def check() -> list[str]:
    """The list against the code. tests/test_whats_live.py calls this, and the NBA board build runs
    pytest, so the page is NOT checked here: a stale page must never stop a board from building."""
    return problems(json.loads(LIST.read_text()))


def page_problems(data: dict) -> list[str]:
    if not PAGE.is_file() or PAGE.read_text() != render(data):
        return ["docs/whats-live/index.html is out of date: run python scripts/whats_live.py and commit it"]
    return []


def main(argv: list[str]) -> int:
    data = json.loads(LIST.read_text())
    if "--check" in argv:
        bad = check() + page_problems(data)
        for b in bad:
            print("PROBLEM:", b)
        print(f"What's live: {len(data['applied'])} provisional changes live, {len(data.get('waiting', []))} changes waiting, " + ("every setting found, page up to date." if not bad else f"{len(bad)} problems."))
        return 1 if bad else 0
    if "--list" in argv:
        for e in data["applied"] + data.get("waiting", []):
            state = "live" if e["status"] == "live" else "WAITING, switched off"
            print(f"{e['league']} · {e['area']} · {e['title']} ({state} since {e['since']}; {e['basis']})")
            for st in e["settings"]:
                print(f"    {st['label']} = {value(st)}   [{st['file']}]")
            print(f"    off: {e['off']}\n    judged on: {e['unseen']}\n    rule: {e['rule']}")
        return 0
    bad = problems(data)
    PAGE.parent.mkdir(parents=True, exist_ok=True)
    PAGE.write_text(render(data))
    print(f"Wrote {PAGE.relative_to(ROOT)}: {len(data['applied'])} provisional changes live, {len(data.get('waiting', []))} changes waiting.")
    for b in bad:
        print("PROBLEM:", b)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
