import numpy as np, pandas as pd, json
from nbamodel import players as P, matchup as M
from experiments import matchup_grade_test as G, shot_zone_fit_test as T
x = P.project(P.walk(list(range(2020, 2027))), P.load_params()); x = x[x.season >= 2021]
g = G.grades(x); g = g[g.a_points.notna()].copy()
g["b_points"] = g.p_points * g.g_points ** M.APPLY["points"]; g["b_threes"] = g.p_threes
g = T.fits(g)
out = {}
for s in ("points", "threes"):
    for name, ss in (("tuning", G.TUNE), ("holdout", G.HOLD)):
        h = g[g.season.isin(ss) & (g[f"b_{s}"] > 0.5)]
        y = h[f"a_{s}"] - h[f"b_{s}"]            # miss in counts
        X = h[f"b_{s}"] * h[f"fit_{s}"]          # expected change if fit were fully real
        b = float((X * y).sum() / (X * X).sum())
        r = y - b * X
        # clustered SE by game
        gg = pd.DataFrame({"xr": X * r, "g": h.game_id}).groupby("g").xr.sum()
        se = float(np.sqrt((gg ** 2).sum()) / (X * X).sum())
        out[f"{s}_{name}"] = {"slope": round(b, 3), "se": round(se, 3), "n": int(len(h))}
print(json.dumps(out, indent=1))
