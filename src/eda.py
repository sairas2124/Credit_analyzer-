"""Phase 3 exploratory analysis on the TRAINING split only.

Reads rows whose out-of-time split is 'train' (2007-06 to 2016-06) and nothing else; the
loader asserts it. Every output feeds a finding -> decision line in reports/eda_findings.md.

Outputs (reports/tables/eda_*, reports/figures/eda_*):
  overview, missingness (overall, by issue year, missing-vs-present default rates),
  outliers and impossible values, default rate by equal-frequency band with Wilson
  intervals, default rate by category, Spearman-redundant pairs, distributions.
"""
from __future__ import annotations

from typing import Any

import duckdb
import numpy as np
import pandas as pd
from scipy.stats import norm, spearmanr

from src.data_loader import interim_path
from src.splits import SPLITS_PARQUET, wilson
from src.utils import REPORTS, load_config, log_stage, write_json

T, F = REPORTS / "tables", REPORTS / "figures"
DATE_COLS = {"earliest_cr_line": "credit_history_months",
             "sec_app_earliest_cr_line": "sec_app_credit_history_months"}
BAND_FEATURES = ["annual_inc", "loan_amnt", "int_rate", "credit_history_months", "dti",
                 "fico_range_low", "revol_util", "inq_last_6mths"]
CATEGORY_FEATURES = ["term", "grade", "purpose", "home_ownership", "emp_length", "verification_status"]


