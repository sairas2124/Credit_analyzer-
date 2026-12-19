"""Phase 10 API: endpoint contracts, Tier A fallback, missing-input referral, referral workflow with
override logging, append-only decision log, role checks, error handling, and the log canary.

Payloads are REAL calibration-split rows (data/processed/golden_records.json, built by
`python -m src.bundle`, never committed). Tests needing them skip when the file is absent; no
applicant record is ever made up.
"""
from __future__ import annotations

import json
import logging
import os
import sqlite3

import numpy as np
import pytest

os.environ["CREDIT_API_NO_AUTOLOAD"] = "1"
from fastapi.testclient import TestClient  # noqa: E402

from api.main import create_app  # noqa: E402
from src.utils import load_config, ROOT  # noqa: E402

GOLD = ROOT / "data" / "processed" / "golden_records.json"
needs_gold = pytest.mark.skipif(not GOLD.exists(), reason="golden records not built (python -m src.bundle)")
KEYS = {"analyst": "k-analyst", "committee": "k-committee", "admin": "k-admin"}
H = {r: {"X-API-Key": k} for r, k in KEYS.items()}
PROTECTED = {"sex", "gender", "race", "color", "religion", "national_origin", "marital_status", "age", "caste", "ethnicity",
             "addr_state", "zip_code", "emp_title", "title", "desc", "name", "surname"}


@pytest.fixture()
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("API_KEYS", ",".join(f"{k}:{r}" for r, k in KEYS.items()))
    log = tmp_path / "api.log"
    app = create_app("v1.0.0", decision_db=tmp_path / "d.sqlite", log_file=log)
    return TestClient(app), log, tmp_path / "d.sqlite", app


@pytest.fixture(scope="module")
def gold():
    return json.loads(GOLD.read_text()) if GOLD.exists() else []


def by_decision(gold, client, want):
    for g in gold:
        r = client.post("/predict", json=g["payload"]).json()
        if r["decision"] == want and (want != "refer" or r["referral_reason"] == "near_cutoff"):
            return g["payload"], r
    pytest.skip(f"no golden record with decision {want}")


# ------------------------------------------------------------------ contracts
def test_public_info_routes(env):
    c, *_ = env
    assert c.get("/").json()["model_version"] == "v1.0.0"
    assert c.get("/health").json() == {"status": "ok", "model_version": "v1.0.0", "bundle_status": "champion_pending_validation"}
    mi = c.get("/model-info").json()
    assert mi["compliance_claim"] == "none" and "validation_pending" in mi["validation"]
    assert not PROTECTED & set(mi["feature_schema"])
    assert mi["tier_b_available"] is False and mi["data_as_of"]["latest_issue_month"] == "2018-03"
    fi = c.get("/feature-importance?top=5").json()["features"]
    assert len(fi) == 5 and fi[0]["feature"] == "fico_range_low"
    assert c.post("/reassess").status_code == 501
    assert "/predict" in c.get("/openapi.json").json()["paths"]


@needs_gold
def test_predict_contract_and_golden(env, gold):
    c, *_ = env
    assert len(gold) >= load_config()["api"]["golden_records_n"]
    for g in gold:
        r = c.post("/predict", json=g["payload"])
        assert r.status_code == 200
        b = r.json()
        assert abs(b["pd"] - g["expected_pd_cal_phase7"]) < 1e-6
        assert b["feature_tier"] == "A" and any(w.startswith("tier_b_unavailable") for w in b["warnings"])
        assert b["sicr_flag"] == "not_assessed" and b["pd_interval"] is None
        assert b["regulatory"]["mode"] == "nepal_nfrs9" and b["regulatory"]["compliance_claim"] == "none"
        assert b["disclaimer"] and b["request_id"]
        assert (b["decision"] == "refer") == (b["committee_queue"] is not None) == (b["referral_reason"] is not None)
        if b["decision"] in ("decline", "refer"):
            assert len(b["reasons_raise"]) >= 1


@needs_gold
def test_explain_shap_adds_up(env, gold):
    c, _, _, app = env
    b = c.post("/predict/explain", json=gold[0]["payload"]).json()
    margin = b["shap_base_log_odds"] + sum(b["shap_log_odds"].values())
    assert abs(1 / (1 + np.exp(-margin)) - b["pd_raw_model"]) < 1e-4


