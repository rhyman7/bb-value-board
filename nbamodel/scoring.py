"""Murphy decomposition of the Brier score (Ryan, Nov 30, 2026: report it in every model test).

    brier = reliability - resolution + uncertainty + within-bin term

- reliability: calibration error, the weighted squared gap between the average forecast and the
  hit rate in each probability bin (lower is better; 0 = perfectly calibrated).
- resolution: how far the bins' hit rates spread from the overall rate, i.e. how well the forecasts
  separate likelier from less likely outcomes (higher is better).
- uncertainty: the overall rate times one minus it; it depends on the outcomes only, so it is the
  same for every forecast scored on the same rows.
- within: what binning leaves over (forecast spread inside each bin), so the four add to the Brier
  score exactly. It shrinks with more bins.

Reported beside Brier in test results to show whether a change helped calibration or separation.
It is descriptive: the keep rule still judges on its pre-set measures with paired standard errors.
The same file is in rhyman7/fb-value-board (nflmodel/scoring.py) and rhyman7/bb-value-board
(nbamodel/scoring.py); keep the two identical.
"""
from __future__ import annotations

import numpy as np

EDGES = np.linspace(0.0, 1.0, 11)          # ten equal-width bins


def murphy(p, y, edges=EDGES) -> dict:
    """p: forecast chances, y: outcomes (1/0; a push or void row should be dropped first).
    Returns n, brier, reliability, resolution, uncertainty, within and the bins
    ([low, high, n, mean forecast, hit rate])."""
    p = np.asarray(p, float)
    y = np.asarray(y, float)
    ok = ~(np.isnan(p) | np.isnan(y))
    p, y = np.clip(p[ok], 0.0, 1.0), y[ok]
    n = len(p)
    if n == 0:
        return {"n": 0, "brier": None, "reliability": None, "resolution": None, "uncertainty": None, "within": None, "bins": []}
    k = np.clip(np.digitize(p, edges[1:-1], right=False), 0, len(edges) - 2)
    base = y.mean()
    rel = res = 0.0
    bins = []
    for i in range(len(edges) - 1):
        m = k == i
        nk = int(m.sum())
        if not nk:
            continue
        pk, ok_ = p[m].mean(), y[m].mean()
        rel += nk * (pk - ok_) ** 2
        res += nk * (ok_ - base) ** 2
        bins.append([round(float(edges[i]), 2), round(float(edges[i + 1]), 2), nk, round(float(pk), 4), round(float(ok_), 4)])
    brier = float(np.mean((p - y) ** 2))
    rel, res, unc = float(rel / n), float(res / n), float(base * (1 - base))
    return {"n": n, "brier": round(brier, 5), "reliability": round(rel, 5), "resolution": round(res, 5),
            "uncertainty": round(unc, 5), "within": round(brier - (rel - res + unc), 5), "bins": bins}


def murphy_pair(p_cur, p_new, y, edges=EDGES) -> dict:
    """Both forecasts on the same rows, and the change in each part (new minus current).
    Lower reliability and higher resolution are better."""
    a, b = murphy(p_cur, y, edges), murphy(p_new, y, edges)
    diff = {k: (round(b[k] - a[k], 5) if a[k] is not None and b[k] is not None else None)
            for k in ("brier", "reliability", "resolution", "within")}
    return {"current": a, "candidate": b, "change": diff}
