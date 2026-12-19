"""Phase 10: build a versioned, self-contained serving bundle and register it.

A bundle holds everything the API needs and nothing it must fetch: the Phase 4 pipeline, the XGBoost
booster (raw UBJ bytes), the Phase 7 calibrator, the feature schema (types, hard limits, training
ranges, category levels), the reason-code map, the out-of-distribution artifact, the EAD-share model,
bands and economics, a config snapshot, the training-data hash, library versions and test metrics.
It is written to models/bundles/<version>/bundle.joblib with metadata.json, and the two files named
in the brief (xgboost_model.joblib, preprocessing_pipeline.joblib) are exported beside it.

No applicant row is stored in a bundle. Golden records (real calibration-split rows used to check
that the bundle reproduces Phase 7 exactly) are written under data/processed/ and never committed.

Versions:
  v1.0.0  champion xgb_monotone (Phase 8 selection)                         status: champion_pending_validation
  v0.9.0  xgb_unconstrained, ROLLBACK DRILL ONLY, never approved for use    status: drill_only
"""
from __future__ import annotations

import argparse
import hashlib
import json
import platform
from importlib.metadata import version as pkg_version
from typing import Any

import joblib
import numpy as np
import pandas as pd
import yaml

from src.feature_engineering import feature_lists, load_raw
from src.preprocessing import MODELS
from src.tune_xgb import load_booster
from src.utils import REPORTS, ROOT, git_commit, load_config, utc_now, write_json

T = REPORTS / "tables"
PROC = ROOT / "data" / "processed"
REGISTRY = MODELS / "model_registry.json"
VERSIONS = {"v1.0.0": {"model": "xgb_monotone", "status": "champion_pending_validation"},
            "v0.9.0": {"model": "xgb_unconstrained", "status": "drill_only (never approved for use)"}}
MONTH_FIELDS = ["application_month", "earliest_cr_line"]
# hard validation limits (units in configs/reason_codes.yaml); training ranges only warn
HARD = {"annual_inc": {"gt": 0}, "dti": {"ge": 0, "le": 100}, "fico_range_low": {"ge": 300, "le": 850},
        "loan_amnt": {"gt": 0, "le": 1_000_000}, "installment": {"gt": 0}, "revol_util": {"ge": 0, "le": 1000},
        "bc_util": {"ge": 0, "le": 1000}, "pct_tl_nvr_dlq": {"ge": 0, "le": 100}, "percent_bc_gt_75": {"ge": 0, "le": 100}}


def sha256_file(p) -> str:
    return hashlib.sha256(open(p, "rb").read()).hexdigest()


def feature_schema(cfg: dict[str, Any]) -> dict[str, Any]:
    """Request fields: raw application inputs (+ installment for affordability, + application month)."""
    fl = feature_lists(cfg, "core")
    ood = joblib.load(MODELS / "ood_phase8a.joblib")
    codes = yaml.safe_load((ROOT / "configs" / "reason_codes.yaml").read_text())
    tr = load_raw(["train"], cfg, "core_plus_lender")
    fields = {}
    for c in fl["raw"] + ["installment"]:
        if c == "earliest_cr_line":
            fields[c] = {"type": "month", "required": False, "label": "Earliest credit line (YYYY-MM)"}
            continue
        if c == "term":
            fields[c] = {"type": "enum_int", "values": [36, 60], "required": True, "label": "Loan term (months)", "unit": "months"}
            continue
        if c in fl["categorical"]:
            levels = sorted(ood["levels"][c])
            fields[c] = {"type": "category", "values": levels, "required": c in ("purpose", "home_ownership", "application_type"),
                         "label": codes[c]["label"]}
            continue
        v = pd.to_numeric(tr[c], errors="coerce")
        q = v.quantile([0.001, 0.999])
        integer = bool(((v.dropna() % 1) == 0).all())
        fields[c] = {"type": "integer" if integer and c not in HARD else "number", "required": c in ("loan_amnt", "annual_inc"),
                     "ge": 0, **HARD.get(c, {}), "train_p001": float(q.iloc[0]), "train_p999": float(q.iloc[1]),
                     "label": codes.get(c, {"label": "Monthly instalment offered"})["label"], "unit": codes.get(c, {"unit": "usd"})["unit"]}
        if "gt" in fields[c]:
            fields[c].pop("ge", None)
    fields["application_month"] = {"type": "month", "required": True, "label": "Application month (YYYY-MM)"}
    fields["bureau_report_date"] = {"type": "date", "required": False, "label": "Bureau report date (YYYY-MM-DD)"}
    return fields


