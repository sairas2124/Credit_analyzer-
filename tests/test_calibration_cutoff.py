"""Phase 7: calibrator rules, stratum isolation, economics formulas, decisions, and split isolation."""
from __future__ import annotations

import inspect

import joblib
import numpy as np
import pandas as pd
import pytest

from src import calibrate, cutoff
from src.calibrate import StratifiedCalibrator, logistic_fit, sigmoid, slope_citl
from src.cutoff import break_even, decision_stats, policy_decisions, score
from src.utils import REPORTS, ROOT, load_config

CFG = load_config()


def test_logistic_fit_recovers_parameters() -> None:
    rng = np.random.default_rng(0)
    x = rng.normal(-3, 1, 200000)
    y = (rng.random(len(x)) < sigmoid(0.4 + 0.8 * x)).astype(float)
    a, b = logistic_fit(x, y)
    assert a == pytest.approx(0.4, abs=0.08) and b == pytest.approx(0.8, abs=0.03)


def test_perfect_calibration_has_unit_slope_and_zero_citl() -> None:
    rng = np.random.default_rng(1)
    p = rng.beta(1, 25, 300000)
    y = (rng.random(len(p)) < p).astype(float)
    s = slope_citl(y, p)
    assert s["cal_slope"] == pytest.approx(1.0, abs=0.05) and s["cal_intercept_itl"] == pytest.approx(0.0, abs=0.03)


def test_thin_stratum_is_never_filled_by_another_calibrator() -> None:
    rng = np.random.default_rng(2)
    n = 40000
    s = np.where(rng.random(n) < 0.9, "36m", "60m")
    p = rng.beta(1, 25, n)
    y = (rng.random(n) < np.where(s == "60m", 0.5 * p, p)).astype(float)
    cal = StratifiedCalibrator("platt", "term", min_defaults=int(y[s == "60m"].sum()) + 1, clip=[1e-6, 1 - 1e-6])
    cal.fit(p, y, s)
    assert set(cal.models) == {"36m"}                                   # 60m too thin: not fitted
    out, status = cal.predict(np.array([0.05, 0.05, 0.05]), np.array(["36m", "60m", "84m"]))
    assert status.tolist() == ["calibrated", "uncalibrated_stratum", "uncalibrated_stratum"]
    assert np.isfinite(out[0]) and np.isnan(out[1:]).all()              # no pooled or neighbouring fill


@pytest.mark.needs_data
def test_saved_calibrators_were_fitted_on_calibration_rows_only() -> None:
    sp = pd.read_parquet(ROOT / "data" / "processed" / "splits.parquet", columns=["split_oot"])
    n_cal = int((sp.split_oot == "calibration").sum())
    saved = joblib.load(ROOT / "models" / "calibrators_phase7.joblib")
    for model, cal in saved["calibrators"].items():
        assert sum(v["rows"] for v in cal.fit_counts.values()) == n_cal, model


def test_chosen_calibration_slope_in_target_on_validation() -> None:
    m = pd.read_csv(REPORTS / "calibration_metrics.csv")
    lo, hi = CFG["calibration"]["slope_target"]
    assert m.cal_slope.between(lo, hi).all()


def test_break_even_and_score_formulas() -> None:
    assert break_even(0.04, 0.45) == pytest.approx(0.04 / 0.49)
    s = CFG["score"]
    odds = s["base_odds"]
    assert score(np.array([1 / (1 + odds)]), CFG)[0] == pytest.approx(s["base_score"])
    assert score(np.array([1 / (1 + 2 * odds)]), CFG)[0] == pytest.approx(s["base_score"] + s["pdo"])


def test_policy_decisions() -> None:
    be = 0.04
    pd_ = np.array([0.01, 0.039, 0.039, 0.05, 0.01, 0.01, 0.01])
    aff = np.array(["ok", "ok", "ok", "ok", "unaffordable", "stretched", "not_assessable"], dtype=object)
    d0 = policy_decisions(pd_, aff, be, 0.0)
    assert d0.tolist() == ["approve", "approve", "approve", "decline", "decline", "refer", "refer"]
    d = policy_decisions(pd_, aff, be, 0.5)                              # approve line 0.0267
    assert d.tolist() == ["approve", "refer", "refer", "decline", "decline", "refer", "refer"]


def test_decision_stats_confusion_adds_up() -> None:
    y = np.array([1, 0, 1, 0, 0])
    dec = np.array([True, True, False, False, False])
    s = decision_stats(y, dec, np.ones(5), np.full(5, 0.03), 0.04, 0.9)
    assert (s["tp_declined_defaults"], s["fp_declined_goods"], s["fn_approved_defaults"], s["tn_approved_goods"]) == (1, 1, 1, 2)
    assert s["approval_rate"] == pytest.approx(0.6) and s["recall_defaults"] == pytest.approx(0.5)


def test_bands_meet_brief_rules() -> None:
    b = pd.read_csv(REPORTS / "bands.csv")
    assert b[b.band != "High"].share_ok.astype(bool).all()
    assert b[b.band != "Low"].rises_and_separates.astype(bool).all()


def test_phase7_never_reads_test() -> None:
    for mod in (calibrate, cutoff):
        src = inspect.getsource(mod)
        assert "'test'" not in src and '"test"' not in src and "allow_test" not in src
