"""What's live (basketball): the list of every model change that is live but provisional.

    python scripts/whats_live.py          # print the list with each setting's current value
    python scripts/whats_live.py --check  # exit 1 if the list and the code disagree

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

Standard library only: settings are read as text, nothing is imported. There is no page yet; the
football repo's script writes one (docs/whats-live/), and a basketball page waits for a mockup.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIST = ROOT / "data" / "whats_live.json"
SECTIONS = ("applied", "waiting", "fitted")     # live changes, trade-offs waiting (switched off), fitted values due a check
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


def check() -> list[str]:
    return problems(json.loads(LIST.read_text()))


def main(argv: list[str]) -> int:
    data = json.loads(LIST.read_text())
    bad = problems(data)
    if "--check" in argv:
        for b in bad:
            print("PROBLEM:", b)
        print(f"What's live: {len(data['applied'])} provisional changes live, {len(data.get('waiting', []))} trade-offs waiting, " + ("every setting found." if not bad else f"{len(bad)} problems."))
        return 1 if bad else 0
    for e in data["applied"] + data.get("waiting", []):
        state = "live" if e["status"] == "live" else "WAITING, switched off"
        print(f"{e['league']} · {e['area']} · {e['title']} ({state} since {e['since']}; {e['basis']})")
        for s in e["settings"]:
            print(f"    {s['label']} = {value(s)}   [{s['file']}]")
        print(f"    off: {e['off']}\n    judged on: {e['unseen']}\n    rule: {e['rule']}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
