"""Phase 2: population stability index (PSI) of every eligible feature, train vs later sets.

Bins are fitted on the training rows only (numeric: quantile edges; categorical: training
categories, top-K, else 'other'; missing is its own bin) and then applied unchanged to
validation, calibration and test. PSI = sum((a - e) * ln(a / e)) over bins, with e the train
share and a the later-set share, both floored at `psi_epsilon`.

Features: every column whose Phase 1 use is candidate_model_input or lender_pricing_set.
Raw credit-line dates are converted to months of history at issue (a month string has no
meaningful distribution). Test rows are read only for these feature distributions; the
access is logged.
"""
from __future__ import annotations

import duckdb
import numpy as np
import pandas as pd

from src.data_loader import interim_path
from src.splits import SPLITS_PARQUET
from src.utils import REPORTS, load_config, log_stage, log_test_access

DATE_COLS = {"earliest_cr_line", "sec_app_earliest_cr_line"}


def _bins_numeric(train: pd.Series, n: int) -> np.ndarray:
    edges = np.unique(np.nanquantile(train.dropna().astype(float), np.linspace(0, 1, n + 1)))
    return edges


def _assign(x: pd.Series, spec: dict) -> pd.Series:
    if spec["kind"] == "numeric":
        e = spec["edges"]
        b = np.searchsorted(e[1:-1], x.astype(float).values, side="right").astype(object)
        b = pd.Series(b, index=x.index).astype(str)
    else:
        s = x.astype(str)
        b = s.where(s.isin(spec["cats"]), "__other__")
    return b.where(x.notna(), "__missing__")


def psi(expected: pd.Series, actual: pd.Series, eps: float) -> float:
    e = expected.value_counts(normalize=True)
    a = actual.value_counts(normalize=True)
    idx = e.index.union(a.index)
    e = e.reindex(idx, fill_value=0).clip(lower=eps)
    a = a.reindex(idx, fill_value=0).clip(lower=eps)
    return float(((a - e) * np.log(a / e)).sum())


def build() -> pd.DataFrame:
    cfg = load_config()
    st = cfg["stability"]
    fa = pd.read_csv(REPORTS / "feature_availability.csv")
    feats = fa[fa.use.isin(["candidate_model_input", "lender_pricing_set"])]
    with log_stage("stability:psi"):
        sel = []
        for c in feats.column:
            if c in DATE_COLS:
                sel.append(f"date_diff('month', strptime(r.{c}, '%b-%Y'), strptime(r.issue_d, '%b-%Y')) AS {c}")
            else:
                sel.append(f"r.{c}")
        df = duckdb.sql(
            f"""SELECT s.split_oot, {', '.join(sel)}
                FROM '{interim_path(cfg, "hf_lc_accepted")}' r
                JOIN '{SPLITS_PARQUET}' s ON TRY_CAST(r.id AS BIGINT) = s.id
                WHERE s.split_oot <> 'gap'"""
        ).df()
        log_test_access(2, "feature_psi", f"feature distributions of {len(feats)} eligible columns in test months; "
                                          "no labels, no model")
        tr = df[df.split_oot == "train"]
        rows = []
        for c, use in zip(feats.column, feats.use):
            x = tr[c]
            numeric = pd.api.types.is_numeric_dtype(x) and x.nunique(dropna=True) > st["psi_bins"]
            if numeric:
                spec = {"kind": "numeric", "edges": _bins_numeric(x, st["psi_bins"])}
            else:
                cats = x.dropna().astype(str).value_counts().index[: st["psi_top_categories"]]
                spec = {"kind": "categorical", "cats": set(cats)}
            btr = _assign(x, spec)
            row = {"feature": c, "use": use, "bin_kind": spec["kind"], "n_bins_train": int(btr.nunique()),
                   "null_share_train": round(float(x.isna().mean()), 4)}
            for s in ["validation", "calibration", "test"]:
                xs = df.loc[df.split_oot == s, c]
                bs = _assign(xs, spec)
                row[f"psi_{s}"] = round(psi(btr, bs, st["psi_epsilon"]), 4)
                # Same bins, missing rows dropped from both sides: value drift alone
                row[f"psi_values_{s}"] = (round(psi(btr[btr != "__missing__"], bs[bs != "__missing__"],
                                                    st["psi_epsilon"]), 4)
                                          if (bs != "__missing__").any() and (btr != "__missing__").any() else np.nan)
                row[f"null_share_{s}"] = round(float(xs.isna().mean()), 4)
            rows.append(row)
        out = pd.DataFrame(rows)
        worst = out[["psi_validation", "psi_calibration", "psi_test"]].max(axis=1)
        out["max_psi"] = worst
        out["status"] = np.select([worst > st["psi_shift"], worst >= st["psi_watch"]], ["shifted", "watch"], "stable")
        out["max_psi_values"] = out[["psi_values_validation", "psi_values_calibration", "psi_values_test"]].max(axis=1)
        out["status_values_only"] = np.select([out.max_psi_values > st["psi_shift"], out.max_psi_values >= st["psi_watch"]],
                                              ["shifted", "watch"], "stable")
        null_jump = out[["null_share_validation", "null_share_calibration", "null_share_test"]].sub(
            out.null_share_train, axis=0).abs().max(axis=1)
        out["max_null_share_change"] = null_jump.round(4)
        out["driver"] = np.select(
            [(out.status == "stable"),
             (out.null_share_train >= st["absent_in_train_null_share"]),
             (out.status_values_only != "stable") & (null_jump >= st["null_share_change_flag"]),
             (out.status_values_only != "stable")],
            ["none", "absent_in_train", "values_and_missingness", "values"], "missingness")
        out = out.sort_values("max_psi", ascending=False)
        out.to_csv(REPORTS / "tables" / "psi_features.csv", index=False)
    print(pd.crosstab(out.status, out.driver).to_string())
    v = out[out.driver.isin(["values", "values_and_missingness"])].sort_values("max_psi_values", ascending=False)
    print(v[["feature", "use", "null_share_train", "psi_values_validation", "psi_values_calibration",
             "psi_values_test", "status_values_only"]].to_string(index=False))
    return out


if __name__ == "__main__":
    build()
