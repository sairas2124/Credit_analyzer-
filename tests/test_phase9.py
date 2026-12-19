"""Phase 9: single test opening, label isolation, reason-code wording, counterfactual rules."""
from __future__ import annotations

import inspect
import json

import numpy as np
import pandas as pd
import pytest
import yaml

from src import audit, explain, final_test
from src.explain import fmt, grouped, sentence
from src.feature_engineering import feature_lists
from src.utils import REPORTS, ROOT, load_config


def test_second_opening_refused() -> None:
    assert (REPORTS / "test_open_log.json").exists()
    with pytest.raises(PermissionError):
        final_test.run("open", None)


@pytest.mark.needs_data
def test_open_log_and_predictions_file() -> None:
    log = json.loads((REPORTS / "test_open_log.json").read_text())
    assert log["split"] == "test" and max(log["frozen_check_max_abs_diff"].values()) < 1e-6
    p = pd.read_parquet(ROOT / "data" / "processed" / "test_predictions.parquet", columns=["id", "model", "pd_cal", "default_12m"])
    assert p.model.nunique() == 8 and p.pd_cal.notna().all()
    assert len(p) == 8 * log["loans"] and int(p[p.model == "xgb_monotone"].default_12m.sum()) == log["defaults"]


def test_raw_test_labels_never_used_after_opening() -> None:
    src_a, src_e = inspect.getsource(audit), inspect.getsource(explain)
    assert 'r["default_12m"] = -1' in src_a
    assert 'drop(columns=["default_12m"])' in src_e
    for s in (src_a, src_e):
        assert s.count("allow_test=True") == 1


def test_reason_wording_covers_every_input_and_unknown_fails() -> None:
    cfg = load_config()
    fl = feature_lists(cfg, "core")
    codes = yaml.safe_load((ROOT / "configs" / "reason_codes.yaml").read_text())
    assert set(fl["numeric"] + fl["categorical"]) <= set(codes)
    assert sentence("dti", 38.0, True, codes) == "Debt-to-income ratio of 38% raised the estimated risk."
    assert "not reported" in sentence("annual_inc", np.nan, False, codes)
    assert fmt(0.25, "ratio") == "25%" and fmt(1234.4, "usd") == "$1,234"
    with pytest.raises(KeyError):
        sentence("not_a_feature", 1, True, codes)


def test_grouping_sums_columns() -> None:
    c = np.array([[1.0, 2.0, 3.0]])
    g = grouped(c, ["a", "b", "a"], ["a", "b"])
    assert g.loc[0, "a"] == 4.0 and g.loc[0, "b"] == 2.0


@pytest.mark.needs_data      # reports/counterfactuals.csv is row-level and git-ignored
def test_counterfactual_rules_and_wording() -> None:
    cf = pd.read_csv(REPORTS / "counterfactuals.csv")
    ok = cf[cf.feasible]
    assert (ok.n_changed <= 3).all() and (ok.pd_after <= ok.target_pd + 1e-12).all()
    assert ok.text.str.startswith("A change like this would lower the model's estimate").all()
    assert ok.text.str.contains("not a promise of approval").all()


def test_stress_directions_sensible() -> None:
    s = pd.read_csv(REPORTS / "stress_tests.csv")
    assert s[s.expected_direction == "+"].direction_sensible.all()
