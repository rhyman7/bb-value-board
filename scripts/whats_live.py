"""What's live (basketball): the list of every model change that is live but provisional.

    python scripts/whats_live.py          # print the list with each setting's current value
    python scripts/whats_live.py --check  # exit 1 if the list and the code disagree

data/whats_live.json is the list: each provisional change, where its setting lives and the rule
that decides it (the keep rule in CONVENTIONS.md). --check fails when:
  - a setting in the list can't be found in the code any more (renamed, removed, moved);
  - a line under nbamodel/, cbbmodel/ or oddsapi/ says "provisional" without "[whats_live: <row id>]"
    naming a row of the list (a provisional change applied without adding it here, including a second
    one in a file another row already names; Dec 3, 2026, fix A4), or names a row that isn't there.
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
    out, named = [], set()
    for sec in ("applied", "waiting"):
        for e in data.get(sec, []):
            named.update(e.get("code", []))
            for s in e["settings"]:
                named.add(s["file"])
                if value(s) is None:
                    out.append(f"{e['id']}: setting {s['label']} was not found in {s['file']}")
            for k in ("id", "league", "since", "title", "what", "off", "unseen", "rule"):
                if sec == "applied" and not e.get(k):
                    out.append(f"{e.get('id', '?')}: no {k}")
    ids = {e["id"] for sec in ("applied", "waiting") for e in data.get(sec, [])}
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
        print(f"What's live: {len(data['applied'])} provisional changes, " + ("every setting found." if not bad else f"{len(bad)} problems."))
        return 1 if bad else 0
    for e in data["applied"]:
        print(f"{e['league']} · {e['area']} · {e['title']} (since {e['since']}; {e['basis']})")
        for s in e["settings"]:
            print(f"    {s['label']} = {value(s)}   [{s['file']}]")
        print(f"    off: {e['off']}\n    judged on: {e['unseen']}\n    rule: {e['rule']}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
