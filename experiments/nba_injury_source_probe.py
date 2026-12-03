"""Probe (Ryan, Dec 2, 2026): can the NBA's official injury report stand in when ESPN's list can't be reached?

The NBA build keys players listed Out or Doubtful by ESPN athlete id (nbamodel/pipeline.injuries). If ESPN's
endpoint fails, the build treats it as nobody out. The official report is the source ESPN's list reflects, but
it names players ("Last, First") and has no ESPN ids. This probe, run by hand on a GitHub runner (the cloud
workspace can't reach NBA.com), answers:
  1. Does ESPN's injuries endpoint answer, and how many players does it list by status?
  2. Can the official report be fetched: through the `nbainjuries` package (MIT; parses the NBA's PDF with
     tabula, needs Java), and directly from the NBA's static server (URL patterns below are GUESSES to test)?
  3. If both answer: what share of the official report's Out/Doubtful names match an ESPN name, and do the
     two lists agree on who is out?
Nothing here feeds the board. No Odds API credits. Writes experiments/out/nba_injury_source_probe/.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import traceback
import unicodedata
import urllib.error
import urllib.request
from pathlib import Path
from zoneinfo import ZoneInfo

OUT = Path(__file__).resolve().parent / "out" / "nba_injury_source_probe"
ET = ZoneInfo("America/New_York")
ESPN = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/injuries"
STATIC = "https://ak-static.cms.nba.com/referee/injury/Injury-Report_{d}_{t}.pdf"
SUFFIX = {"jr", "sr", "ii", "iii", "iv", "v"}


def get(url: str, timeout: int = 25):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (bb-value-board probe)", "Accept": "*/*"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.headers.get("Content-Type", ""), r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers.get("Content-Type", "") if e.headers else "", b""
    except Exception as e:  # noqa: BLE001
        return -1, repr(e)[:160], b""


def norm(name: str) -> str:
    """'Last, First' or 'First Last' -> 'first last', accents, dots and suffixes dropped."""
    s = unicodedata.normalize("NFKD", str(name)).encode("ascii", "ignore").decode()
    if "," in s:
        last, first = s.split(",", 1)
        s = f"{first} {last}"
    toks = [t for t in re.sub(r"[^a-z ]", "", s.lower().replace("-", " ")).split() if t not in SUFFIX]
    return " ".join(toks)


def espn() -> dict:
    st, ct, body = get(ESPN)
    out = {"status": st, "content_type": ct, "bytes": len(body)}
    players = []
    try:
        js = json.loads(body)
        for team in js.get("injuries", []):
            for it in team.get("injuries", []):
                a = it.get("athlete") or {}
                players.append({"id": str(a.get("id")), "name": a.get("displayName"), "team": team.get("displayName"), "status": it.get("status")})
    except Exception as e:  # noqa: BLE001
        out["error"] = repr(e)[:200]
    out["players"] = len(players)
    out["by_status"] = {s: sum(1 for p in players if p["status"] == s) for s in sorted({str(p["status"]) for p in players})}
    return out, players


def times(now: dt.datetime) -> list[dt.datetime]:
    """Recent report times to try, newest first: every 15 minutes back 3 hours, then hourly back 30 hours."""
    base = now.replace(second=0, microsecond=0, minute=(now.minute // 15) * 15)
    ts = [base - dt.timedelta(minutes=15 * i) for i in range(0, 12)]
    hour = base.replace(minute=30) if base.minute >= 30 else (base - dt.timedelta(hours=1)).replace(minute=30)
    ts += [hour - dt.timedelta(hours=i) for i in range(0, 30)]
    seen, out = set(), []
    for t in ts:
        if t not in seen:
            seen.add(t); out.append(t)
    return out


def static_urls(now: dt.datetime) -> list:
    """Direct fetches from the NBA's static server. Two guessed file-name patterns per time."""
    res, tried = [], set()
    for t in times(now)[:16]:
        d = t.strftime("%Y-%m-%d")
        for pat in (t.strftime("%I%p"), t.strftime("%I_%M%p")):      # 05PM, 05_30PM
            url = STATIC.format(d=d, t=pat)
            if url in tried:
                continue
            tried.add(url)
            st, ct, body = get(url)
            res.append({"url": url, "status": st, "content_type": ct, "bytes": len(body), "pdf": body[:4] == b"%PDF"})
            if st == 200 and body[:4] == b"%PDF":
                (OUT / "sample_report.pdf").write_bytes(body)
                return res
    return res


