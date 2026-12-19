"""Phase 4 leakage tests: the pipeline learns from train only, and transforms row by row.

Toy frames here are hand-written unit-test fixtures, never modelling data.
"""
from __future__ import annotations

import json

import joblib
import numpy as np
import pandas as pd
import pytest

from src.affordability import affordability
from src.feature_engineering import add_domain_features, clean, feature_lists, load_raw, make_features
from src.preprocessing import MODELS, _as_object_cats, build_pipeline, transform
from src.utils import REPORTS, load_config

CFG = load_config()


# ---- access guards ----------------------------------------------------------------------
def test_loader_refuses_test_split() -> None:
    with pytest.raises(PermissionError):
        load_raw(["train", "test"], CFG)


def test_inputs_exclude_protected_proxy_postorigination_and_era() -> None:
    fa = pd.read_csv(REPORTS / "feature_availability.csv").set_index("column")
    era = set(sum(CFG["features"]["exclude_era_limited"].values(), []))
    for fs, allowed in [("core", {"candidate_model_input"}),
                        ("core_plus_lender", {"candidate_model_input", "lender_pricing_set"})]:
        raw = feature_lists(CFG, fs)["raw"]
        assert set(fa.loc[raw, "use"]) <= allowed
        assert not set(raw) & {"addr_state", "zip_code", "emp_title", "title", "desc", "url", "id"}
        assert not set(raw) & era
    assert not set(feature_lists(CFG, "core")["raw"]) & {"int_rate", "grade", "sub_grade", "installment",
                                                         "verification_status", "initial_list_status"}


def test_every_numeric_feature_has_a_sign_and_definition() -> None:
    cat = (REPORTS / "feature_catalog.md").read_text() if (REPORTS / "feature_catalog.md").exists() else ""
    for fs in ["core", "core_plus_lender"]:
        for c in feature_lists(CFG, fs)["numeric"]:
            assert CFG["features"]["expected_sign"][c] in {"+", "-", "0"}
            if cat:
                assert f"`{c}`" in cat, f"{c} missing from feature_catalog.md"


# ---- row-wise transforms (toy fixture) --------------------------------------------------
def _toy() -> pd.DataFrame:
    return pd.DataFrame({
        "issue_d": ["Jan-2010", "Jan-2008", "Jun-2015"],
        "earliest_cr_line": ["Jan-2000", "Mar-2005", "Jun-2015"],
        "mths_since_last_record": [0.0, 0.0, 0.0], "mths_since_last_delinq": [5.0, 0.0, np.nan],
        "annual_inc": [60000.0, 0.0, 120000.0], "dti": [20.0, 999.0, -1.0],
        "term": [" 36 months", " 60 months", " 36 months"], "home_ownership": ["NONE", "RENT", "ANY"],
        "loan_amnt": [12000.0, 5000.0, 0.0], "revol_bal": [3000.0, 100.0, 0.0],
        "total_bal_ex_mort": [10000.0, 0.0, 0.0], "open_acc": [5.0, 2.0, 0.0], "total_acc": [10.0, 0.0, 4.0],
    })


def test_clean_is_rowwise_and_uses_issue_date() -> None:
    c = clean(_toy(), CFG)
    assert list(c.credit_history_months) == [120.0, 34.0, 0.0]      # issue month minus earliest line
    assert np.isnan(c.mths_since_last_record[1])                      # 2008 zero sentinel -> missing
    assert c.mths_since_last_record[0] == 0.0 and c.mths_since_last_record[2] == 0.0  # 2010+ untouched
    assert np.isnan(c.annual_inc[1]) and np.isnan(c.dti[1]) and np.isnan(c.dti[2])
    assert list(c.term) == [36, 60, 36]
    assert list(c.home_ownership) == ["OTHER", "RENT", "OTHER"]
    one = clean(_toy().iloc[[2]], CFG)
    assert one.credit_history_months.iloc[0] == c.credit_history_months.iloc[2]


def test_ratios_never_divide_by_zero() -> None:
    d = add_domain_features(clean(_toy(), CFG))
    assert d.loan_to_income[0] == pytest.approx(0.2)
    assert d.principal_per_month_to_income[0] == pytest.approx((12000 / 36) / 5000)
    assert np.isnan(d.loan_to_income[1])           # income 0 -> missing
    assert np.isnan(d.open_to_total_acc[1])        # total_acc 0 -> missing


