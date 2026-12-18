"""Phase 8A: uncertainty and reliability. Out-of-distribution flags, a binned PD interval with
measured coverage, and subgroup performance. Champion = xgb_monotone (Phase 8).

OOD flag (any of):
  * out_of_range: count of numeric inputs outside the train [0.1%, 99.9%] range exceeds train's 99.9th pct
  * missing: count of missing inputs exceeds train's 99.9th percentile
  * unseen_category: a categorical value never seen in train
  * anomaly: isolation-forest score (fitted on a train sample of transformed inputs) below a
    threshold set ON VALIDATION so that the total flag rate equals `target_flag_rate`.
Reported for flagged against unflagged rows on validation and (held out from the threshold
choice) on the calibration split. A flagged applicant is referred (outside_training_population).
PD interval: equal-frequency PD bins from the calibration split; interval = 95% Wilson interval of
the bin's calibration default rate; coverage measured on validation. Published only if coverage
is within the configured tolerance of nominal.
"""
from __future__ import annotations

from typing import Any

import joblib
import numpy as np
import pandas as pd
from scipy.stats import norm
from sklearn.ensemble import IsolationForest

from src.backtest import hanley_auc
from src.calibrate import CENSUS_REGION, load_context, slope_citl
from src.evaluate import Scored
from src.feature_engineering import feature_lists, load_raw, make_features
from src.preprocessing import MODELS, transform
from src.splits import wilson
from src.utils import REPORTS, ROOT, load_config, log_stage, write_json

T, F = REPORTS / "tables", REPORTS / "figures"
PROC = ROOT / "data" / "processed"
EVAL = ("validation", "calibration")


def fit_ood(train: pd.DataFrame, Xtr: pd.DataFrame, cfg: dict[str, Any]) -> dict[str, Any]:
    rc, fl = cfg["phase8a"]["reliability"], feature_lists(cfg, "core")
    q = rc["range_quantiles"]
    num = [c for c in fl["numeric"] if c in train.columns]
    lo = train[num].quantile(q[0]); hi = train[num].quantile(q[1])
    st = {"numeric": num, "lo": lo, "hi": hi, "levels": {c: set(train[c].dropna().astype(str)) for c in fl["categorical"]},
          "inputs": num + fl["categorical"]}
    oor, miss = counts_for(train, st)
    st["oor_max"] = float(np.quantile(oor, rc["rule_quantile"]))
    st["miss_max"] = float(np.quantile(miss, rc["rule_quantile"]))
    iso = rc["isolation_forest"]
    rng = np.random.default_rng(cfg["seeds"]["global"])
    idx = rng.choice(len(Xtr), size=min(iso["train_sample"], len(Xtr)), replace=False)
    st["iforest"] = IsolationForest(n_estimators=iso["n_estimators"], max_samples=iso["max_samples"],
                                    random_state=cfg["seeds"]["global"], n_jobs=-1).fit(Xtr.iloc[idx].values)
    return st


def counts_for(df: pd.DataFrame, st: dict[str, Any]) -> tuple[np.ndarray, np.ndarray]:
    x = df[st["numeric"]]
    oor = ((x.lt(st["lo"]) | x.gt(st["hi"])) & x.notna()).sum(axis=1).values
    miss = df[st["inputs"]].isna().sum(axis=1).values
    return oor, miss


def rule_flags(df: pd.DataFrame, st: dict[str, Any]) -> pd.DataFrame:
    oor, miss = counts_for(df, st)
    unseen = np.zeros(len(df), bool)
    for c, lv in st["levels"].items():
        v = df[c]
        unseen |= (v.notna() & ~v.astype(str).isin(lv)).values
    return pd.DataFrame({"flag_out_of_range": oor > st["oor_max"], "flag_missing": miss > st["miss_max"],
                         "flag_unseen_category": unseen, "out_of_range_count": oor, "missing_count": miss}, index=df.index)


def threshold_for_rate(rule_any: np.ndarray, score: np.ndarray, target: float) -> float:
    """Largest isolation-forest threshold t with mean(rule | score < t) <= target (validation)."""
    if rule_any.mean() >= target:
        return -np.inf
    order = np.argsort(score)
    extra_needed = int(np.floor(target * len(score))) - int(rule_any.sum())
    added, t = 0, -np.inf
    for i in order:
        if not rule_any[i]:
            added += 1
            if added > extra_needed:
                break
        t = score[i]
    return float(np.nextafter(t, np.inf))