def build(version: str) -> dict[str, Any]:
    cfg = load_config()
    v = VERSIONS[version]
    model = v["model"]
    seed = cfg["seeds"]["final_model_seeds"][0]
    out = MODELS / "bundles" / version
    out.mkdir(parents=True, exist_ok=True)
    booster = load_booster(MODELS / f"{model}_core_seed{seed}.ubj")
    cal = joblib.load(MODELS / "calibrators_phase7.joblib")
    loss = joblib.load(MODELS / "loss_models_phase8a.joblib")
    ood = joblib.load(MODELS / "ood_phase8a.joblib")
    pipe = joblib.load(MODELS / "preprocessing_core.joblib")
    bands = pd.read_csv(REPORTS / "bands.csv")
    bands = bands[bands.model == model].set_index("band")
    econ = json.loads((T / "economics.json").read_text())
    met = pd.read_csv(REPORTS / "final_test_metrics.csv").set_index("model").loc[model]
    prov = json.loads((REPORTS / "provenance.json").read_text())
    dirs = pd.read_csv(T / "shap_direction_check.csv")
    b = {
        "version": version, "model_name": model, "built_utc": utc_now(), "git_commit": git_commit(),
        "booster_ubj": bytes(booster.save_raw("ubj")), "best_iteration": booster.num_boosted_rounds(),
        "pipeline": pipe, "calibrator": cal["calibrators"][model], "calibrator_name": cal["chosen"][model],
        "feature_schema": feature_schema(cfg), "feature_lists": feature_lists(cfg, "core"),
        "reason_codes": yaml.safe_load((ROOT / "configs" / "reason_codes.yaml").read_text()),
        "contrary_direction_features": sorted(dirs[dirs.agrees == False].feature),
        "ood": ood, "ead_share_model_ubj": bytes(loss["ead_share"].save_raw("ubj")),
        "lgd": econ["lgd_estimated"], "economics": econ,
        "bands": {k: float(bands.loc[k, "pd_from"]) for k in ("Medium", "High")},
        "config": cfg, "training_data_sha256": prov["sources"]["hf_lc_accepted"]["raw"]["sha256"],
        "config_sha256": hashlib.sha256((ROOT / "configs" / "default.yaml").read_bytes()).hexdigest(),
        "library_versions": {p: pkg_version(p) for p in ("xgboost", "scikit-learn", "pandas", "numpy", "joblib")} | {"python": platform.python_version()},
        "metrics_test": {k: float(met[k]) for k in ("auc", "auc_lo", "auc_hi", "ks", "brier", "ece", "cal_slope", "cal_slope_lo", "cal_slope_hi", "mean_pd", "observed_rate")},
        "status": v["status"],
    }
    joblib.dump(b, out / "bundle.joblib", compress=3)
    joblib.dump(booster, out / "xgboost_model.joblib")
    joblib.dump(pipe, out / "preprocessing_pipeline.joblib")
    meta = {k: b[k] for k in ("version", "model_name", "built_utc", "git_commit", "best_iteration", "calibrator_name", "training_data_sha256",
                              "config_sha256", "library_versions", "metrics_test", "status")}
    meta["bundle_sha256"] = sha256_file(out / "bundle.joblib")
    meta["stores_applicant_rows"] = False
    write_json(out / "metadata.json", meta)
    reg = json.loads(REGISTRY.read_text()) if REGISTRY.exists() else {"models": []}
    reg["models"] = [m for m in reg["models"] if m["version"] != version]
    vf = pd.read_csv(REPORTS / "validation_findings.csv")
    reg["models"].append({**{k: meta[k] for k in ("version", "model_name", "built_utc", "git_commit", "training_data_sha256", "config_sha256",
                                                  "bundle_sha256", "metrics_test", "status")},
                          "validator_findings": vf.severity.value_counts().to_dict(), "validation_report": "reports/validation_report.md",
                          "approver": None, "approved_date": None, "signoff": "reports/validation_signoff.md (validation_pending)"})
    reg["models"].sort(key=lambda m: m["version"])
    write_json(REGISTRY, reg)
    return meta


def golden_records(n: int | None = None) -> None:
    """Real calibration-split rows (never test) with their Phase 7 calibrated PDs, for the golden check.
    Written under data/processed (git-ignored); payloads use the API field format."""
    cfg = load_config()
    n = n or cfg["api"]["golden_records_n"]
    raw = load_raw(["calibration"], cfg, "core_plus_lender")
    p7 = pd.read_parquet(PROC / "predictions_phase7.parquet")
    p7 = p7[(p7.split == "calibration") & (p7.model == "xgb_monotone")].set_index("id").pd_cal
    rng = np.random.default_rng(cfg["seeds"]["global"])
    econ = json.loads((ROOT / "reports" / "tables" / "economics.json").read_text())
    be = econ["break_even_pd"]
    amax = be / (1 + cfg["economics"]["margin_of_safety"]["value"])
    pdv = raw.id.map(p7).to_numpy()
    region = np.where(pdv <= amax, "approve_range", np.where(pdv <= be, "near_cutoff", "above_break_even"))
    strata = cfg["api"]["golden_records_strata"]
    assert sum(strata.values()) == n, "golden_records_strata must add up to golden_records_n"
    pick = np.concatenate([rng.choice(np.flatnonzero(region == k), size=v, replace=False) for k, v in strata.items()])
    rows = raw.iloc[np.sort(pick)]
    fields = list(feature_schema(cfg))
    recs = []
    for _, r in rows.iterrows():
        payload = {}
        for f in fields:
            if f == "application_month":
                payload[f] = pd.to_datetime(r.issue_d, format="%b-%Y").strftime("%Y-%m")
            elif f == "earliest_cr_line":
                payload[f] = None if pd.isna(r[f]) else pd.to_datetime(r[f], format="%b-%Y").strftime("%Y-%m")
            elif f == "term":
                payload[f] = int(str(r[f]).strip().split()[0])
            elif f == "bureau_report_date":
                continue
            else:
                val = r[f]
                payload[f] = None if pd.isna(val) else (val.item() if hasattr(val, "item") else val)
        recs.append({"source": "calibration split (pre-test)", "id": int(r.id), "payload": payload, "expected_pd_cal_phase7": float(p7.loc[r.id])})
    (PROC / "golden_records.json").write_text(json.dumps(recs, indent=1, default=str))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", choices=list(VERSIONS) + ["all"], default="all")
    a = ap.parse_args()
    for ver in (VERSIONS if a.version == "all" else [a.version]):
        m = build(ver)
        print(ver, m["model_name"], m["bundle_sha256"][:12], m["status"])
    golden_records()
    act = ROOT / load_config()["api"]["active_version_file"]
    if not act.exists():
        act.write_text(load_config()["api"]["champion_version"] + "\n")
    print("active:", act.read_text().strip())
