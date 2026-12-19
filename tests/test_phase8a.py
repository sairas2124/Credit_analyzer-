"""Phase 8A: survival arithmetic, OOD rules, loss targets, and test-set isolation."""
from __future__ import annotations

import inspect

import numpy as np
import pandas as pd
import pytest

from src import loss, reliability, survival
from src.reliability import rule_flags, threshold_for_rate
from src.survival import breslow, cif_default
from src.utils import REPORTS, ROOT


def test_constant_hazard_recovered_by_breslow_and_cif() -> None:
    rng = np.random.default_rng(0)
    n, lam = 200000, 0.01                            # monthly default hazard, no prepayment, no censoring before 60
    t = np.minimum(rng.geometric(lam, n), 60)
    status = (t < 60).astype(int)
    dh = breslow(t, status, np.zeros(n), 60)
    assert dh[:24].mean() == pytest.approx(lam, rel=0.05)
    cif = cif_default(np.zeros(1), np.full(1, -50.0), dh, np.zeros(60), [12, 24])
    assert cif[12][0] == pytest.approx(1 - (1 - lam) ** 12, rel=0.05)
    assert cif[24][0] == pytest.approx(1 - (1 - lam) ** 24, rel=0.05)


def test_competing_prepayment_lowers_default_incidence() -> None:
    dh = np.full(24, 0.01)
    no_pp = cif_default(np.zeros(1), np.zeros(1), dh, np.zeros(24), [24])[24][0]
    with_pp = cif_default(np.zeros(1), np.zeros(1), dh, np.full(24, 0.05), [24])[24][0]
    assert with_pp < no_pp


def test_threshold_hits_target_rate() -> None:
    rng = np.random.default_rng(1)
    score = rng.normal(size=100000)
    rule = rng.random(100000) < 0.005
    thr = threshold_for_rate(rule, score, 0.02)
    assert (rule | (score < thr)).mean() == pytest.approx(0.02, abs=0.0002)
    assert threshold_for_rate(np.ones(10, bool), np.zeros(10), 0.02) == -np.inf


def test_rule_flags_unseen_category_and_counts() -> None:
    df = pd.DataFrame({"a": [1.0, 100.0, np.nan], "c": ["x", "z", None]})
    st = {"numeric": ["a"], "lo": pd.Series({"a": 0.0}), "hi": pd.Series({"a": 10.0}), "levels": {"c": {"x", "y"}},
          "inputs": ["a", "c"], "oor_max": 0.0, "miss_max": 1.0}
    f = rule_flags(df, st)
    assert f.flag_out_of_range.tolist() == [False, True, False]
    assert f.flag_unseen_category.tolist() == [False, True, False]
    assert f.flag_missing.tolist() == [False, False, True]


@pytest.mark.needs_data
def test_phase8a_outputs_and_no_test_rows() -> None:
    sp = pd.read_parquet(ROOT / "data" / "processed" / "splits.parquet", columns=["id", "split_oot"])
    test_ids = set(sp[sp.split_oot == "test"].id)
    for f in ("loss_predictions.parquet", "ood_flags_rows.parquet"):
        ids = set(pd.read_parquet(ROOT / "data" / "processed" / f, columns=["id"]).id)
        assert not ids & test_ids, f
    lgd = pd.read_csv(REPORTS / "lgd_metrics.csv").set_index("split")
    assert lgd.loc["train", "n"] > 30000
    td = pd.read_csv(REPORTS / "time_dependent_metrics.csv")
    assert set(td.horizon_months) == {12, 24}
    for mod in (loss, reliability, survival):
        src = inspect.getsource(mod)
        assert "allow_test" not in src and "'test'" not in src and '"test"' not in src
