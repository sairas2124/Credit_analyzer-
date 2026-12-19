from __future__ import annotations

import json

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse

from api.schemas import FeatureImportance, Health, ModelInfo, PolicySimulation
from api.services.security import require
from src.utils import REPORTS

router = APIRouter(tags=["info"])
# read-only saved evaluation reports the analyst dashboard may fetch (no row-level applicant files)
REPORT_WHITELIST = {
    "final_test.json", "final_test_metrics.csv", "final_test_policy.csv", "final_test_bands.csv", "final_test_segments.csv",
    "final_test_comparisons.csv", "fairness_audit.csv", "policy_fairness.csv", "policy_tradeoff.csv", "stress_tests.csv",
    "scenario_results.csv", "portfolio_summary.csv", "concentration.csv", "loss_distribution.csv", "shap_importance.csv",
    "model_comparison.csv", "backtest_metrics.csv", "calibration_metrics.csv", "bands.csv", "validation_findings.csv",
    "validation_report.md", "subgroup_metrics.csv", "lgd_metrics.csv", "ead_metrics.csv",
    "time_dependent_metrics.csv", "selection_rule.md", "policy_rule.md", "loss_model_notes.md", "transfer_tests.csv",
    # Phase 10B dashboard: aggregate tables only
    "split_summary.csv", "calibration_by_stratum.csv", "backtest_by_vintage.csv", "monitoring_demo.csv", "extension_plan.csv",
    "scenario_results.csv", "tables/eda_overview.json", "tables/eda_default_by_category.csv", "tables/eda_default_by_band.csv",
    "tables/eda_missingness.csv", "tables/target_by_issue_month.csv", "tables/psi_features.csv", "tables/shap_direction_check.csv",
    "tables/economics.json", "tables/lift_by_decile.csv", "tables/concentration_segments.csv", "tables/counterfactual_summary.csv",
    "dashboard/curves_test.json", "dashboard/reliability_test.json", "dashboard/cutoff_grid.csv"}


@router.get("/")
def root(request: Request):
    return {"service": "credit-risk PD API (research prototype)", "model_version": request.app.state.predictor.version,
            "docs": "/docs", "openapi": "/openapi.json", "disclaimer": request.app.state.cfg["api"]["disclaimer"]}


@router.get("/health", response_model=Health)
def health(request: Request):
    p = request.app.state.predictor
    return {"status": "ok", "model_version": p.version, "bundle_status": p.b["status"]}


@router.get("/model-info", response_model=ModelInfo)
def model_info(request: Request):
    p = request.app.state.predictor
    b = p.b
    return {"model_version": p.version, "model_name": b["model_name"], "status": b["status"], "built_utc": b["built_utc"],
            "git_commit": b["git_commit"], "training_data_sha256": b["training_data_sha256"], "config_sha256": b["config_sha256"],
            "library_versions": b["library_versions"], "metrics_test": b["metrics_test"], "calibrator": b["calibrator_name"],
            "break_even_pd": p.be, "margin_of_safety": p.m, "approve_pd_max": p.approve_max, "bands_pd_from": b["bands"],
            "regulatory_mode": p.cfg["regulatory_mode"]["active"], "compliance_claim": p.cfg["regulatory_mode"]["compliance_claim"],
            "validation": "validation_pending (reports/validation_signoff.md); automated validator pass only",
            "pd_interval": "withdrawn (test coverage 0.65 vs nominal 0.95)",
            "known_weaknesses": ["test calibration slope 0.887 (below 0.9)", "missing key inputs lower PD -> routed to refer",
                                 "one lender (LendingClub), one period, approved loans only", "no protected attributes: fairness not measurable"],
            "feature_schema": b["feature_schema"], "data_as_of": data_as_of(), "tier_b_available": tier_b_available(), "monitoring_thresholds": request.app.state.cfg["monitoring"], "disclaimer": p.cfg["api"]["disclaimer"]}


def tier_b_available() -> bool:
    """True only if the Tier B module is implemented or validated in reports/extension_plan.csv."""
    e = pd.read_csv(REPORTS / "extension_plan.csv", dtype=str, keep_default_na=False)
    st = e[e.module.str.contains("tier_b")].status
    return bool(st.str.startswith(("implemented", "validated")).any())


def data_as_of() -> dict:
    """Latest issue month scored (test split end) and the raw-data retrieval date, from saved reports."""
    s = pd.read_csv(REPORTS / "split_summary.csv")
    last = s[(s.scheme == "out_of_time") & (s.split == "test")].last_issue_month.iat[0]
    retrieved = json.loads((REPORTS / "provenance.json").read_text())["retrieval_date"]
    return {"latest_issue_month": str(last), "retrieved": retrieved, "note": "historical LendingClub data; not live"}


@router.get("/feature-importance", response_model=FeatureImportance)
def feature_importance(request: Request, top: int = 20):
    df = pd.read_csv(REPORTS / "shap_importance.csv").head(max(1, min(top, 63)))
    return {"source": "reports/shap_importance.csv (stratified test sample, TreeSHAP)",
            "features": df[["feature", "label", "group", "mean_abs_shap", "rank_gain", "rank_permutation_auc_drop_validation"]].to_dict("records")}


@router.get("/policy/simulate", response_model=PolicySimulation)
def policy_simulate(request: Request, margin_of_safety: float | None = None, cutoff_pd: float | None = None,
                    role: str = Depends(require(["analyst", "committee", "admin"]))):
    """Saved test-set evaluations only: either the full policy at a margin of safety (policy_tradeoff.csv)
    or the PD cut-off alone (dashboard/cutoff_grid.csv). Nothing is computed here."""
    if (margin_of_safety is None) == (cutoff_pd is None):
        raise HTTPException(422, [{"loc": ["query"], "type": "one_of", "msg": "give exactly one of margin_of_safety or cutoff_pd"}])
    if cutoff_pd is not None:
        g = pd.read_csv(REPORTS / "dashboard" / "cutoff_grid.csv")
        row = g[(g.cutoff_pd - cutoff_pd).abs() < 1e-9]
        if row.empty:
            raise HTTPException(422, [{"loc": ["cutoff_pd"], "type": "not_in_grid", "msg": f"choose one of {g.cutoff_pd.tolist()}"}])
        return {"label": "PD cut-off alone on the frozen test set (no affordability or referral rules); margin is an ASSUMPTION",
                "grid": g.cutoff_pd.tolist(), "approve_pd_max_in_use": request.app.state.predictor.approve_max, **json.loads(row.iloc[0].to_json())}
    t = pd.read_csv(REPORTS / "policy_tradeoff.csv")
    row = t[(t.margin_of_safety - margin_of_safety).abs() < 1e-9]
    if row.empty:
        raise HTTPException(422, [{"loc": ["margin_of_safety"], "type": "not_in_grid", "msg": f"choose one of {t.margin_of_safety.tolist()}"}])
    return {"label": "evaluated on the frozen test set; severe case is HYPOTHETICAL (PD x 2); margin 0.04 is an ASSUMPTION",
            "chosen_margin_of_safety": request.app.state.predictor.m, **json.loads(row.iloc[0].to_json())}


@router.get("/reports/{name:path}")
def report(name: str, role: str = Depends(require(["analyst", "committee", "admin"]))):
    if name not in REPORT_WHITELIST:
        raise HTTPException(404, "unknown report")
    path = (REPORTS / name).resolve()
    if REPORTS.resolve() not in path.parents or not path.exists():
        raise HTTPException(404, "report not built")
    return FileResponse(path)