def test_pipeline_learns_only_from_fit_rows_and_handles_unseen() -> None:
    """Fit on a toy 'train'; later rows with extreme values and an unseen level use train stats."""
    cfg = CFG
    fl = feature_lists(cfg, "core")
    rng = np.random.default_rng(0)
    n = 3000
    tr = pd.DataFrame({c: rng.normal(10, 2, n) for c in fl["numeric"]})
    for c in fl["categorical"]:
        tr[c] = rng.choice(["a", "b"], n)
    later = tr.iloc[:2].copy()
    later[fl["numeric"][0]] = [1e9, -1e9]
    later["purpose"] = ["never_seen", "a"]
    pipe = build_pipeline(cfg, "core").fit(_as_object_cats(tr, fl["categorical"]))
    cap = pipe.named_transformers_["num"].named_steps["cap"]
    out = pd.DataFrame(pipe.transform(_as_object_cats(later, fl["categorical"])), columns=pipe.get_feature_names_out())
    sc = pipe.named_transformers_["num"].named_steps["scale"]
    col0 = fl["numeric"][0]
    hi_scaled = (cap.hi_[0] - sc.mean_[0]) / sc.scale_[0]
    lo_scaled = (cap.lo_[0] - sc.mean_[0]) / sc.scale_[0]
    assert out[col0].tolist() == pytest.approx([hi_scaled, lo_scaled])  # clipped to TRAIN quantiles
    assert np.isfinite(out.values).all()
    assert out.filter(like="purpose").iloc[0].sum() == 0 or "purpose_infrequent_sklearn" in out


# ---- the saved pipeline vs the real train split -----------------------------------------
@pytest.fixture(scope="module")
def train_feats() -> pd.DataFrame:
    if not (MODELS / "preprocessing_core.joblib").exists():
        pytest.skip("pipeline not fitted")
    return make_features(load_raw(["train"], CFG, "core"), CFG)


def test_saved_pipeline_statistics_equal_train_only(train_feats: pd.DataFrame) -> None:
    pipe = joblib.load(MODELS / "preprocessing_core.joblib")
    fl = feature_lists(CFG, "core")
    struct = fl["structural_missing"]
    plain = [c for c in fl["numeric"] if c not in struct]
    lo, hi = CFG["features"]["cap_quantiles"]
    cap = pipe.named_transformers_["num"].named_steps["cap"]
    np.testing.assert_allclose(cap.lo_, np.nanquantile(train_feats[plain].astype(float), lo, axis=0))
    np.testing.assert_allclose(cap.hi_, np.nanquantile(train_feats[plain].astype(float), hi, axis=0))
    med = pipe.named_transformers_["num"].named_steps["impute"].statistics_
    capped = np.clip(train_feats[plain].astype(float).values, cap.lo_, cap.hi_)
    np.testing.assert_allclose(med, np.nanmedian(capped, axis=0))
    meta = json.loads((MODELS / "preprocessing_core.json").read_text())
    s = pd.read_csv(REPORTS / "split_summary.csv")
    assert meta["fit_rows"] == int(s[(s.scheme == "out_of_time") & (s.split == "train")].loans.iloc[0])


def test_including_validation_would_change_statistics(train_feats: pd.DataFrame) -> None:
    """Power check: if validation rows leaked into fit, the caps would differ."""
    val = make_features(load_raw(["validation"], CFG, "core"), CFG)
    plain = [c for c in feature_lists(CFG, "core")["numeric"] if c not in CFG["features"]["structural_missing"]]
    hi = CFG["features"]["cap_quantiles"][1]
    a = np.nanquantile(train_feats[plain].astype(float), hi, axis=0)
    b = np.nanquantile(pd.concat([train_feats, val])[plain].astype(float), hi, axis=0)
    assert (~np.isclose(a, b)).sum() > 0


@pytest.mark.needs_data
def test_transform_does_not_depend_on_batch() -> None:
    pipe = joblib.load(MODELS / "preprocessing_core.joblib")
    v = make_features(load_raw(["validation"], CFG, "core"), CFG).iloc[:300]
    full = transform(pipe, v, CFG, "core")
    rev = transform(pipe, v.iloc[::-1], CFG, "core").loc[full.index]
    single = transform(pipe, v.iloc[[7]], CFG, "core")
    pd.testing.assert_frame_equal(full, rev)
    np.testing.assert_allclose(single.values[0], full.iloc[7].values)


def test_affordability_status_rules() -> None:
    a = CFG["affordability"]
    df = pd.DataFrame({"annual_inc": [120000, 60000, 60000, 0], "dti": [10, 30, 40, 10],
                       "installment": [500, 500, 500, 100]})
    out = affordability(df, a)
    assert list(out.affordability_status) == ["ok", "stretched", "unaffordable", "not_assessable"]
    assert out.payment_to_income_pct[1] == pytest.approx(10.0)