@needs_gold
@pytest.mark.parametrize("mode", ["basel_irb", "ifrs9", "cecl"])
def test_other_regulatory_modes_partial(env, gold, mode):
    c, *_ = env
    reg = c.post(f"/predict?regulatory_mode={mode}", json=gold[0]["payload"]).json()["regulatory"]
    assert reg["mode"] == mode and reg["status"].startswith("partial")


@needs_gold
def test_batch_per_row_errors_and_cap(env, gold):
    c, *_ = env
    rows = [gold[0]["payload"], {**gold[1]["payload"], "dti": -5}, gold[2]["payload"]]
    b = c.post("/predict/batch", json=rows).json()
    assert b["rows"] == 3 and [r["row"] for r in b["results"]] == [0, 2] and b["errors"][0]["row"] == 1
    assert c.post("/predict/batch", json=[gold[0]["payload"]] * 1001).status_code == 413


@needs_gold
def test_what_if_direction_and_warning(env, gold):
    c, *_ = env
    p = gold[0]["payload"]
    r = c.post("/what-if", json={"applicant": p, "feature": "dti", "value": min(100, (p["dti"] or 10) + 10)}).json()
    assert r["pd_change"] > 0 and "not financial advice" in r["warning"]
    assert c.post("/what-if", json={"applicant": p, "feature": "addr_state", "value": "CA"}).status_code == 422


# ------------------------------------------------------------------ policy behaviour
@needs_gold
def test_missing_key_input_routes_to_refer_never_approve(env, gold):
    c, *_ = env
    p, r = by_decision(gold, c, "approve")
    for k in ("inq_last_6mths", "dti", "installment"):
        b = c.post("/predict", json={**p, k: None}).json()
        assert b["decision"] in ("refer", "decline")
        assert f"missing_key_input:{k}" in b["warnings"]


@needs_gold
def test_tier_b_absence_alone_never_refers(env, gold):
    c, *_ = env
    p, r = by_decision(gold, c, "approve")
    assert r["decision"] == "approve" and any(w.startswith("tier_b_unavailable") for w in r["warnings"])


def test_no_protected_or_geographic_field_accepted(env):
    c, _, _, app = env
    fields = set(app.state.predictor.schema)
    assert not PROTECTED & fields


# ------------------------------------------------------------------ referrals
@needs_gold
def test_referral_workflow_override_and_append_only(env, gold):
    c, _, db, _ = env
    p, r = by_decision(gold, c, "refer")
    rid = r["request_id"]
    assert c.get("/referrals", headers=H["analyst"]).json()["count"] >= 1
    assert c.get(f"/referrals/{rid}", headers=H["analyst"]).json()["status"] == "open"
    body = {"final_decision": "decline", "rationale": "Committee review: income evidence insufficient.", "reviewer_id": "rev_07"}
    assert c.post(f"/referrals/{rid}/resolve", headers=H["analyst"], json=body).status_code == 403
    assert c.post(f"/referrals/{rid}/resolve", headers=H["committee"], json={**body, "rationale": "short"}).status_code == 422
    res = c.post(f"/referrals/{rid}/resolve", headers=H["committee"], json=body).json()
    assert res["status"] == "resolved" and res["reviewer_role"] == "committee" and res["reviewer_id"] == "rev_07"
    assert res["overridden"] == ("true" if r["pd"] <= 0.04233501010254075 else "false")
    assert c.post(f"/referrals/{rid}/resolve", headers=H["committee"], json=body).status_code == 409
    corr = c.post(f"/referrals/{rid}/resolve", headers=H["admin"], json={**body, "final_decision": "approve", "correction": True}).json()
    assert corr["final_decision"] == "approve" and len(corr["history"]) == 3
    with sqlite3.connect(db) as con:
        with pytest.raises(sqlite3.DatabaseError):
            con.execute("UPDATE decision_log SET final_decision='approve'")
        with pytest.raises(sqlite3.DatabaseError):
            con.execute("DELETE FROM decision_log")
        cols = [r[1] for r in con.execute("PRAGMA table_info(decision_log)")]
    assert not {"annual_inc", "dti", "loan_amnt", "payload"} & set(cols)


