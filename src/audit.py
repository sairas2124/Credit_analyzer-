"""Phase 9 (after the single test opening): fairness audit, stress tests, counterfactuals, reliability on
test, survival comparison at 12 months, and a description-only transfer check.

Test labels come ONLY from data/processed/test_predictions.parquet. Test features are re-read from
the raw file with the label column overwritten (-1) on load, so no raw label reaches this code.
Every model, calibrator, threshold and setting is frozen (Phases 5-8A, configs phase9 block).
"""
from __future__ import annotations

import json
from itertools import product
from typing import Any

import duckdb
import joblib
import numpy as np
import pandas as pd
import xgboost as xgb
from scipy.stats import norm
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import roc_auc_score
from statsmodels.duration.hazard_regression import PHReg

from src.backtest import hanley_auc
from src.calibrate import slope_citl
from src.cutoff import break_even, policy_decisions
from src.data_loader import interim_path
from src.evaluate import Scored, bootstrap_counts
from src.feature_engineering import feature_lists, load_raw, make_features
from src.preprocessing import MODELS, transform
from src.reliability import rule_flags
from src.scorecard import Scorecard
from src.splits import wilson
from src.survival import breslow, cif_default, event_table
from src.tune_xgb import dmatrix, load_booster
from src.utils import REPORTS, ROOT, load_config, log_stage, log_test_access, write_json

T = REPORTS / "tables"
PROC = ROOT / "data" / "processed"
ACTIONABLE = ["loan_amnt", "term", "revol_bal", "dti"]


class Champion:
    """Frozen champion: Phase 4 pipeline -> saved booster -> Phase 7 calibrator."""

    def __init__(self, cfg: dict[str, Any]) -> None:
        self.cfg = cfg
        self.pipe = joblib.load(MODELS / "preprocessing_core.joblib")
        self.b = load_booster(MODELS / f"{cfg['phase9']['champion']}_core_seed{cfg['seeds']['final_model_seeds'][0]}.ubj")
        self.cal = joblib.load(MODELS / "calibrators_phase7.joblib")["calibrators"][cfg["phase9"]["champion"]]
        assert self.cal.stratum is None

    def features(self, raw: pd.DataFrame) -> pd.DataFrame:
        return make_features(raw, self.cfg)

    def pd(self, feats: pd.DataFrame) -> np.ndarray:
        X = transform(self.pipe, feats, self.cfg, "core").astype(np.float32)
        p, _ = self.cal.predict(self.b.predict(dmatrix(X, np.zeros(len(X)))))
        return p


def masked_test_raw(cfg: dict[str, Any]) -> pd.DataFrame:
    r = load_raw(["test"], cfg, "core", allow_test=True)
    r["default_12m"] = -1                           # label masked on load
    return r.sort_values("id").reset_index(drop=True)


def income_band(inc: pd.Series, edges: np.ndarray) -> np.ndarray:
    b = pd.Series(np.searchsorted(edges, inc.fillna(-1), side="right") + 1).map(lambda k: f"Q{k}").values
    return np.where(inc.isna(), "missing", b)


