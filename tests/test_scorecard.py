"""Scorecard tests on a hand-written synthetic fixture (unit-test input only, never model data)."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from src.scorecard import Scorecard, fit_bins
from src.utils import load_config

CFG = load_config()


@pytest.fixture(scope="module")
def toy() -> tuple[pd.DataFrame, pd.Series]:
    rng = np.random.default_rng(0)
    n = 20000
    x1 = rng.normal(0, 1, n)                       # risk rises with x1
    x2 = rng.normal(0, 1, n)                       # risk falls with x2
    cat = rng.choice(["a", "b", "c"], n)
    logit = -3 + 0.8 * x1 - 0.6 * x2 + np.where(cat == "c", 0.7, 0.0)
    y = pd.Series((rng.random(n) < 1 / (1 + np.exp(-logit))).astype(int))
    X = pd.DataFrame({"x1": x1, "x2": x2, "noise": rng.normal(0, 1, n), "cat": cat})
    X.loc[:200, "x2"] = np.nan
    return X, y


def test_woe_direction_and_missing_bin(toy) -> None:
    X, y = toy
    b = fit_bins(X.x1, y, "x1", "numeric", CFG["baselines"]["scorecard"])
    t = b.table[b.table.bin != "__missing__"].sort_values("bin")
    assert t.woe.iloc[0] > t.woe.iloc[-1]          # high x1 = riskier = lower WoE
    b2 = fit_bins(X.x2, y, "x2", "numeric", CFG["baselines"]["scorecard"])
    assert "__missing__" in set(b2.table.bin)
    assert b2.transform(pd.Series([np.nan]))[0] == pytest.approx(b2.woe["__missing__"])


def test_points_sum_to_score_scale(toy) -> None:
    X, y = toy
    sc = Scorecard(CFG, ["x1", "x2", "noise"], ["cat"]).fit(X, y)
    assert "noise" not in sc.features                 # IV below threshold
    assert (sc.lr.coef_[0] < 0).all()                 # WoE convention: all negative
    pts = sc.points_table()
    s = CFG["score"]
    factor = s["pdo"] / np.log(2)
    offset = s["base_score"] - factor * np.log(s["base_odds"])
    row = X.iloc[[5]]
    total = 0.0
    for f in sc.features:
        lab = sc.bins[f].bin_labels(row[f]).iloc[0]
        total += pts[(pts.feature == f) & (pts.bin == lab)].points.iloc[0]
    p = sc.predict_proba(row)[0]
    assert total == pytest.approx(offset + factor * np.log((1 - p) / p), abs=0.6)  # points rounded to 0.1


def test_unseen_category_is_neutral(toy) -> None:
    X, y = toy
    sc = Scorecard(CFG, ["x1"], ["cat"]).fit(X, y)
    assert sc.bins["cat"].transform(pd.Series(["zzz"]))[0] == 0.0