def load_train(cfg: dict[str, Any]) -> pd.DataFrame:
    """Eligible features + target for training rows only; date columns -> months of history."""
    fa = pd.read_csv(REPORTS / "feature_availability.csv")
    feats = fa[fa.use.isin(["candidate_model_input", "lender_pricing_set"])].column.tolist()
    sel = []
    for c in feats:
        if c in DATE_COLS:
            sel.append(f"date_diff('month', strptime(r.{c}, '%b-%Y'), strptime(r.issue_d, '%b-%Y')) AS {DATE_COLS[c]}")
        elif c == "term":
            sel.append("TRY_CAST(trim(replace(r.term, 'months', '')) AS INT) AS term")
        else:
            sel.append(f"r.{c}")
    df = duckdb.sql(
        f"""SELECT s.split_oot, s.issue_month_idx, s.default_12m, {', '.join(sel)}
            FROM '{interim_path(cfg, "hf_lc_accepted")}' r
            JOIN '{SPLITS_PARQUET}' s ON TRY_CAST(r.id AS BIGINT) = s.id
            WHERE s.split_oot = 'train'"""
    ).df()
    assert (df.split_oot == "train").all(), "EDA must read training rows only"
    df["issue_year"] = (df.issue_month_idx // 12).astype(int)
    return df.drop(columns="split_oot")


def feature_cols(df: pd.DataFrame) -> list[str]:
    return [c for c in df.columns if c not in {"issue_month_idx", "default_12m", "issue_year"}]


def overview(df: pd.DataFrame) -> dict[str, Any]:
    fc = feature_cols(df)
    dtypes = df[fc].dtypes.astype(str).value_counts().to_dict()
    dup_rows = int(df[fc].astype(str).duplicated().sum())
    return {"rows": len(df), "defaults": int(df.default_12m.sum()),
            "default_rate": round(float(df.default_12m.mean()), 5), "features": len(fc),
            "dtype_counts": dtypes, "first_issue_year": int(df.issue_year.min()),
            "last_issue_year": int(df.issue_year.max()), "duplicate_feature_rows": dup_rows,
            "loans_by_year": df.issue_year.value_counts().sort_index().to_dict()}


def missingness(df: pd.DataFrame, era_min: float) -> pd.DataFrame:
    """Null share overall and by year; default rate missing vs present, raw and within-year."""
    rows = []
    for c in feature_cols(df):
        miss = df[c].isna()
        r: dict[str, Any] = {"feature": c, "null_share_train": round(float(miss.mean()), 4)}
        by_year = miss.groupby(df.issue_year).mean()
        r.update({f"null_{y}": round(float(v), 3) for y, v in by_year.items()})
        r["era_limited"] = bool(1 - miss.mean() < era_min)
        if 0 < miss.mean() < 1:
            r["dr_missing"] = round(float(df.default_12m[miss].mean()), 5)
            r["dr_present"] = round(float(df.default_12m[~miss].mean()), 5)
            # Within-year comparison removes the era effect: average gap over years with both
            g = df.assign(m=miss).groupby(["issue_year", "m"]).default_12m.agg(["mean", "size"]).unstack("m")
            both = g.dropna()
            if len(both):
                w = both[("size", True)] + both[("size", False)]
                gap = (both[("mean", True)] - both[("mean", False)])
                r["within_year_gap_missing_minus_present"] = round(float((gap * w).sum() / w.sum()), 5)
                r["years_with_both"] = len(both)
        rows.append(r)
    return pd.DataFrame(rows).sort_values("null_share_train", ascending=False)


def outliers(df: pd.DataFrame, qs: list[float]) -> pd.DataFrame:
    rows = []
    for c in feature_cols(df):
        x = df[c]
        if not pd.api.types.is_numeric_dtype(x) or x.notna().sum() == 0:
            continue
        q = x.quantile(qs)
        rows.append({"feature": c, "min": x.min(), **{f"q{v:g}": q[v] for v in qs}, "max": x.max(),
                     "n_negative": int((x < 0).sum()), "n_nonmissing": int(x.notna().sum())})
    out = pd.DataFrame(rows)
    checks = {"annual_inc_le_0": int((df.annual_inc <= 0).sum()), "dti_negative": int((df.dti < 0).sum()),
              "dti_gt_100": int((df.dti > 100).sum()), "dti_missing": int(df.dti.isna().sum()),
              "revol_util_gt_100": int((df.revol_util > 100).sum()),
              "credit_history_months_negative": int((df.credit_history_months < 0).sum())}
    write_json(T / "eda_impossible_values.json", checks)
    return out


def by_band(df: pd.DataFrame, n: int, z: float) -> pd.DataFrame:
    rows = []
    for c in BAND_FEATURES:
        x = df[c]
        bands = pd.qcut(x, n, duplicates="drop")
        g = df.groupby(bands, observed=True).default_12m.agg(["sum", "size"])
        miss = df[x.isna()].default_12m
        if len(miss):
            g.loc["missing"] = [miss.sum(), len(miss)]
        for i, (b, r) in enumerate(g.iterrows()):
            lo, hi = wilson(int(r["sum"]), int(r["size"]), z)
            rows.append({"feature": c, "band_order": i, "band": str(b), "loans": int(r["size"]),
                         "defaults": int(r["sum"]), "default_rate": r["sum"] / r["size"],
                         "ci_low": lo, "ci_high": hi})
    out = pd.DataFrame(rows)
    return out


def band_direction(bands: pd.DataFrame) -> pd.DataFrame:
    """Spearman of band order vs default rate (non-missing bands) and top/bottom ratio."""
    rows = []
    for c, g in bands[bands.band != "missing"].groupby("feature", sort=False):
        rho = spearmanr(g.band_order, g.default_rate).statistic
        rows.append({"feature": c, "n_bands": len(g), "spearman_band_vs_rate": round(float(rho), 3),
                     "rate_lowest_band": round(float(g.default_rate.iloc[0]), 5),
                     "rate_highest_band": round(float(g.default_rate.iloc[-1]), 5),
                     "min_band_rate": round(float(g.default_rate.min()), 5),
                     "max_band_rate": round(float(g.default_rate.max()), 5)})
    return pd.DataFrame(rows)


def by_category(df: pd.DataFrame, z: float) -> pd.DataFrame:
    rows = []
    for c in CATEGORY_FEATURES:
        lvl = df[c].astype(object).where(df[c].notna(), "missing").astype(str)
        g = df.groupby(lvl).default_12m.agg(["sum", "size"])
        for k, r in g.iterrows():
            lo, hi = wilson(int(r["sum"]), int(r["size"]), z)
            rows.append({"feature": c, "level": k, "loans": int(r["size"]), "defaults": int(r["sum"]),
                         "default_rate": r["sum"] / r["size"], "ci_low": lo, "ci_high": hi})
    return pd.DataFrame(rows)


def redundant_pairs(df: pd.DataFrame, thr: float, n: int, seed: int) -> pd.DataFrame:
    num = [c for c in feature_cols(df) if pd.api.types.is_numeric_dtype(df[c]) and df[c].notna().mean() > 0.01]
    s = df[num].sample(min(n, len(df)), random_state=seed)
    rho = s.corr(method="spearman", min_periods=1000)
    pairs = []
    for i, a in enumerate(num):
        for b in num[i + 1:]:
            r = rho.loc[a, b]
            if pd.notna(r) and abs(r) >= thr:
                pairs.append({"feature_a": a, "feature_b": b, "spearman": round(float(r), 4)})
    return pd.DataFrame(pairs).sort_values("spearman", key=abs, ascending=False)


def sentinel_coding_by_year(df: pd.DataFrame) -> pd.DataFrame:
    """Share missing, and share == 0 among non-missing, of months-since fields by year.

    Detects a coding change: early years store 'no event' as 0, later years as missing.
    """
    cols = ["mths_since_last_record", "mths_since_last_delinq"]
    g = df.groupby("issue_year")
    out = pd.DataFrame({"loans": g.size()})
    for c in cols:
        out[f"{c}_null_share"] = g[c].apply(lambda s: s.isna().mean()).round(3)
        out[f"{c}_zero_share_of_nonmissing"] = g[c].apply(lambda s: (s.dropna() == 0).mean()).round(3)
    out["delinq_2yrs_zero_share"] = g["delinq_2yrs"].apply(lambda s: (s == 0).mean()).round(3)
    return out.reset_index()


# ---- figures ----------------------------------------------------------------------------
def _plt():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    return plt


def fig_bands(bands: pd.DataFrame, dirn: pd.DataFrame) -> None:
    plt = _plt()
    fig, axes = plt.subplots(2, 4, figsize=(16, 7.5))
    for ax, c in zip(axes.flat, BAND_FEATURES):
        g = bands[(bands.feature == c) & (bands.band != "missing")]
        d = dirn.set_index("feature").loc[c]
        ax.errorbar(g.band_order + 1, g.default_rate * 100,
                    yerr=[((g.default_rate - g.ci_low) * 100).clip(lower=0), ((g.ci_high - g.default_rate) * 100).clip(lower=0)],
                    fmt="o-", color="#1f4e79", ms=4, capsize=2)
        ax.set_title(f"{c}: {d.rate_lowest_band*100:.1f}% → {d.rate_highest_band*100:.1f}% "
                     f"(ρ={d.spearman_band_vs_rate:+.2f})", fontsize=9)
        ax.set_xlabel("Equal-frequency band (low → high value)", fontsize=8)
        ax.set_ylabel("12-month default rate (%)", fontsize=8)
    fig.suptitle("Train only: default rate by band, 95% Wilson intervals — int_rate, FICO, DTI and "
                 "inquiries rank risk most steeply", fontsize=11)
    fig.tight_layout()
    fig.savefig(F / "eda_default_by_band.png", dpi=120)
    plt.close(fig)


def fig_categories(cats: pd.DataFrame) -> None:
    plt = _plt()
    fig, axes = plt.subplots(2, 3, figsize=(16, 8))
    for ax, c in zip(axes.flat, CATEGORY_FEATURES):
        g = cats[cats.feature == c].sort_values("default_rate")
        ax.barh(g.level, g.default_rate * 100, color="#9aa5b1",
                xerr=[((g.default_rate - g.ci_low) * 100).clip(lower=0), ((g.ci_high - g.default_rate) * 100).clip(lower=0)])
        ax.set_title(c, fontsize=10)
        ax.set_xlabel("12-month default rate (%)", fontsize=8)
        ax.tick_params(labelsize=7)
    fig.suptitle("Train only: default rate by category — grade and term separate risk; "
                 "rare home_ownership levels are too thin to estimate", fontsize=11)
    fig.tight_layout()
    fig.savefig(F / "eda_default_by_category.png", dpi=120)
    plt.close(fig)


def fig_missing(miss: pd.DataFrame) -> None:
    plt = _plt()
    m = miss[(miss.null_share_train > 0.02)].set_index("feature")
    yrs = [c for c in m.columns if c.startswith("null_") and c[5:].isdigit()]
    fig, ax = plt.subplots(figsize=(10, max(4, 0.17 * len(m))))
    im = ax.imshow(m[yrs].values, aspect="auto", cmap="Greys", vmin=0, vmax=1)
    ax.set_xticks(range(len(yrs)), [y[5:] for y in yrs], fontsize=8)
    ax.set_yticks(range(len(m)), m.index, fontsize=6)
    ax.set_xlabel("Issue year (train)")
    fig.colorbar(im, ax=ax, label="Share missing")
    ax.set_title("Missingness follows the calendar: bureau blocks switch on in 2012, 2013 and Dec-2015")
    fig.tight_layout()
    fig.savefig(F / "eda_missing_by_year.png", dpi=120)
    plt.close(fig)


def fig_distributions(df: pd.DataFrame) -> None:
    plt = _plt()
    cols = [("annual_inc", True), ("loan_amnt", False), ("dti", False), ("fico_range_low", False),
            ("int_rate", False), ("credit_history_months", False), ("revol_util", False), ("inq_last_6mths", False)]
    fig, axes = plt.subplots(2, 4, figsize=(16, 7))
    for ax, (c, logx) in zip(axes.flat, cols):
        x = df[c].dropna()
        if logx:
            x = np.log10(x[x > 0])
        lo, hi = x.quantile([0.001, 0.999])
        ax.hist(x.clip(lo, hi), bins=60, color="#1f4e79", alpha=0.8)
        ax.set_title(("log10 " if logx else "") + c + " (clipped at p0.1/p99.9 for display)", fontsize=9)
        ax.set_ylabel("Loans", fontsize=8)
    fig.suptitle("Train only: income is heavy-tailed (log scale); DTI, utilisation and income have "
                 "extreme tails that need capping for linear models", fontsize=11)
    fig.tight_layout()
    fig.savefig(F / "eda_distributions.png", dpi=120)
    plt.close(fig)


def build() -> None:
    cfg = load_config()
    e = cfg["eda"]
    z = float(norm.ppf(0.5 + cfg["splits"]["interval_level"] / 2))
    F.mkdir(parents=True, exist_ok=True)
    with log_stage("eda:train_only"):
        df = load_train(cfg)
        ov = overview(df)
        write_json(T / "eda_overview.json", ov)
        miss = missingness(df, e["era_min_share_filled"])
        miss.to_csv(T / "eda_missingness.csv", index=False)
        outliers(df, e["outlier_quantiles"]).to_csv(T / "eda_outliers.csv", index=False)
        bands = by_band(df, e["n_bands"], z)
        bands.to_csv(T / "eda_default_by_band.csv", index=False)
        dirn = band_direction(bands)
        dirn.to_csv(T / "eda_band_direction.csv", index=False)
        cats = by_category(df, z)
        cats.to_csv(T / "eda_default_by_category.csv", index=False)
        pairs = redundant_pairs(df, e["corr_threshold"], e["corr_sample_rows"], cfg["seeds"]["global"])
        pairs.to_csv(T / "eda_redundant_pairs.csv", index=False)
        sentinel_coding_by_year(df).to_csv(T / "eda_sentinel_coding_by_year.csv", index=False)
        fig_bands(bands, dirn)
        fig_categories(cats)
        fig_missing(miss)
        fig_distributions(df)
    print({k: v for k, v in ov.items() if k != "loans_by_year"})
    print(dirn.to_string(index=False))
    print("era-limited:", miss[miss.era_limited].feature.tolist())
    print(miss[miss.null_share_train.between(0.001, 0.999)][
        ["feature", "null_share_train", "dr_missing", "dr_present", "within_year_gap_missing_minus_present",
         "years_with_both"]].head(45).to_string(index=False))
    print(pairs.to_string(index=False))


if __name__ == "__main__":
    build()