def test_role_checks(env, monkeypatch):
    c, *_ = env
    assert c.get("/referrals").status_code == 401
    assert c.get("/referrals", headers={"X-API-Key": "wrong"}).status_code == 401
    assert c.get("/reports/final_test.json", headers=H["analyst"]).status_code == 200
    assert c.get("/reports/../.env", headers=H["analyst"]).status_code in (404, 405)
    assert c.get("/reports/reason_codes.csv", headers=H["analyst"]).status_code == 404     # row-level file never served
    assert c.get("/reports/counterfactuals.csv", headers=H["analyst"]).status_code == 404   # row-level file never served
    assert c.get("/policy/simulate?margin_of_safety=0.1", headers=H["analyst"]).json()["chosen_before_test"] is True
    sim = c.get("/policy/simulate?cutoff_pd=0.042335", headers=H["analyst"]).json()
    assert sim["is_break_even"] is True and 0 < sim["approval_rate"] < 1
    assert c.get("/policy/simulate?cutoff_pd=0.0333", headers=H["analyst"]).status_code == 422          # not in the saved grid
    assert c.get("/policy/simulate", headers=H["analyst"]).status_code == 422
    assert c.get("/reports/dashboard/curves_test.json", headers=H["analyst"]).status_code == 200
    assert c.get("/reports/tables/xgb_best_params.json", headers=H["analyst"]).status_code == 404       # not whitelisted
    assert c.get("/reports/%2e%2e/configs/default.yaml", headers=H["analyst"]).status_code == 404
    monkeypatch.delenv("API_KEYS")
    assert c.get("/referrals", headers=H["admin"]).status_code == 503


# ------------------------------------------------------------------ errors and the log canary
CANARY_S = "CANARY_7f3a_SENTINEL"
CANARY_N = 987654.321


@needs_gold
def test_log_canary(env, gold, caplog):
    c, log, _, app = env
    caplog.set_level(logging.DEBUG)
    p = gold[0]["payload"]
    schema = app.state.predictor.schema
    bodies = []
    # sentinel strings in every string-typed field (invalid -> 422) and in an extra field name and value
    for k, s in schema.items():
        if s["type"] in ("category", "month", "date", "enum_int"):
            bodies.append(c.post("/predict", json={**p, k: CANARY_S}).text)
    bodies.append(c.post("/predict", json={**p, CANARY_S: CANARY_S}).text)
    bodies.append(c.post("/predict", content=b'{"x": "' + CANARY_S.encode() + b'"', headers={"content-type": "application/json"}).text)
    bodies.append(c.post("/predict/batch", json=[{**p, "purpose": CANARY_S}]).text)
    bodies.append(c.post("/what-if", json={"applicant": p, "feature": "purpose", "value": CANARY_S}).text)
    # sentinel numbers in every numeric field, valid requests (they may appear in the RESPONSE reasons, never in logs)
    for k, s in schema.items():
        if s["type"] in ("number", "integer"):
            c.post("/predict", json={**p, k: CANARY_N if s["type"] == "number" else 987654})
    # an internal error must not leak its message
    orig = app.state.scoring.p.predict
    app.state.scoring.p.predict = lambda *a, **k: (_ for _ in ()).throw(RuntimeError(CANARY_S))
    try:
        bodies.append(c.post("/predict", json=p).text)
    finally:
        app.state.scoring.p.predict = orig
    text = log.read_text() + caplog.text
    for needle in (CANARY_S, "987654", "987,654"):
        assert needle not in text, f"{needle} reached a log"
    for b in bodies:
        assert CANARY_S not in b, "sentinel echoed in an error body"
    assert '"status": 500' in log.read_text() and "RuntimeError" in log.read_text()


def test_model_not_loaded_returns_503(tmp_path):
    app = create_app("v9.9.9-missing", decision_db=tmp_path / "d.sqlite", log_file=tmp_path / "api.log")
    c = TestClient(app)
    for method, path in (("get", "/health"), ("get", "/model-info"), ("post", "/predict")):
        r = getattr(c, method)(path, **({"json": {}} if method == "post" else {}))
        assert r.status_code == 503 and "model not loaded" in r.json()["detail"]
    assert '"status": 503' in (tmp_path / "api.log").read_text()
