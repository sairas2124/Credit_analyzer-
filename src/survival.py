"""Phase 8A: time to default, with prepayment as a competing event (cause-specific hazards).

Time = months from issue. Events (train split, followed to the 2019-03 snapshot):
  default    : default statuses, at the Phase 1 default month (last payment + 4, capped at snapshot)
  prepayment : 'Fully Paid' with last payment at least `prepay_months_before_maturity` before maturity
  censored   : paid at maturity (at last payment) or still open at the snapshot
Models (fitted on train; cause-specific: one hazard model for default, one for prepayment):
  * Cox proportional hazards on the Phase 5 scorecard's selected WoE features (statsmodels PHReg,
    Breslow ties, on a train sample), with a Schoenfeld-residual test of proportional hazards
  * gradient-boosted Cox (XGBoost survival:cox) on the Phase 4 inputs
  * random survival forest: NOT RUN. Its Python implementation (scikit-survival) would downgrade
    scikit-learn and pandas, changing every earlier result.
Monthly baseline hazards by Breslow; cumulative incidence of default
    CIF(t) = sum_{u<=t} S(u-1) h_default(u),  S = prod (1 - h_default - h_prepay)
Compared with the champion classifier (12 months; 24 months via constant hazard 1 - (1 - PD)^2) on
validation at 12 and 24 months. Validation loans have >= 24 months of follow-up, so no loan is
censored before 24 months and the censoring weights are all 1 (checked in code).
"""
from __future__ import annotations

from typing import Any

import duckdb
import numpy as np
import pandas as pd
import xgboost as xgb
from scipy.stats import norm, t as tdist
from statsmodels.duration.hazard_regression import PHReg

from src.calibrate import slope_citl
from src.data_loader import interim_path
from src.evaluate import Scored, bootstrap_counts
from src.feature_engineering import feature_lists, load_raw, make_features
from src.preprocessing import MODELS, transform
from src.scorecard import Scorecard
from src.splits import SPLITS_PARQUET
from src.target import TARGET_PARQUET, ym_index
from src.tune_xgb import dmatrix
from src.utils import REPORTS, ROOT, load_config, log_stage, write_json

import joblib

T, F = REPORTS / "tables", REPORTS / "figures"
PROC = ROOT / "data" / "processed"
DEFAULT_STATUSES = ("Charged Off", "Default", "Late (31-120 days)")


def event_table(cfg: dict[str, Any], splits: list[str]) -> pd.DataFrame:
    raw = interim_path(cfg, "hf_lc_accepted")
    d = duckdb.sql(f"""SELECT t.id, s.split_oot, t.loan_status, t.term_months, t.issue_month_idx, t.default_month_idx,
                              t.default_12m, r.last_pymnt_d
                       FROM '{TARGET_PARQUET}' t JOIN '{SPLITS_PARQUET}' s USING (id)
                       JOIN '{raw}' r ON TRY_CAST(r.id AS BIGINT) = t.id
                       WHERE s.split_oot IN ({", ".join(repr(x) for x in splits)})""").df()
    lp = pd.to_datetime(d.last_pymnt_d, format="%b-%Y", errors="coerce")
    lp_idx = lp.dt.year * 12 + lp.dt.month - 1
    snap = ym_index(cfg["target"]["snapshot_month"])
    before = cfg["phase8a"]["survival"]["prepay_months_before_maturity"]
    is_def = d.loan_status.isin(DEFAULT_STATUSES).values
    is_paid = (d.loan_status == "Fully Paid").values
    prepay = is_paid & (lp_idx <= d.issue_month_idx + d.term_months - before).fillna(False).values
    t = np.where(is_def, d.default_month_idx - d.issue_month_idx,
                 np.where(is_paid, lp_idx - d.issue_month_idx, snap - d.issue_month_idx))
    d["time"] = np.maximum(1, np.nan_to_num(t, nan=1)).astype(int)
    d["event"] = np.where(is_def, 1, np.where(prepay, 2, 0))
    assert d.default_month_idx[is_def].notna().all()
    return d.sort_values("id").reset_index(drop=True)


def breslow(time: np.ndarray, status: np.ndarray, eta: np.ndarray, tmax: int) -> np.ndarray:
    """Monthly baseline hazard increments dH0(1..tmax)."""
    r = np.exp(eta - eta.max())
    at_risk = np.cumsum(np.bincount(time, weights=r, minlength=tmax + 2)[::-1])[::-1]
    d = np.bincount(time[status == 1], minlength=tmax + 2)
    dh = d[1:tmax + 1] / np.maximum(at_risk[1:tmax + 1], 1e-300)
    return dh * np.exp(-eta.max())


