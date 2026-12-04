"""Record and replay the builds' downloads, for scripts/whats_live_reach.py.

The basketball builds read live sources (ESPN scoreboard, lines and injuries, hoopR files) on every
run and have no offline mode. To compare a build with a setting flipped against the same build
without it, both must see the same inputs: the first build records every response under a scratch
folder, and the later builds replay them. The Odds API is never called (no credits): any request to
it raises, as it does when ODDS_API_KEY is unset.

    python -c "import sys; sys.path.insert(0, 'scripts'); import reach_net; reach_net.run('record', DIR, 'nbamodel.pipeline')"
"""
from __future__ import annotations

import hashlib
import io
import runpy
import sys
import urllib.error
import urllib.request
from pathlib import Path

_real = urllib.request.urlopen


def install(mode: str, folder: str | Path) -> None:
    d = Path(folder)
    d.mkdir(parents=True, exist_ok=True)

    def urlopen(req, *a, **k):
        url = req.full_url if hasattr(req, "full_url") else str(req)
        if "the-odds-api.com" in url:
            raise urllib.error.URLError("reach check: no Odds API calls")
        f = d / hashlib.sha1(url.encode()).hexdigest()
        if mode == "replay":
            if not f.exists():
                raise urllib.error.URLError(f"reach check: {url} was not read by the recorded build")
            return io.BytesIO(f.read_bytes())
        with _real(req, *a, **k) as r:
            body = r.read()
        f.write_bytes(body)
        return io.BytesIO(body)

    urllib.request.urlopen = urlopen


def run(mode: str, folder: str, module: str) -> None:
    install(mode, folder)
    sys.argv = [module]
    runpy.run_module(module, run_name="__main__", alter_sys=True)
