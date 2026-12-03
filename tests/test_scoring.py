import numpy as np

from nbamodel.scoring import murphy, murphy_pair


def test_murphy_parts_add_up_and_read_right():
    rng = np.random.default_rng(1)
    p = rng.uniform(0, 1, 4000)
    y = (rng.uniform(0, 1, 4000) < p).astype(float)
    m = murphy(p, y)
    assert m["n"] == 4000
    assert abs(m["reliability"] - m["resolution"] + m["uncertainty"] + m["within"] - m["brier"]) < 1e-4
    assert m["reliability"] < 0.005 and m["resolution"] > 0.05          # calibrated forecasts that separate
    flat = murphy(np.full(4000, y.mean()), y)
    assert flat["resolution"] < 1e-9 and abs(flat["brier"] - flat["uncertainty"]) < 1e-4
    ch = murphy_pair(np.clip(p * 1.6 - 0.3, 0, 1), p, y)["change"]       # an over-confident forecast vs the true one
    assert ch["reliability"] < 0 and ch["brier"] < 0
    assert murphy([np.nan], [1])["n"] == 0