# ------------------------------------------------------------------ fairness
def fairness(pred: pd.DataFrame, groups: pd.DataFrame, cfg: dict[str, Any], be: float, m_safety: float, z: float) -> pd.DataFrame:
    fc = cfg["phase9"]["fairness"]
    rows = []
    for model in (cfg["phase9"]["champion"], cfg["phase9"]["challenger"], cfg["phase9"]["benchmark"]):
        g = pred[pred.model == model].sort_values("id").reset_index(drop=True)
        y, p = g.default_12m.values, g.pd_cal.values
        approve_cut = p <= be
        pol = policy_decisions(p, g.affordability_status.values, be, m_safety)
        for dim in fc["groups"]:
            for k in sorted(groups[dim].unique()):
                mk = (groups[dim] == k).values
                if mk.sum() < 100:
                    continue
                ya, n_app = y[mk & approve_cut], int((mk & approve_cut).sum())
                br, brlo, brhi = (ya.mean(), *wilson(int(ya.sum()), n_app, z)) if n_app else (np.nan, np.nan, np.nan)
                d = int(y[mk].sum())
                ob, oblo, obhi = y[mk].mean(), *wilson(d, int(mk.sum()), z)
                rows.append({"model": model, "dimension": dim, "group": k, "protected_attribute": False,
                             "loans": int(mk.sum()), "defaults": d,
                             "approval_rate_cutoff": float(approve_cut[mk].mean()),
                             "default_rate_approved": br, "default_rate_approved_lo": brlo, "default_rate_approved_hi": brhi,
                             "recall_of_defaults": float((~approve_cut[mk] & (y[mk] == 1)).sum() / d) if d else np.nan,
                             "observed_rate": ob, "mean_pd": float(p[mk].mean()),
                             "calibration_gap_pp": 100 * (ob - p[mk].mean()),
                             "calibration_gap_pp_lo": 100 * (oblo - p[mk].mean()), "calibration_gap_pp_hi": 100 * (obhi - p[mk].mean()),
                             "policy_approve_rate": float((pol[mk] == "approve").mean()),
                             "policy_refer_rate": float((pol[mk] == "refer").mean()),
                             "policy_decline_rate": float((pol[mk] == "decline").mean())})
    f = pd.DataFrame(rows)
    key = ["model", "dimension"]
    f["approval_ratio_to_highest"] = f.approval_rate_cutoff / f.groupby(key).approval_rate_cutoff.transform("max")
    f["policy_approve_ratio_to_highest"] = f.policy_approve_rate / f.groupby(key).policy_approve_rate.transform("max")
    f["approval_ratio_tolerance"] = fc["approval_ratio_min"]
    f["calibration_gap_tolerance_pp"] = fc["calibration_gap_pp_max"]
    f["approval_ratio_flag"] = f.approval_ratio_to_highest < fc["approval_ratio_min"]
    # a calibration flag only when the whole interval lies outside the tolerance
    f["calibration_gap_flag"] = (f.calibration_gap_pp_lo > fc["calibration_gap_pp_max"]) | (f.calibration_gap_pp_hi < -fc["calibration_gap_pp_max"])
    return f


