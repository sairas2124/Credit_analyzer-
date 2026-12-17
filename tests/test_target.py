"""Phase 1 tests: 12-month default labelling and availability decisions.

The frame below is a hand-written unit-test fixture, one row per rule. It is never used
as data for modelling or reporting.
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd
import pytest

from src.target import label_frame
from src.utils import REPORTS, load_config

TCFG = load_config()["target"]


def _case(issue: str, last: str | None, status: str) -> dict:
    return {"issue_d": issue, "last_pymnt_d": last, "loan_status": status}


CASES = [  # (row, expected population_status, expected default_12m)
    (_case("Jan-2015", "Mar-2015", "Charged Off"), "in_population", 1.0),        # 90 DPD ~ Jul-2015
    (_case("Jan-2015", "Oct-2015", "Charged Off"), "in_population", 0.0),        # 90 DPD ~ Feb-2016, past horizon
    (_case("Jan-2015", "Aug-2015", "Charged Off"), "in_population", 1.0),        # Dec-2015 = issue + 11
    (_case("Jan-2015", "Sep-2015", "Charged Off"), "in_population", 1.0),        # Jan-2016 = issue + 12 (inclusive)
    (_case("Jan-2015", None, "Charged Off"), "in_population", 1.0),              # never paid: issue + 4
    (_case("Jan-2015", "Dec-2017", "Fully Paid"), "in_population", 0.0),
    (_case("Jan-2015", "Mar-2019", "Current"), "in_population", 0.0),
    (_case("Mar-2018", "Jan-2019", "Charged Off"), "in_population", 1.0),        # capped at snapshot = issue + 12
    (_case("Jan-2017", "Aug-2017", "Late (31-120 days)"), "in_population", 1.0),
    (_case("Jan-2017", "Oct-2017", "Late (31-120 days)"), "in_population", 0.0),
    (_case("Jan-2017", "Feb-2017", "In Grace Period"), "in_population", 0.0),    # not a default status
    (_case("Apr-2018", "May-2018", "Charged Off"), "excluded_immature", np.nan),
    (_case("Jun-2009", "Jul-2009", "Does not meet the credit policy. Status:Charged Off"),
     "excluded_credit_policy", np.nan),
]


@pytest.fixture(scope="module")
def labelled() -> pd.DataFrame:
    return label_frame(pd.DataFrame([c[0] for c in CASES]), TCFG)


@pytest.mark.parametrize("i", range(len(CASES)))
def test_label_rules(labelled: pd.DataFrame, i: int) -> None:
    _, pop, y = CASES[i]
    assert labelled.population_status.iloc[i] == pop
    got = labelled.default_12m.iloc[i]
    assert (np.isnan(got) and np.isnan(y)) or got == y


def test_label_ignores_rows_after_it() -> None:
    """A row's label depends only on that row, not on later loans in the frame."""
    df = pd.DataFrame([c[0] for c in CASES])
    a = label_frame(df.iloc[:5], TCFG).default_12m.values
    b = label_frame(df, TCFG).default_12m.values[:5]
    np.testing.assert_array_equal(a, b)


def test_lag_changes_label_only_through_config() -> None:
    row = pd.DataFrame([_case("Jan-2015", "Sep-2015", "Charged Off")])
    assert label_frame(row, TCFG, lag=4).default_12m.iloc[0] == 1.0
    assert label_frame(row, TCFG, lag=5).default_12m.iloc[0] == 0.0


# ---- checks on saved Phase 1 reports ----------------------------------------------------
def _fa() -> pd.DataFrame:
    p = REPORTS / "feature_availability.csv"
    if not p.exists():
        pytest.skip("feature_availability.csv not built")
    return pd.read_csv(p)


def test_every_raw_column_has_a_decision() -> None:
    fa = _fa()
    schema = pd.read_csv(REPORTS / "schema_table.csv")
    raw_cols = set(schema[schema.source_key == "hf_lc_accepted"].column_name)
    assert set(fa.column) == raw_cols
    assert fa.use.notna().all() and fa.availability.notna().all()


def test_model_inputs_known_at_application_and_not_protected() -> None:
    fa = _fa()
    inputs = fa[fa.use == "candidate_model_input"]
    assert (inputs.availability == "at_application").all()
    assert inputs.protected_name_match.isna().all()
    assert not set(inputs.group) & {"geographic_proxy", "free_text", "post_origination", "identifier"}


def test_no_model_input_above_leakage_alarm() -> None:
    ls = pd.read_csv(REPORTS / "leakage_scan.csv")
    assert not ls.model_input_with_alarm.any()


def test_term_multiplier_matches_evidence() -> None:
    p = REPORTS / "tables" / "term_assumption_multiplier.json"
    if not p.exists():
        pytest.skip("term assumption check not built")
    cfg = load_config()["regulatory_mode"]["modes"]["nepal_nfrs9"]["term_assumption"]
    assert cfg["multiplier"] == json.loads(p.read_text())["multiplier"]