def cif_default(eta_d: np.ndarray, eta_p: np.ndarray, dh_d: np.ndarray, dh_p: np.ndarray, horizons: list[int]) -> dict[int, np.ndarray]:
    S = np.ones(len(eta_d))
    cif = np.zeros(len(eta_d))
    out = {}
    ed, ep = np.exp(eta_d), np.exp(eta_p)
    for m in range(1, max(horizons) + 1):
        hd = 1 - np.exp(-dh_d[m - 1] * ed)
        hp = 1 - np.exp(-dh_p[m - 1] * ep)
        cif += S * hd
        S *= np.clip(1 - hd - hp, 0, 1)
        if m in horizons:
            out[m] = cif.copy()
    return out


def ph_test(res, time: np.ndarray, status: np.ndarray, names: list[str], alpha: float) -> pd.DataFrame:
    """Correlation of Schoenfeld residuals with event time (Grambsch-Therneau style, unscaled)."""
    sr = np.asarray(res.schoenfeld_residuals)
    ev = status == 1
    rows = []
    rank_t = pd.Series(time[ev]).rank().values
    for j, n in enumerate(names):
        x = sr[ev, j]
        ok = np.isfinite(x)
        r = np.corrcoef(x[ok], rank_t[ok])[0, 1]
        k = ok.sum()
        tt = r * np.sqrt((k - 2) / max(1 - r * r, 1e-12))
        p = 2 * tdist.sf(abs(tt), k - 2)
        rows.append({"covariate": n, "rho_with_time_rank": r, "events": int(k), "p_value": p, "violates_ph": bool(p < alpha)})
    return pd.DataFrame(rows)


