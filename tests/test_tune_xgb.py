"""Phase 6 rules: time folds, constraint mapping, best-trial rule, and split isolation."""
from __future__ import annotations

import inspect

import numpy as np
import pandas as pd
import pytest

from src import tune_xgb
from src.tune_xgb import dmatrix, monotone_map, pick_best, time_folds, xgb_params
from src.utils import ROOT, load_config

CFG = load_config()


@pytest.fixture(scope="module")
def train_months() -> np.ndarray:
    s = pd.read_parquet(ROOT / "data" / "processed" / "splits.parquet", columns=["split_oot", "issue_month_idx"])
    return s[s.split_oot == "train"].issue_month_idx.values


@pytest.mark.needs_data
def test_folds_expand_forward_with_gap(train_months) -> None:
    folds = time_folds(train_months, CFG)
    assert len(folds) == CFG["tuning"]["cv_folds"] >= 3
    gap = CFG["tuning"]["cv_gap_months"]
    for i, f in enumerate(folds):
        assert f["train_month_max"] == f["val_month_min"] - 1 - gap      # training ends before validation
        assert f["val_month_min"] <= f["val_month_max"]
        if i:
            prev = folds[i - 1]
            assert f["val_month_min"] == prev["val_month_max"] + 1         # blocks tile, no overlap
            assert f["train_month_max"] > prev["train_month_max"]          # expanding window
    assert folds[-1]["val_month_max"] == train_months.max()               # never past the train split
    held = (train_months >= folds[0]["val_month_min"]).mean()
    assert abs(held - CFG["tuning"]["cv_holdout_share"]) < 0.05


def test_monotone_vector_follows_phase4() -> None:
    sc = pd.read_csv(ROOT / "reports" / "tables" / "feature_sign_check_core.csv")
    mono = monotone_map(CFG)
    assert len(mono) == int((sc.monotone_constraint != 0).sum())
    cols = ["fico_range_low", "dti", "purpose_car", "missingindicator_mths_since_last_delinq"]
    p = xgb_params({"max_depth": 3}, np.array([0, 1]), cols, "monotone", CFG, 0)
    vec = [int(v) for v in p["monotone_constraints"].strip("()").split(",")]
    assert vec == [mono.get(c, 0) for c in cols]
    assert vec[0] == -1 and vec[1] == 1 and vec[2] == 0 and vec[3] == 0
    assert "monotone_constraints" not in xgb_params({}, np.array([0, 1]), cols, "unconstrained", CFG, 0)


def test_scale_pos_weight_choices() -> None:
    y = np.array([0] * 96 + [1] * 4)
    assert xgb_params({"scale_pos_weight": "one"}, y, [], "unconstrained", CFG, 0)["scale_pos_weight"] == 1.0
    assert xgb_params({"scale_pos_weight": "sqrt_neg_pos"}, y, [], "unconstrained", CFG, 0)["scale_pos_weight"] == pytest.approx(np.sqrt(24))


def test_best_trial_tie_broken_by_log_loss() -> None:
    tol = CFG["tuning"]["tie_auc_tolerance"]
    tf = pd.DataFrame({"trial": [0, 1, 2, 3], "state": ["COMPLETE", "COMPLETE", "COMPLETE", "PRUNED"],
                       "mean_auc": [0.7100, 0.7100 - tol / 2, 0.7000, 0.9],
                       "mean_log_loss": [0.150, 0.140, 0.100, 0.01]})
    assert pick_best(tf, CFG).trial == 1       # tied on AUC, lower log loss; pruned and worse trials ignored


def test_feature_names_sanitised_and_unique() -> None:
    X = pd.DataFrame(np.zeros((2, 3), dtype=np.float32), columns=["emp_length_< 1 year", "a[1]", "b"])
    d = dmatrix(X, np.array([0, 1]))
    assert len(set(d.feature_names)) == 3 and not any(ch in n for n in d.feature_names for ch in "[]<")


def test_phase6_never_reads_calibration_or_test() -> None:
    assert set(tune_xgb.LOADED_SPLITS) == {"train", "validation"}
    src = inspect.getsource(tune_xgb)
    assert '"calibration"' not in src and '"test"' not in src and "allow_test" not in src
