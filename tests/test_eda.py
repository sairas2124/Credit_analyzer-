"""Phase 3 tests: EDA read training rows only; feature decisions are internally consistent."""
from __future__ import annotations

import json

import pandas as pd
import pytest

from src.utils import REPORTS, load_config


def _overview() -> dict:
    p = REPORTS / "tables" / "eda_overview.json"
    if not p.exists():
        pytest.skip("EDA not run")
    return json.loads(p.read_text())


def test_eda_row_and_default_counts_equal_train_split() -> None:
    """If any validation/calibration/test row had been read, these counts could not match."""
    ov = _overview()
    s = pd.read_csv(REPORTS / "split_summary.csv")
    tr = s[(s.scheme == "out_of_time") & (s.split == "train")].iloc[0]
    assert ov["rows"] == tr.loans
    assert ov["defaults"] == tr.defaults
    assert ov["last_issue_year"] <= int(load_config()["splits"]["split_dates"]["train"]["last"][:4])


def test_feature_decisions_reference_real_columns() -> None:
    f = load_config()["features"]
    fa = pd.read_csv(REPORTS / "feature_availability.csv").set_index("column")
    named = (sum(f["exclude_era_limited"].values(), []) + f["structural_missing"] + f["drop_redundant"]
             + f["sentinel_zero_to_missing"]["columns"])
    assert set(named) <= set(fa.index), set(named) - set(fa.index)


def test_feature_decision_lists_do_not_conflict() -> None:
    f = load_config()["features"]
    era = set(sum(f["exclude_era_limited"].values(), []))
    assert not era & set(f["structural_missing"])
    assert not era & set(f["drop_redundant"])
    pairs = pd.read_csv(REPORTS / "tables" / "eda_redundant_pairs.csv")
    for a, b in zip(pairs.feature_a, pairs.feature_b):
        assert not ({a, b} <= set(f["drop_redundant"])), f"both {a} and {b} dropped"