def run() -> None:
    cfg = load_config()
    sv, seed = cfg["phase8a"]["survival"], cfg["seeds"]["global"]
    H = sv["horizons"]
    tmax = 120
    with log_stage("survival:load"):
        ev = event_table(cfg, ["train", "validation"])
        fr = {s: make_features(load_raw([s], cfg, "core"), cfg) for s in ("train", "validation")}
        for s in fr:
            e = ev[ev.split_oot == s].set_index("id")
            assert (e.index.values == fr[s].id.values).all()
            fr[s] = fr[s].assign(time=e.time.values, event=e.event.values)
    tr, va = fr["train"], fr["validation"]
    summary = {"train_loans": len(tr), "train_defaults": int((tr.event == 1).sum()), "train_prepayments": int((tr.event == 2).sum()),
               "train_censored": int((tr.event == 0).sum()), "validation_loans": len(va)}
    # censoring before the horizons on validation (must be none for weights = 1)
    cens_before = {h: int(((va.event == 0) & (va.time < h)).sum()) for h in H}
    summary["validation_censored_before_horizon"] = cens_before
    assert all(v == 0 for v in cens_before.values()), cens_before
    y_by = {h: ((va.event == 1) & (va.time <= h)).astype(int).values for h in H}
    assert (y_by[12] == va.default_12m.astype(int).values).all(), "12-month survival outcome must equal the PD target"

    # ---- Cox PH on scorecard WoE features ---------------------------------------------------
    fl = feature_lists(cfg, "core")
    with log_stage("survival:cox"):
        sc = Scorecard(cfg, fl["numeric"], fl["categorical"]).fit(tr, tr.default_12m)
        Wtr, Wva = sc.woe_matrix(tr), sc.woe_matrix(va)
        rng = np.random.default_rng(seed)
        idx = np.sort(rng.choice(len(tr), size=min(sv["cox_sample"], len(tr)), replace=False))
        cox, eta_tr, eta_va, ph = {}, {}, {}, []
        for cause, code in (("default", 1), ("prepayment", 2)):
            st = (tr.event.values == code).astype(int)
            res = PHReg(tr.time.values[idx], Wtr.values[idx], status=st[idx], ties="breslow").fit()
            cox[cause] = res
            b = np.asarray(res.params)
            eta_tr[cause], eta_va[cause] = Wtr.values @ b, Wva.values @ b
            if cause == "default":
                ph.append(ph_test(res, tr.time.values[idx], st[idx], list(Wtr.columns), sv["ph_test_alpha"]).assign(cause=cause))
        dh = {c: breslow(tr.time.values, (tr.event.values == k).astype(int), eta_tr[c], tmax)
              for c, k in (("default", 1), ("prepayment", 2))}
        cif_cox = cif_default(eta_va["default"], eta_va["prepayment"], dh["default"], dh["prepayment"], H)
        coefs = pd.DataFrame({"covariate": Wtr.columns, "coef_default": np.asarray(cox["default"].params),
                              "se_default": np.asarray(cox["default"].bse), "coef_prepayment": np.asarray(cox["prepayment"].params)})

    # ---- gradient-boosted Cox (XGBoost) -----------------------------------------------------------
    with log_stage("survival:xgb_cox"):
        pipe = joblib.load(MODELS / "preprocessing_core.joblib")
        Xtr = transform(pipe, tr, cfg, "core").astype(np.float32)
        Xva = transform(pipe, va, cfg, "core").astype(np.float32)
        p = dict(sv["xgb_cox"])
        n_round = p.pop("num_boost_round")
        p.update({"objective": "survival:cox", "tree_method": "hist", "seed": seed, "verbosity": 0, "nthread": -1})
        eta_xtr, eta_xva = {}, {}
        for cause, code in (("default", 1), ("prepayment", 2)):
            lab = np.where(tr.event.values == code, tr.time.values, -tr.time.values).astype(float)
            b = xgb.train(p, dmatrix(Xtr, lab), num_boost_round=n_round)
            eta_xtr[cause] = b.predict(dmatrix(Xtr, lab), output_margin=True)
            eta_xva[cause] = b.predict(dmatrix(Xva, np.zeros(len(Xva))), output_margin=True)
        dhx = {c: breslow(tr.time.values, (tr.event.values == k).astype(int), eta_xtr[c], tmax)
               for c, k in (("default", 1), ("prepayment", 2))}
        cif_xgb = cif_default(eta_xva["default"], eta_xva["prepayment"], dhx["default"], dhx["prepayment"], H)

    # ---- compare with the classifier on validation --------------------------------------------
    with log_stage("survival:compare"):
        cp = pd.read_parquet(PROC / "predictions_phase7.parquet")
        pd12 = cp[(cp.model == "xgb_monotone") & (cp.split == "validation")].set_index("id").pd_cal.reindex(va.id).values
        preds = {"classifier_xgb_monotone": {h: 1 - (1 - pd12) ** (h / 12) for h in H},
                 "cox_scorecard_features": cif_cox, "xgb_cox": cif_xgb}
        counts = bootstrap_counts(len(va), cfg["evaluation"]["bootstrap_resamples"], seed)
        a = (1 - cfg["splits"]["interval_level"]) / 2
        rows = []
        for h in H:
            y = y_by[h]
            ref = Scored(y, preds["classifier_xgb_monotone"][h], 10)
            for name, pr in preds.items():
                s = Scored(y, pr[h], 10)
                m = s.metrics()
                d = np.array([s.metrics(w)["auc"] - ref.metrics(w)["auc"] for w in counts])
                rows.append({"horizon_months": h, "model": name, "loans": len(y), "defaults_by_horizon": int(y.sum()),
                             "censoring_weights": "all 1 (no censoring before horizon)",
                             "auc": m["auc"], "brier": m["brier"], "ece": m["ece"], "mean_pred": m["mean_pd"],
                             "observed": m["observed_rate"], **slope_citl(y, np.clip(pr[h], 1e-6, 1 - 1e-6)),
                             "auc_minus_classifier": m["auc"] - ref.metrics()["auc"],
                             "auc_minus_classifier_lo": float(np.quantile(d, a)), "auc_minus_classifier_hi": float(np.quantile(d, 1 - a))})
        tdm = pd.DataFrame(rows)
        tdm.to_csv(REPORTS / "time_dependent_metrics.csv", index=False)
    phdf = pd.concat(ph)
    phdf.to_csv(T / "cox_ph_test.csv", index=False)
    coefs.to_csv(T / "cox_coefficients.csv", index=False)
    sm = pd.DataFrame([
        {"model": "cox_scorecard_features", "cause": c, "fit_rows": len(idx), "events": int((tr.event.values[idx] == k).sum()),
         "covariates": Wtr.shape[1], "log_likelihood": float(cox[c].llf),
         "ph_violations": int(phdf.violates_ph.sum()) if c == "default" else None}
        for c, k in (("default", 1), ("prepayment", 2))] + [
        {"model": "xgb_cox", "cause": c, "fit_rows": len(tr), "events": int((tr.event.values == k).sum()), "covariates": Xtr.shape[1]}
        for c, k in (("default", 1), ("prepayment", 2))] + [
        {"model": "random_survival_forest", "cause": "default", "status": "not run: scikit-survival would downgrade scikit-learn 1.10->1.9.1 and pandas 3.1->2.3"}])
    sm.to_csv(REPORTS / "survival_metrics.csv", index=False)
    write_json(T / "survival_summary.json", summary)
    print(summary)
    print(phdf.round(4).to_string(index=False))
    print(tdm[["horizon_months", "model", "defaults_by_horizon", "auc", "auc_minus_classifier", "auc_minus_classifier_lo",
               "auc_minus_classifier_hi", "brier", "ece", "mean_pred", "observed", "cal_slope"]].round(4).to_string(index=False))


if __name__ == "__main__":
    run()
