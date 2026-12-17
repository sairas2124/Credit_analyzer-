"""Phase 4: load, clean and derive features. Everything here is ROW-WISE and stateless.

Nothing in this module learns from data: each output row depends only on the same input
row (and fixed config values). All statistics (caps, medians, category frequencies, scaling)
live in the fitted pipeline in src/preprocessing.py, which is fitted on train only.

Test-split guard: `load_raw` refuses the test split unless allow_test=True. Only the
Phase 9 opening sets it.
"""
from __future__ import annotations

from typing import Any, Iterable

import duckdb
import numpy as np
import pandas as pd

from src.data_loader import interim_path
from src.splits import SPLITS_PARQUET
from src.utils import REPORTS, load_config

GRADES = "ABCDEFG"


def feature_lists(cfg: dict[str, Any], feature_set: str = "core") -> dict[str, list[str]]:
    """Raw input columns, model numeric features and categoricals for a feature set.

    feature_set: 'core' (Tier A, no lender pricing) or 'core_plus_lender'.
    """
    f = cfg["features"]
    fa = pd.read_csv(REPORTS / "feature_availability.csv")
    era = set(sum(f["exclude_era_limited"].values(), []))
    cand = [c for c in fa[fa.use == "candidate_model_input"].column if c not in era and c not in f["drop_redundant"]]
    raw = list(cand)
    lender_num = ["int_rate", "installment", "grade_ordinal", "sub_grade_ordinal"]
    if feature_set == "core_plus_lender":
        raw += ["int_rate", "installment", "grade", "sub_grade"] + f["lender_categorical"]
    elif feature_set != "core":
        raise ValueError(feature_set)
    cats = list(f["categorical"]) + (list(f["lender_categorical"]) if feature_set == "core_plus_lender" else [])
    signs = f["expected_sign"]
    numeric = [c for c in signs if c not in lender_num] if feature_set == "core" else list(signs)
    return {"raw": raw, "numeric": numeric, "categorical": cats,
            "structural_missing": [c for c in f["structural_missing"] if c in numeric]}


def load_raw(splits: Iterable[str], cfg: dict[str, Any] | None = None, feature_set: str = "core",
             allow_test: bool = False) -> pd.DataFrame:
    """Raw columns for the requested out-of-time splits, plus id, issue month, split, target."""
    cfg = cfg or load_config()
    splits = list(splits)
    if "test" in splits and not allow_test:
        raise PermissionError("The test split is opened once, in Phase 9 (CLAUDE.md rule 5).")
    raw = feature_lists(cfg, feature_set)["raw"]
    sel = ", ".join(f"r.{c}" for c in raw)
    in_list = ", ".join(f"'{s}'" for s in splits)
    df = duckdb.sql(
        f"""SELECT s.id, s.issue_month_idx, s.split_oot, s.default_12m, r.issue_d, {sel}
            FROM '{interim_path(cfg, "hf_lc_accepted")}' r
            JOIN '{SPLITS_PARQUET}' s ON TRY_CAST(r.id AS BIGINT) = s.id
            WHERE s.split_oot IN ({in_list})
            ORDER BY s.id"""
    ).df()
    assert set(df.split_oot) <= set(splits)
    return df


def clean(df: pd.DataFrame, cfg: dict[str, Any]) -> pd.DataFrame:
    """Row-wise cleaning decided in Phase 3 (reports/eda_findings.md)."""
    f = cfg["features"]
    out = df.copy()
    issue = pd.to_datetime(out["issue_d"], format="%b-%Y")
    # Sentinel 0 meant "no event" up to 2008 (finding 5)
    s = f["sentinel_zero_to_missing"]
    early = issue.dt.year <= s["issue_year_max"]
    for c in s["columns"]:
        out.loc[early & (out[c] == 0), c] = np.nan
    # Impossible / sentinel values (finding 6)
    inv = f["invalid_to_missing"]
    out.loc[out.annual_inc <= inv["annual_inc_le"], "annual_inc"] = np.nan
    out.loc[(out.dti < inv["dti_lt"]) | (out.dti > inv["dti_gt"]), "dti"] = np.nan
    # Credit history length at the APPLICATION (issue) month, never today's date
    ecl = pd.to_datetime(out["earliest_cr_line"], format="%b-%Y", errors="coerce")
    out["credit_history_months"] = ((issue.dt.year - ecl.dt.year) * 12 + issue.dt.month - ecl.dt.month).astype(float)
    out["term"] = pd.to_numeric(out["term"].astype(str).str.replace("months", "").str.strip(), errors="coerce")
    for lvl, members in f["merge_levels"]["home_ownership"].items():
        out.loc[out.home_ownership.isin(members), "home_ownership"] = lvl
    if "grade" in out:
        out["grade_ordinal"] = out["grade"].map({g: i + 1 for i, g in enumerate(GRADES)}).astype(float)
        out["sub_grade_ordinal"] = out["sub_grade"].map(
            lambda v: GRADES.index(v[0]) * 5 + int(v[1]) if isinstance(v, str) else np.nan).astype(float)
    return out.drop(columns=["earliest_cr_line"])


def _ratio(a: pd.Series, b: pd.Series) -> pd.Series:
    """a / b with b <= 0 or missing -> NaN (never divide by zero or a negative income)."""
    return (a / b.where(b > 0)).astype(float)


def add_domain_features(df: pd.DataFrame) -> pd.DataFrame:
    """Derived application-time ratios (rate-free; Phase 3 finding 11)."""
    out = df.copy()
    monthly_inc = out.annual_inc / 12
    out["loan_to_income"] = _ratio(out.loan_amnt, out.annual_inc)
    out["principal_per_month_to_income"] = _ratio(out.loan_amnt / out.term, monthly_inc)
    out["revol_bal_to_income"] = _ratio(out.revol_bal, out.annual_inc)
    out["debt_ex_mort_to_income"] = _ratio(out.total_bal_ex_mort, out.annual_inc)
    out["open_to_total_acc"] = _ratio(out.open_acc, out.total_acc)
    return out


def make_features(df: pd.DataFrame, cfg: dict[str, Any]) -> pd.DataFrame:
    return add_domain_features(clean(df, cfg))