def package(now: dt.datetime) -> tuple[dict, list]:
    out = {"import": None, "tries": []}
    try:
        from nbainjuries import injury
        import nbainjuries
        out["import"] = "ok"
        out["version"] = getattr(nbainjuries, "__version__", None)
        out["functions"] = [n for n in dir(injury) if not n.startswith("_")][:40]
    except Exception as e:  # noqa: BLE001
        out["import"] = repr(e)[:300]
        return out, []
    for t in times(now)[:24]:
        naive = t.replace(tzinfo=None)                 # the package takes Eastern clock time
        try:
            df = injury.get_reportdata(naive, return_df=True)
            rows = df.to_dict("records")
            out["tries"].append({"time_et": naive.isoformat(), "ok": True, "rows": len(rows), "columns": list(df.columns)})
            out["used_time_et"] = naive.isoformat()
            df.to_csv(OUT / "official_report.csv", index=False)
            return out, rows
        except Exception as e:  # noqa: BLE001
            out["tries"].append({"time_et": naive.isoformat(), "ok": False, "error": repr(e)[:200]})
    out["last_traceback"] = traceback.format_exc()[-800:]
    return out, []


def compare(official: list, espn_players: list) -> dict:
    def col(r, *names):
        for k, v in r.items():
            if str(k).strip().lower() in names:
                return v
        return None
    off = [{"name": col(r, "player name", "player"), "status": col(r, "current status", "status"), "team": col(r, "team")} for r in official]
    off = [o for o in off if o["name"] and str(o["name"]).strip().lower() not in ("nan", "none", "")]
    by_name = {}
    for p in espn_players:
        by_name.setdefault(norm(p["name"]), []).append(p)
    res = {"official_rows_with_a_player": len(off), "official_by_status": {}, "matched_by_status": {}}
    out_like = {"out", "doubtful"}
    agree = {"official_out_espn_out": 0, "official_out_espn_other_status": 0, "official_out_not_on_espn": 0}
    unmatched = []
    for o in off:
        s = str(o["status"]).strip()
        res["official_by_status"][s] = res["official_by_status"].get(s, 0) + 1
        m = by_name.get(norm(o["name"]))
        if m and len(m) == 1:
            res["matched_by_status"][s] = res["matched_by_status"].get(s, 0) + 1
        if s.lower() in out_like:
            if m and len(m) == 1:
                agree["official_out_espn_out" if str(m[0]["status"]).lower() in out_like else "official_out_espn_other_status"] += 1
            else:
                agree["official_out_not_on_espn"] += 1
                unmatched.append(f"{o['name']} ({o['team']}, {s})")
    off_names = {norm(o["name"]) for o in off if str(o["status"]).strip().lower() in out_like}
    espn_out = [p for p in espn_players if str(p["status"]).lower() in out_like]
    res["out_or_doubtful"] = agree
    res["espn_out_or_doubtful"] = len(espn_out)
    res["espn_out_not_on_official_report"] = sum(1 for p in espn_out if norm(p["name"]) not in off_names)
    res["espn_out_not_on_official_sample"] = [f"{p['name']} ({p['team']}, {p['status']})" for p in espn_out if norm(p["name"]) not in off_names][:25]
    res["official_out_unmatched_sample"] = unmatched[:25]
    res["note"] = ("ESPN lists long-term absences that the official report only carries for teams playing in the next day or two, "
                   "so 'ESPN out, not on the official report' is expected to be large; the reverse number is the one that matters.")
    return res


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    now = dt.datetime.now(ET)
    summ = {"run_et": now.isoformat(timespec="seconds")}
    summ["espn"], espn_players = espn()
    summ["official_static"] = static_urls(now)
    summ["official_package"], official = package(now)
    summ["compare"] = compare(official, espn_players) if official and espn_players else "not run: one of the two sources gave nothing"
    (OUT / "espn_players.json").write_text(json.dumps(espn_players, indent=0))
    (OUT / "summary.json").write_text(json.dumps(summ, indent=1, default=str))
    print(json.dumps(summ, indent=1, default=str)[:6000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
