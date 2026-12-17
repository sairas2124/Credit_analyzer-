"""Phase 1 leakage scan: how well does each column alone predict default_12m?

Runs on in-population loans issued up to `target.leakage_scan_last_issue_month` only, which
lies inside the future training period, so no validation or test row is read.

Each column is binned (numeric: up to N quantile bins; text: top-K values + 'other'), with
missing values as their own bin. The score of a row is its bin's default rate and the AUC of
that score is reported. This is in-sample, but with at most ~50 bins on ~1M rows the
optimism is negligible. A column with AUC above `target.leakage_auc_alarm` must be explained
or dropped (CLAUDE.md rule 4; brief Phase 1).
"""
from __future__ import annotations

import duckdb
import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

from src.data_loader import interim_path
from src.target import TARGET_PARQUET, ym_index
from src.utils import REPORTS, load_config, log_stage

N_NUMERIC_BINS = 20
TOP_K_CATEGORIES = 50


def binned_auc(x: pd.Series, y: np.ndarray) -> tuple[float, int]:
    """AUC of a column's bin-level default rate, and the number of bins used."""
    if pd.api.types.is_numeric_dtype(x) and x.nunique(dropna=True) > N_NUMERIC_BINS:
        bins = pd.qcut(x, N_NUMERIC_BINS, duplicates="drop").astype(str)
    else:
        s = x.astype(str).where(x.notna(), "__missing__")
        top = s.value_counts().index[:TOP_K_CATEGORIES]
        bins = s.where(s.isin(top), "__other__")
    bins = bins.where(x.notna(), "__missing__")
    rate = pd.Series(y).groupby(bins.values).transform("mean").values
    n_bins = int(pd.Series(bins).nunique())
    if n_bins < 2:
        return 0.5, n_bins
    return float(roc_auc_score(y, rate)), n_bins


def scan() -> pd.DataFrame:
    cfg = load_config()
    tcfg = cfg["target"]
    cutoff = ym_index(tcfg["leakage_scan_last_issue_month"])
    with log_stage("leakage:scan"):
        df = duckdb.sql(
            f"""SELECT r.*, t.default_12m
                FROM (SELECT *, TRY_CAST(id AS BIGINT) AS _id FROM '{interim_path(cfg, "hf_lc_accepted")}'
                      WHERE loan_amnt IS NOT NULL) r
                JOIN '{TARGET_PARQUET}' t ON r._id = t.id
                WHERE t.population_status = 'in_population' AND t.issue_month_idx <= {cutoff}"""
        ).df()
        y = df.pop("default_12m").astype(int).values
        df = df.drop(columns="_id")
        rows = []
        for c in df.columns:
            auc, nb = binned_auc(df[c], y)
            rows.append({"column": c, "univariate_auc": round(auc, 4), "n_bins": nb,
                         "null_share_scan_rows": round(float(df[c].isna().mean()), 4)})
        out = pd.DataFrame(rows).sort_values("univariate_auc", ascending=False)
        out["above_alarm"] = out.univariate_auc > tcfg["leakage_auc_alarm"]
        out.insert(0, "scan_rows", len(df))
        out.insert(1, "scan_defaults", int(y.sum()))
        out.to_csv(REPORTS / "tables" / "leakage_univariate_auc.csv", index=False)
    print(f"scan rows {len(df):,}, defaults {int(y.sum()):,}")
    print(out.head(25).to_string(index=False))
    return out


if __name__ == "__main__":
    scan()
