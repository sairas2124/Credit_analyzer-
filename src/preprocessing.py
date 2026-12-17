"""Phase 4: the single scikit-learn preprocessing pipeline, fitted on TRAIN only.

    numeric (non-structural): QuantileCapper -> median imputer -> StandardScaler
    numeric (structural-missing): QuantileCapper -> median imputer + missing indicator -> scaler
    categorical: constant 'missing' imputer -> OneHotEncoder(min_frequency, unknown -> infrequent)

Every learned statistic (cap quantiles, medians, scaler moments, category frequencies) comes
from the rows passed to `fit`. `fit_and_save` passes the out-of-time train split and nothing
else; tests/test_pipeline_leakage.py proves it by recomputing the statistics from train.

Usage: python -m src.preprocessing
"""
from __future__ import annotations

from typing import Any

import joblib
import numpy as np
import pandas as pd
from scipy.stats import spearmanr
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from src.transformers import QuantileCapper
from src.feature_engineering import feature_lists, load_raw, make_features
from src.utils import REPORTS, ROOT, file_sha256, load_config, log_stage, utc_now, write_json

MODELS = ROOT / "models"


def build_pipeline(cfg: dict[str, Any], feature_set: str = "core") -> ColumnTransformer:
    fl = feature_lists(cfg, feature_set)
    f = cfg["features"]
    lo, hi = f["cap_quantiles"]
    struct = fl["structural_missing"]
    plain = [c for c in fl["numeric"] if c not in struct]
    num = lambda ind: Pipeline([("cap", QuantileCapper(lo, hi)),  # noqa: E731
                                ("impute", SimpleImputer(strategy="median", add_indicator=ind)),
                                ("scale", StandardScaler())])
    cat = Pipeline([("impute", SimpleImputer(strategy="constant", fill_value=f["missing_category_label"])),
                    ("onehot", OneHotEncoder(min_frequency=f["min_category_loans"],
                                             handle_unknown="infrequent_if_exist", sparse_output=False))])
    return ColumnTransformer([("num", num(False), plain), ("num_struct", num(True), struct),
                              ("cat", cat, fl["categorical"])],
                             remainder="drop", verbose_feature_names_out=False)


def _as_object_cats(df: pd.DataFrame, cats: list[str]) -> pd.DataFrame:
    """sklearn's imputer needs object dtype with np.nan for missing categorical values."""
    out = df.copy()
    for c in cats:
        out[c] = out[c].astype(object).where(out[c].notna(), np.nan)
    return out


def value_groups(x: pd.Series, min_rows: int) -> pd.Series:
    """Ordered groups of consecutive values, each with >= min_rows rows (for sparse counts)."""
    vc = x.value_counts().sort_index()
    edges, acc = [], 0
    for v, n in vc.items():
        acc += n
        if acc >= min_rows:
            edges.append(v)
            acc = 0
    if acc and edges:
        edges = edges[:-1]  # fold a small tail into the last group
    bins = [-np.inf] + edges + [np.inf]
    return pd.cut(x, bins=sorted(set(bins)), right=True)


def sign_check(X: pd.DataFrame, y: pd.Series, cfg: dict[str, Any], feature_set: str) -> pd.DataFrame:
    """Train-only check of each expected sign: Spearman of decile order vs default rate."""
    signs = cfg["features"]["expected_sign"]
    rows = []
    min_rows = cfg["features"]["sign_check_min_group_rows"]
    for c in feature_lists(cfg, feature_set)["numeric"]:
        x = X[c]
        bands = pd.qcut(x, 10, duplicates="drop")
        method = "deciles"
        if bands.nunique() < 3:
            bands, method = value_groups(x, min_rows), "ordered_value_groups"
        g = y.groupby(bands, observed=True).mean()
        rho = float(spearmanr(range(len(g)), g.values).statistic) if len(g) >= 2 else np.nan
        exp = signs[c]
        agrees = (exp == "+" and rho > 0) or (exp == "-" and rho < 0)
        use = exp in "+-" and agrees and abs(rho) >= cfg["features"]["monotone_min_abs_rho"]
        verdict = ("no_prior" if exp == "0" else "untestable" if rho != rho
                   else "agrees" if agrees else "disagrees")
        rows.append({"feature": c, "expected_sign": exp, "method": method, "train_bands": len(g),
                     "train_spearman_band_vs_rate": round(rho, 3) if rho == rho else None,
                     "verdict": verdict,
                     "monotone_constraint": (1 if exp == "+" else -1) if use else 0})
    return pd.DataFrame(rows)


def fit_and_save(feature_set: str = "core") -> dict[str, Any]:
    cfg = load_config()
    with log_stage(f"preprocessing:fit:{feature_set}"):
        tr = make_features(load_raw(["train"], cfg, feature_set), cfg)
        fl = feature_lists(cfg, feature_set)
        X = _as_object_cats(tr, fl["categorical"])
        pipe = build_pipeline(cfg, feature_set).fit(X)
        names = list(pipe.get_feature_names_out())
        path = MODELS / f"preprocessing_{feature_set}.joblib"
        MODELS.mkdir(exist_ok=True)
        joblib.dump(pipe, path)
        sc = sign_check(tr, tr.default_12m, cfg, feature_set)
        sc.to_csv(REPORTS / "tables" / f"feature_sign_check_{feature_set}.csv", index=False)
        meta = {"feature_set": feature_set, "fitted_on_split": "train", "fit_rows": len(tr),
                "fit_issue_month_min": int(tr.issue_month_idx.min()), "fit_issue_month_max": int(tr.issue_month_idx.max()),
                "n_output_features": len(names), "output_features": names,
                "raw_inputs": fl["raw"], "pipeline_sha256": file_sha256(path), "written_utc": utc_now()}
        write_json(MODELS / f"preprocessing_{feature_set}.json", meta)
    print({k: v for k, v in meta.items() if k not in {"output_features", "raw_inputs"}})
    print(sc.to_string(index=False))
    return meta


def transform(pipe: ColumnTransformer, df: pd.DataFrame, cfg: dict[str, Any], feature_set: str) -> pd.DataFrame:
    fl = feature_lists(cfg, feature_set)
    X = _as_object_cats(df, fl["categorical"])
    return pd.DataFrame(pipe.transform(X), columns=pipe.get_feature_names_out(), index=df.index)


if __name__ == "__main__":
    fit_and_save("core")
    fit_and_save("core_plus_lender")
