"""Affordability: can the borrower carry this payment? Kept separate from PD (creditworthiness).

Inputs known at decision time: annual_inc, dti (LendingClub: excludes mortgage AND the requested
loan), installment (the payment if the loan originates; it embeds LendingClub's rate, which is
why it is used here and NOT in the Tier A PD).

    payment_to_income % = 100 * installment / (annual_inc / 12)
    dti_after_loan %    = dti + payment_to_income          (still excludes mortgage)
    status: ok | stretched | unaffordable | not_assessable (missing/invalid income or dti)

Thresholds live in configs/default.yaml -> affordability and are assumptions.
Not observed (stated, never imputed): liquidity, living expenses, income stability, mortgage payment.
"""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from src.utils import REPORTS, load_config, log_stage

STATUSES = ["ok", "stretched", "unaffordable", "not_assessable"]


def affordability(df: pd.DataFrame, acfg: dict[str, Any]) -> pd.DataFrame:
    """Row-wise affordability fields. Expects cleaned columns annual_inc, dti, installment."""
    monthly = df["annual_inc"].where(df["annual_inc"] > 0) / 12
    pti = 100 * df["installment"] / monthly
    after = df["dti"] + pti
    status = np.select(
        [pti.isna() | after.isna(),
         (after > acfg["dti_after_loan_stretched_max"]),
         (after > acfg["dti_after_loan_ok_max"]) | (pti > acfg["payment_to_income_stretched_min"])],
        ["not_assessable", "unaffordable", "stretched"], "ok")
    return pd.DataFrame({"payment_to_income_pct": pti.round(2), "dti_after_loan_pct": after.round(2),
                         "affordability_status": status}, index=df.index)


def train_report() -> pd.DataFrame:
    """Status mix and 12-month default rate by status on TRAIN only (evidence it differs from PD)."""
    from src.feature_engineering import clean, load_raw

    cfg = load_config()
    with log_stage("affordability:train_report"):
        tr = clean(load_raw(["train"], cfg, "core_plus_lender"), cfg)
        a = affordability(tr, cfg["affordability"])
        g = a.assign(y=tr.default_12m).groupby("affordability_status").y.agg(["size", "sum", "mean"])
        g = g.reindex(STATUSES).fillna(0).rename(columns={"size": "loans", "sum": "defaults", "mean": "default_rate"})
        g["share"] = (g.loans / g.loans.sum()).round(4)
        g["default_rate"] = g.default_rate.round(5)
        g.reset_index().to_csv(REPORTS / "tables" / "affordability_train.csv", index=False)
    print(g.to_string())
    return g


if __name__ == "__main__":
    train_report()