def proxy_test(tr_feats: pd.DataFrame, tr_region: np.ndarray, te_feats: pd.DataFrame, te_region: np.ndarray,
               ch: Champion, cfg: dict[str, Any]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Can the model's inputs predict census region (a geographic proxy kept out of the model)?"""
    fl = feature_lists(cfg, "core")
    seed = cfg["seeds"]["global"]
    rng = np.random.default_rng(seed)
    i = rng.choice(len(tr_feats), size=min(200000, len(tr_feats)), replace=False)
    Xtr = transform(ch.pipe, tr_feats.iloc[i], cfg, "core").astype(np.float32)
    j = rng.choice(len(te_feats), size=min(50000, len(te_feats)), replace=False)
    Xte = transform(ch.pipe, te_feats.iloc[j], cfg, "core").astype(np.float32)
    ytr, yte = tr_region[i], te_region[j]
    keep_tr, keep_te = ytr != "unknown", yte != "unknown"
    clf = HistGradientBoostingClassifier(max_iter=200, learning_rate=0.1, max_leaf_nodes=31, random_state=seed)
    clf.fit(Xtr[keep_tr], ytr[keep_tr])
    Xte, yte = Xte[keep_te], yte[keep_te]
    P = clf.predict_proba(Xte)
    classes = list(clf.classes_)
    res = [{"target": "census_region", "class": c, "test_rows": int(len(yte)), "class_share": float((yte == c).mean()),
            "auc_one_vs_rest": roc_auc_score(yte == c, P[:, k])} for k, c in enumerate(classes)]
    macro = float(np.mean([r["auc_one_vs_rest"] for r in res]))
    res.append({"target": "census_region", "class": "macro_average", "test_rows": int(len(yte)), "auc_one_vs_rest": macro})
    inputs = fl["numeric"] + fl["categorical"]
    owner = [next((f for f in inputs if c == f or c == f"missingindicator_{f}" or c.startswith(f + "_")), None) for c in Xte.columns]
    drv = []
    for f in inputs:
        cols = [c for c, o in zip(Xte.columns, owner) if o == f]
        Xp = Xte.copy()
        Xp[cols] = Xte[cols].values[rng.permutation(len(Xp))]
        Pp = clf.predict_proba(Xp)
        drv.append({"feature": f, "macro_auc_drop": macro - float(np.mean([roc_auc_score(yte == c, Pp[:, k]) for k, c in enumerate(classes)]))})
    return pd.DataFrame(res), pd.DataFrame(drv).sort_values("macro_auc_drop", ascending=False)


# ------------------------------------------------------------------ stress tests
def stress(raw: pd.DataFrame, ch: Champion, cfg: dict[str, Any]) -> pd.DataFrame:
    p9 = cfg["phase9"]
    rng = np.random.default_rng(cfg["seeds"]["global"])
    s = raw.iloc[np.sort(rng.choice(len(raw), size=p9["stress_sample"], replace=False))].reset_index(drop=True)
    base = ch.pd(ch.features(s))
    scen = []
    for pct in p9["stress_shocks"]["income_pct"]:
        f = 1 + pct / 100
        scen.append((f"income_{pct}pct_dti_linked", "+", lambda d, f=f: d.assign(annual_inc=d.annual_inc * f, dti=d.dti / f),
                     "annual income x%.2f; dti rises as debt payments / lower income" % f))
        scen.append((f"income_{pct}pct_only", "+", lambda d, f=f: d.assign(annual_inc=d.annual_inc * f), "annual income only (dti held)"))
    for pts in p9["stress_shocks"]["dti_points"]:
        scen.append((f"dti_plus_{pts}pts", "+", lambda d, pts=pts: d.assign(dti=d.dti + pts), f"debt-to-income + {pts} points"))
    for pct in p9["stress_shocks"]["loan_amount_pct"]:
        scen.append((f"loan_amount_plus_{pct}pct", "+", lambda d, pct=pct: d.assign(loan_amnt=d.loan_amnt * (1 + pct / 100)),
                     "loan amount; loan-to-income and monthly principal-to-income update with it"))
    for col in p9["stress_missing_features"]:
        scen.append((f"missing_{col}", "none", lambda d, col=col: d.assign(**{col: pd.Series([None] * len(d), dtype=d[col].dtype)}),
                     f"{col} set to missing (pipeline imputation path)"))
    rows = []
    for name, exp, fn, desc in scen:
        p = ch.pd(ch.features(fn(s.copy())))
        d = p - base
        up, down = float((d > 1e-12).mean()), float((d < -1e-12).mean())
        sensible = None if exp == "none" else bool(d.mean() > 0 and up >= down)
        rows.append({"scenario": name, "description": desc, "applicants": len(s), "expected_direction": exp,
                     "mean_pd_base": float(base.mean()), "mean_pd_shocked": float(p.mean()),
                     "mean_change_pp": 100 * float(d.mean()), "median_change_pp": 100 * float(np.median(d)),
                     "p05_change_pp": 100 * float(np.quantile(d, 0.05)), "p95_change_pp": 100 * float(np.quantile(d, 0.95)),
                     "share_up": up, "share_down": down, "share_unchanged": 1 - up - down,
                     "direction_sensible": sensible, "label": "sensitivity of the model, not a forecast"})
    return pd.DataFrame(rows)


# ------------------------------------------------------------------ counterfactuals
def counterfactuals(raw: pd.DataFrame, lab: pd.DataFrame, groups: pd.DataFrame, ch: Champion, cfg: dict[str, Any],
                    be: float, m_safety: float) -> tuple[pd.DataFrame, pd.DataFrame]:
    p9 = cfg["phase9"]
    target = be / (1 + m_safety)
    st = joblib.load(MODELS / "ood_phase8a.joblib")
    dec = policy_decisions(lab.pd_cal.values, lab.affordability_status.values, be, m_safety)
    elig = np.where((dec != "approve") & (lab.pd_cal.values > target))[0]
    rng = np.random.default_rng(cfg["seeds"]["global"])
    pick = np.sort(rng.choice(elig, size=min(p9["counterfactual_sample"], len(elig)), replace=False))
    s = raw.iloc[pick].reset_index(drop=True)
    grid = []
    for r, t36, q, d in product([0, .1, .2, .3, .4, .5], [False, True], [0, .25, .5, .75, 1.0], [0, 2, 5, 10]):
        n = (r > 0) + t36 + (q > 0) + (d > 0)
        if 0 < n <= p9["counterfactual_max_features"]:
            grid.append((r, t36, q, d, n, r / .1 + t36 + q / .25 + {0: 0, 2: 1, 5: 2, 10: 3}[d]))
    G = pd.DataFrame(grid, columns=["loan_cut", "to_36m", "revol_paydown", "dti_cut", "n_changed", "cost"])
    big = s.loc[s.index.repeat(len(G))].reset_index(drop=True)
    gg = pd.concat([G] * len(s), ignore_index=True)
    big["applicant"] = np.repeat(np.arange(len(s)), len(G))
    is60 = big.term.str.contains("60").values
    new_amt = (big.loan_amnt * (1 - gg.loan_cut)).clip(lower=1000)
    paid = big.revol_bal.fillna(0) * gg.revol_paydown
    big = big.assign(loan_amnt=new_amt,
                     term=np.where(gg.to_36m & is60, " 36 months", big.term),
                     revol_bal=big.revol_bal - paid,
                     revol_util=big.revol_util * (1 - gg.revol_paydown),
                     bc_util=big.bc_util * (1 - gg.revol_paydown),
                     total_bal_ex_mort=big.total_bal_ex_mort - paid,
                     dti=(big.dti - gg.dti_cut).clip(lower=0))
    valid_change = ~(gg.to_36m & ~is60) & ~((gg.loan_cut > 0) & (new_amt >= s.loan_amnt.values[big.applicant] - 1e-9))
    feats = ch.features(big)
    p = ch.pd(feats)
    flags = rule_flags(feats, st)
    gg = gg.assign(applicant=big.applicant.values, pd_new=p, plausible=~flags.flag_out_of_range.values & ~flags.flag_unseen_category.values,
                   meaningful=valid_change.values)
    ok = gg[(gg.pd_new <= target) & gg.plausible & gg.meaningful]
    best = ok.sort_values(["applicant", "cost", "pd_new"]).groupby("applicant").head(1).set_index("applicant")
    any_meet = gg[(gg.pd_new <= target) & gg.meaningful].groupby("applicant").size()
    out = []
    for a in range(len(s)):
        i = pick[a]
        row = {"id": lab.id.iat[i], "decision": dec[i], "pd": lab.pd_cal.iat[i], "target_pd": target,
               "census_region": groups.census_region.iat[i], "income_band": groups.income_band.iat[i],
               "feasible": a in best.index, "met_target_only_outside_training_range": a not in best.index and a in any_meet.index}
        if a in best.index:
            b = best.loc[a]
            parts = []
            if b.loan_cut > 0: parts.append(f"a loan amount about {int(b.loan_cut * 100)}% lower")
            if b.to_36m: parts.append("a 36-month instead of 60-month term")
            if b.revol_paydown > 0: parts.append(f"revolving balances about {int(b.revol_paydown * 100)}% lower")
            if b.dti_cut > 0: parts.append(f"debt-to-income about {int(b.dti_cut)} points lower")
            row.update({"loan_cut": b.loan_cut, "to_36m": bool(b.to_36m), "revol_paydown": b.revol_paydown, "dti_cut": b.dti_cut,
                        "n_changed": int(b.n_changed), "cost": b.cost, "pd_after": b.pd_new,
                        "text": "A change like this would lower the model's estimate: " + "; ".join(parts)
                                + ". This is not a promise of approval, and changing one thing in real life may not have this effect."})
        out.append(row)
    cf = pd.DataFrame(out)
    summ = [{"group_dimension": "all", "group": "all", "applicants": len(cf), "validity": cf.feasible.mean(),
             "mean_features_changed": cf.n_changed.mean(), "met_only_outside_range": cf.met_target_only_outside_training_range.mean(),
             "eligible_declined_or_referred_pd_above_target": int(len(elig)),
             "declined_or_referred_pd_at_or_below_target": int(((dec != "approve") & (lab.pd_cal.values <= target)).sum())}]
    for dim in ("census_region", "income_band", "decision"):
        for k, g in cf.groupby(dim):
            summ.append({"group_dimension": dim, "group": k, "applicants": len(g), "validity": g.feasible.mean(),
                         "mean_features_changed": g.n_changed.mean(), "met_only_outside_range": g.met_target_only_outside_training_range.mean()})
    return cf, pd.DataFrame(summ)


# ------------------------------------------------------------------ survival at 12 months on test
def survival_test(cfg: dict[str, Any], tr: pd.DataFrame, te_feats: pd.DataFrame, y: np.ndarray, pd12: np.ndarray, pipe) -> pd.DataFrame:
    sv, seed = cfg["phase8a"]["survival"], cfg["seeds"]["global"]
    ev = event_table(cfg, ["train"]).set_index("id").reindex(tr.id)
    time, event = ev.time.values, ev.event.values
    fl = feature_lists(cfg, "core")
    sc = Scorecard(cfg, fl["numeric"], fl["categorical"]).fit(tr, tr.default_12m)
    Wtr, Wte = sc.woe_matrix(tr).values, sc.woe_matrix(te_feats).values
    idx = np.sort(np.random.default_rng(seed).choice(len(tr), size=min(sv["cox_sample"], len(tr)), replace=False))
    preds = {"classifier_xgb_monotone": pd12}
    eta_tr, eta_te = {}, {}
    for cause, code in (("default", 1), ("prepayment", 2)):
        b = np.asarray(PHReg(time[idx], Wtr[idx], status=(event[idx] == code).astype(int), ties="breslow").fit().params)
        eta_tr[cause], eta_te[cause] = Wtr @ b, Wte @ b
    dh = {c: breslow(time, (event == k).astype(int), eta_tr[c], 120) for c, k in (("default", 1), ("prepayment", 2))}
    preds["cox_scorecard_features"] = cif_default(eta_te["default"], eta_te["prepayment"], dh["default"], dh["prepayment"], [12])[12]
    Xtr = transform(pipe, tr, cfg, "core").astype(np.float32)
    Xte = transform(pipe, te_feats, cfg, "core").astype(np.float32)
    p = dict(sv["xgb_cox"]); n_round = p.pop("num_boost_round")
    p.update({"objective": "survival:cox", "tree_method": "hist", "seed": seed, "verbosity": 0, "nthread": -1})
    for cause, code in (("default", 1), ("prepayment", 2)):
        lab = np.where(event == code, time, -time).astype(float)
        bst = xgb.train(p, dmatrix(Xtr, lab), num_boost_round=n_round)
        eta_tr[cause] = bst.predict(dmatrix(Xtr, lab), output_margin=True)
        eta_te[cause] = bst.predict(dmatrix(Xte, np.zeros(len(Xte))), output_margin=True)
    dh = {c: breslow(time, (event == k).astype(int), eta_tr[c], 120) for c, k in (("default", 1), ("prepayment", 2))}
    preds["xgb_cox"] = cif_default(eta_te["default"], eta_te["prepayment"], dh["default"], dh["prepayment"], [12])[12]
    counts = bootstrap_counts(len(y), cfg["evaluation"]["bootstrap_resamples"], seed)
    a = (1 - cfg["splits"]["interval_level"]) / 2
    ref = Scored(y, pd12, 10)
    rb = np.array([ref.metrics(w)["auc"] for w in counts])
    rows = []
    for name, pr in preds.items():
        s = Scored(y, pr, 10); m = s.metrics()
        d = np.array([s.metrics(w)["auc"] for w in counts]) - rb
        rows.append({"horizon_months": 12, "model": name, "loans": len(y), "defaults": int(y.sum()),
                     "censoring_weights": "all 1 (12-month outcome observed for every test loan)",
                     "auc": m["auc"], "brier": m["brier"], "ece": m["ece"], "mean_pred": m["mean_pd"], "observed": m["observed_rate"],
                     **slope_citl(y, np.clip(pr, 1e-6, 1 - 1e-6)), "auc_minus_classifier": m["auc"] - ref.metrics()["auc"],
                     "auc_minus_classifier_lo": float(np.quantile(d, a)), "auc_minus_classifier_hi": float(np.quantile(d, 1 - a))})
    return pd.DataFrame(rows)


def run() -> None:
    cfg = load_config()
    p9 = cfg["phase9"]
    champ = p9["champion"]
    z = norm.ppf(0.5 + cfg["splits"]["interval_level"] / 2)
    lgd = json.loads((T / "economics.json").read_text())["lgd_estimated"]
    be = break_even(cfg["economics"]["margin"]["value"], lgd)
    m_safety = cfg["economics"]["margin_of_safety"]["value"]
    log_test_access(9, "phase9_analysis", "test features re-read with label masked; labels from test_predictions.parquet; fairness, stress, counterfactuals, reliability, survival-12m, transfer")
    with log_stage("audit:load"):
        ch = Champion(cfg)
        pred = pd.read_parquet(PROC / "test_predictions.parquet")
        lab = pred[pred.model == champ].sort_values("id").reset_index(drop=True)
        raw = masked_test_raw(cfg)
        assert (raw.id.values == lab.id.values).all()
        te = ch.features(raw)
        p_check = ch.pd(te)
        assert np.max(np.abs(p_check - lab.pd_cal.values)) < 1e-9, "frozen champion must reproduce the saved test PDs"
        tr = make_features(load_raw(["train"], cfg, "core"), cfg)
        edges = np.quantile(tr.annual_inc.dropna(), np.linspace(0, 1, 6)[1:-1])
        groups = pd.DataFrame({"census_region": lab.census_region.values, "income_band": income_band(lab.annual_inc, edges)})
    y = lab.default_12m.values

    with log_stage("audit:fairness"):
        gmap = groups.assign(id=lab.id.values).set_index("id")
        fair = fairness(pred.merge(gmap, left_on="id", right_index=True, suffixes=("", "_g")), groups, cfg, be, m_safety, z)
        fair.to_csv(REPORTS / "fairness_audit.csv", index=False)
        st = duckdb.sql(f"""SELECT s.id, r.addr_state FROM '{interim_path(cfg, "hf_lc_accepted")}' r
                            JOIN 'data/processed/splits.parquet' s ON TRY_CAST(r.id AS BIGINT) = s.id WHERE s.split_oot = 'train'""").df()
        from src.calibrate import CENSUS_REGION
        tr_region = st.set_index("id").reindex(tr.id).addr_state.map(CENSUS_REGION).fillna("unknown").values
        proxy, drivers = proxy_test(tr, tr_region, te, groups.census_region.values, ch, cfg)
        proxy.to_csv(T / "proxy_test.csv", index=False)
        drivers.to_csv(T / "proxy_test_drivers.csv", index=False)
    with log_stage("audit:stress"):
        stt = stress(raw, ch, cfg)
        stt.to_csv(REPORTS / "stress_tests.csv", index=False)
    with log_stage("audit:counterfactuals"):
        cf, cfs = counterfactuals(raw, lab, groups, ch, cfg, be, m_safety)
        cf.to_csv(REPORTS / "counterfactuals.csv", index=False)
        cfs.to_csv(T / "counterfactual_summary.csv", index=False)
    with log_stage("audit:reliability_test"):
        ood = joblib.load(MODELS / "ood_phase8a.joblib")
        f = rule_flags(te, ood)
        X = transform(ch.pipe, te, cfg, "core").astype(np.float32)
        f["flag_anomaly"] = ood["iforest"].score_samples(X.values) < ood["iforest_threshold"]
        f["ood_flag"] = f[["flag_out_of_range", "flag_missing", "flag_unseen_category", "flag_anomaly"]].any(axis=1)
        orow = []
        for val in (True, False):
            mk = f.ood_flag.values == val
            d = int(y[mk].sum()); lo, hi = wilson(d, int(mk.sum()), z)
            a_, alo, ahi = hanley_auc(y[mk], lab.pd_cal.values[mk], z)
            orow.append({"split": "test", "flagged": val, "loans": int(mk.sum()), "share": float(mk.mean()), "defaults": d,
                         "default_rate": d / mk.sum(), "default_rate_lo": lo, "default_rate_hi": hi, "mean_pd": float(lab.pd_cal.values[mk].mean()),
                         "auc": a_, "auc_lo": alo, "auc_hi": ahi, **slope_citl(y[mk], lab.pd_cal.values[mk])})
        pd.DataFrame(orow).to_csv(T / "ood_test.csv", index=False)
        pi = pd.read_csv(T / "pd_interval_coverage.csv")
        bins = np.searchsorted(pi.pd_to.values[:-1], lab.pd_cal.values, side="right")
        pi["test_loans"] = np.bincount(bins, minlength=len(pi))
        pi["test_rate"] = np.bincount(bins, weights=y, minlength=len(pi)) / pi.test_loans
        pi["test_covered"] = (pi.interval_lo <= pi.test_rate) & (pi.test_rate <= pi.interval_hi)
        pi.to_csv(T / "pd_interval_test.csv", index=False)
    with log_stage("audit:survival_12m"):
        svt = survival_test(cfg, tr, te, y, lab.pd_cal.values, ch.pipe)
        svt.to_csv(T / "survival_test.csv", index=False)
    with log_stage("audit:transfer"):
        zen = duckdb.sql(f"SELECT id, \"Default\" AS zenodo_default FROM '{interim_path(cfg, 'zenodo_lc_granting')}'").df()
        j = lab[["id", "pd_cal", "default_12m"]].merge(zen, on="id", how="inner")
        trows = []
        for tgt in ("default_12m", "zenodo_default"):
            a_, alo, ahi = hanley_auc(j[tgt].values, j.pd_cal.values, z)
            trows.append({"dataset": "zenodo_lc_granting (same lender, same loans)", "target": tgt, "loans": len(j),
                          "defaults": int(j[tgt].sum()), "default_rate": float(j[tgt].mean()), "mean_pd_12m": float(j.pd_cal.mean()),
                          "auc": a_, "auc_lo": alo, "auc_hi": ahi, "label_agreement": float((j.default_12m == j.zenodo_default).mean()),
                          "reading": "target-definition shift only; not an independent population; never used for tuning"})
        pd.DataFrame(trows).to_csv(REPORTS / "transfer_tests.csv", index=False)

    write_json(T / "audit_summary.json", {
        "test_loans": int(len(y)), "test_defaults": int(y.sum()),
        "fairness_flags": {"approval_ratio": int(fair.approval_ratio_flag.sum()), "calibration_gap": int(fair.calibration_gap_flag.sum())},
        "proxy_macro_auc": float(proxy[proxy["class"] == "macro_average"].auc_one_vs_rest.iat[0]),
        "stress_all_directions_sensible": bool(stt.direction_sensible.dropna().all()),
        "counterfactual_validity": float(cfs.validity.iat[0]),
        "ood_test_flag_rate": float(f.ood_flag.mean()),
        "pd_interval_test_coverage_bins": float(pi.test_covered.mean())})
    pd.set_option("display.width", 250)
    print(fair[fair.model == champ][["dimension", "group", "loans", "defaults", "approval_rate_cutoff", "approval_ratio_to_highest",
                                     "default_rate_approved", "recall_of_defaults", "calibration_gap_pp", "calibration_gap_pp_lo",
                                     "calibration_gap_pp_hi", "policy_approve_rate", "policy_refer_rate", "approval_ratio_flag", "calibration_gap_flag"]].round(4).to_string(index=False))
    print("flags all models:", fair.groupby("model")[["approval_ratio_flag", "calibration_gap_flag"]].sum().to_dict())
    print(proxy.round(4).to_string(index=False)); print(drivers.head(8).round(4).to_string(index=False))
    print(stt[["scenario", "expected_direction", "mean_change_pp", "median_change_pp", "p05_change_pp", "p95_change_pp", "share_up", "share_down", "direction_sensible"]].round(4).to_string(index=False))
    print(cfs.round(4).to_string(index=False))
    print(pd.read_csv(T / "ood_test.csv").round(4).to_string(index=False))
    print("PD interval test coverage:", pi.test_covered.mean(), int(pi.test_covered.sum()), "/", len(pi))
    print(svt[["model", "auc", "auc_minus_classifier", "auc_minus_classifier_lo", "auc_minus_classifier_hi", "mean_pred", "observed", "cal_slope"]].round(4).to_string(index=False))
    print(pd.read_csv(REPORTS / "transfer_tests.csv").round(4).to_string(index=False))


if __name__ == "__main__":
    from src.audit import run as _run
    _run()