def group_row(y: np.ndarray, p: np.ndarray, z: float, min_d: int) -> dict[str, float]:
    d = int(y.sum())
    lo, hi = wilson(d, len(y), z)
    r = {"loans": len(y), "defaults": d, "default_rate": d / len(y) if len(y) else np.nan, "default_rate_lo": lo,
         "default_rate_hi": hi, "mean_pd": float(p.mean()) if len(p) else np.nan}
    if d >= min_d and d < len(y):
        a, alo, ahi = hanley_auc(y, p, z)
        r.update({"auc": a, "auc_lo": alo, "auc_hi": ahi, "ece": Scored(y, p, 10).metrics()["ece"], **slope_citl(y, p)})
    return r


def run() -> None:
    cfg = load_config()
    rc = cfg["phase8a"]["reliability"]
    z = norm.ppf(0.5 + cfg["splits"]["interval_level"] / 2)
    min_d = cfg["calibration"]["slope_min_defaults"]
    with log_stage("reliability:load"):
        pipe = joblib.load(MODELS / "preprocessing_core.joblib")
        train = make_features(load_raw(["train"], cfg, "core"), cfg)
        Xtr = transform(pipe, train, cfg, "core").astype(np.float32)
        ctx = load_context(cfg)
        X = {s: transform(pipe, ctx[s], cfg, "core").astype(np.float32) for s in EVAL}
        cp = pd.read_parquet(PROC / "predictions_phase7.parquet")
    with log_stage("reliability:ood"):
        st = fit_ood(train, Xtr, cfg)
        fl = {s: rule_flags(ctx[s], st) for s in EVAL}
        score = {s: st["iforest"].score_samples(X[s].values) for s in EVAL}
        rule_any_v = fl["validation"][["flag_out_of_range", "flag_missing", "flag_unseen_category"]].any(axis=1).values
        thr = threshold_for_rate(rule_any_v, score["validation"], rc["target_flag_rate"])
        tr_rules = rule_flags(train, st)
        tr_score = st["iforest"].score_samples(Xtr.values)
    summary, rel_rows, rows_out = [], [], []
    champ = "xgb_monotone"
    for s, frame in [("train", train)] + [(s, ctx[s]) for s in EVAL]:
        f = tr_rules if s == "train" else fl[s]
        sc = tr_score if s == "train" else score[s]
        f = f.assign(flag_anomaly=sc < thr)
        f["ood_flag"] = f[["flag_out_of_range", "flag_missing", "flag_unseen_category", "flag_anomaly"]].any(axis=1)
        summary.append({"split": s, "rows": len(f), **{c: float(f[c].mean()) for c in
                        ["flag_out_of_range", "flag_missing", "flag_unseen_category", "flag_anomaly", "ood_flag"]}})
        if s == "train":
            continue
        y = frame.default_12m.astype(int).values
        p = cp[(cp.model == champ) & (cp.split == s)].set_index("id").pd_cal.reindex(frame.id).values
        for comp in ["ood_flag", "flag_out_of_range", "flag_missing", "flag_unseen_category", "flag_anomaly"]:
            for val in (True, False):
                m = f[comp].values == val
                if m.sum() == 0:
                    continue
                rel_rows.append({"split": s, "threshold_set_on": "validation", "component": comp, "flagged": val,
                                 **group_row(y[m], p[m], z, min_d)})
        rows_out.append(pd.DataFrame({"id": frame.id.values, "split": s, "iforest_score": sc, **{c: f[c].values for c in f.columns}}))
    flags_summary = pd.DataFrame(summary)
    rel = pd.DataFrame(rel_rows)
    flags_summary.assign(iforest_threshold=thr, oor_count_max=st["oor_max"], missing_count_max=st["miss_max"]).to_csv(
        REPORTS / "ood_flags.csv", index=False)
    rel.to_csv(REPORTS / "reliability_by_flag.csv", index=False)
    pd.concat(rows_out).to_parquet(PROC / "ood_flags_rows.parquet", index=False)
    joblib.dump({k: v for k, v in st.items()} | {"iforest_threshold": thr}, MODELS / "ood_phase8a.joblib")

    # ---- PD interval with measured coverage ------------------------------------------------
    with log_stage("reliability:pd_interval"):
        pi = rc["pd_interval"]
        pc = cp[(cp.model == champ) & (cp.split == "calibration")]
        pv = cp[(cp.model == champ) & (cp.split == "validation")]
        edges = np.unique(np.quantile(pc.pd_cal, np.linspace(0, 1, pi["bins"] + 1)[1:-1]))
        zb = norm.ppf(0.5 + pi["nominal"] / 2)
        bc, bv = np.searchsorted(edges, pc.pd_cal, side="right"), np.searchsorted(edges, pv.pd_cal, side="right")
        prow = []
        for b in range(len(edges) + 1):
            yc, yv = pc.default_12m.values[bc == b], pv.default_12m.values[bv == b]
            lo, hi = wilson(int(yc.sum()), len(yc), zb)
            rv = yv.mean() if len(yv) else np.nan
            vlo, vhi = wilson(int(yv.sum()), len(yv), zb)
            prow.append({"bin": b, "pd_from": edges[b - 1] if b else 0.0, "pd_to": edges[b] if b < len(edges) else 1.0,
                         "calibration_loans": len(yc), "calibration_defaults": int(yc.sum()), "interval_lo": lo, "interval_hi": hi,
                         "validation_loans": len(yv), "validation_rate": rv, "covered": bool(lo <= rv <= hi),
                         "intervals_overlap": bool(vlo <= hi and lo <= vhi)})
        pdi = pd.DataFrame(prow)
        cov = float(pdi.covered.mean())
        cov_rows = float(np.average(pdi.covered, weights=pdi.validation_loans))
        publish = abs(cov - pi["nominal"]) <= pi["coverage_tolerance"]
        pdi.to_csv(T / "pd_interval_coverage.csv", index=False)

    # ---- subgroup performance (validation) ---------------------------------------------------
    with log_stage("reliability:subgroups"):
        v = ctx["validation"].copy()
        inc_edges = np.quantile(train.annual_inc.dropna(), np.linspace(0, 1, rc["income_bands"] + 1)[1:-1])
        v["income_band"] = pd.Series(np.searchsorted(inc_edges, v.annual_inc.fillna(-1), side="right") + 1).map(
            lambda b: f"Q{b}").values
        v.loc[v.annual_inc.isna(), "income_band"] = "missing"
        bands = pd.read_csv(REPORTS / "bands.csv")
        sub = []
        for model in rc["subgroup_models"]:
            p = cp[(cp.model == model) & (cp.split == "validation")].set_index("id").pd_cal.reindex(v.id).values
            b = bands[bands.model == model].set_index("band")
            v["band"] = np.where(p > b.loc["High", "pd_from"], "High", np.where(p > b.loc["Medium", "pd_from"], "Medium", "Low"))
            y = v.default_12m.astype(int).values
            for dim in ["band", "vintage", "term_stratum", "census_region", "income_band"]:
                for k in sorted(v[dim].unique()):
                    m = (v[dim] == k).values
                    sub.append({"model": model, "dimension": dim, "group": k, **group_row(y[m], p[m], z, min_d)})
        subdf = pd.DataFrame(sub)
        subdf.to_csv(REPORTS / "subgroup_metrics.csv", index=False)
    write_json(T / "reliability_summary.json", {
        "iforest_threshold": thr, "target_flag_rate": rc["target_flag_rate"], "oor_count_max": st["oor_max"],
        "missing_count_max": st["miss_max"], "pd_interval_bins": len(edges) + 1, "pd_interval_nominal": pi["nominal"],
        "pd_interval_coverage_bins": cov, "pd_interval_coverage_rows": cov_rows, "pd_interval_published": bool(publish),
        "pd_interval_validation_bins_overlap_share": float(pdi.intervals_overlap.mean())})
    print(flags_summary.round(4).to_string(index=False))
    print(rel[rel.component == "ood_flag"][["split", "flagged", "loans", "defaults", "default_rate", "default_rate_lo",
                                             "default_rate_hi", "mean_pd", "auc", "auc_lo", "auc_hi", "cal_slope"]].round(4).to_string(index=False))
    print(rel[rel.flagged & (rel.component != "ood_flag")][["split", "component", "loans", "defaults", "default_rate", "mean_pd"]].round(4).to_string(index=False))
    print(f"PD interval coverage: bins {cov:.3f}, rows {cov_rows:.3f}, nominal {pi['nominal']}, publish={publish}")
    s2 = subdf[subdf.model == champ]
    print(s2[["dimension", "group", "loans", "defaults", "default_rate", "mean_pd", "auc", "auc_lo", "auc_hi", "cal_slope"]].round(4).to_string(index=False))


if __name__ == "__main__":
    run()
