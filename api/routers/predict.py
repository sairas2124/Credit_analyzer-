"""HTTP only: scoring routes. Business rules live in services/ and src/predict.py."""
from __future__ import annotations

from typing import Any, Literal, Optional

from fastapi import APIRouter, Body, HTTPException, Query, Request
from pydantic import ValidationError

from api.schemas import BatchResult, Prediction, WhatIfRequest, WhatIfResult
from api.services import audit_log
from api.services.scoring import clean_errors

router = APIRouter(tags=["scoring"])
Mode = Optional[Literal["nepal_nfrs9", "basel_irb", "ifrs9", "cecl"]]


def _one(request: Request, payload: dict[str, Any], mode, explain: bool) -> dict[str, Any]:
    svc = request.app.state.scoring
    try:
        rec = svc.validate(payload)
    except ValidationError as e:
        raise HTTPException(422, clean_errors(e))
    r = svc.score([rec], mode, explain=explain)[0]
    request.state.log = {"request_id": r["request_id"], "model_version": r["model_version"], "decision": r["decision"], "band": r["band"]}
    return r


@router.post("/predict", response_model=Prediction, response_model_exclude_none=False)
def predict(request: Request, payload: dict[str, Any] = Body(..., description="Applicant fields; see /model-info for the schema"),
            regulatory_mode: Mode = Query(None)):
    return _one(request, payload, regulatory_mode, explain=False)


@router.post("/predict/explain", response_model=Prediction)
def predict_explain(request: Request, payload: dict[str, Any] = Body(...), regulatory_mode: Mode = Query(None)):
    return _one(request, payload, regulatory_mode, explain=True)


@router.post("/predict/batch", response_model=BatchResult)
def predict_batch(request: Request, payload: list[dict[str, Any]] = Body(...), regulatory_mode: Mode = Query(None)):
    svc = request.app.state.scoring
    cap = svc.p.cfg["api"]["batch_max_rows"]
    if len(payload) > cap:
        raise HTTPException(413, f"batch larger than {cap} rows")
    good, idx, errors = [], [], []
    for i, row in enumerate(payload):
        try:
            good.append(svc.validate(row if isinstance(row, dict) else {})); idx.append(i)
        except ValidationError as e:
            errors.append({"row": i, "errors": clean_errors(e)})
    res = svc.score(good, regulatory_mode) if good else []
    results = [{"row": i, **r} for i, r in zip(idx, res)]
    rid = __import__("uuid").uuid4().hex
    request.state.log = {"request_id": rid, "model_version": svc.p.version, "rows": len(payload)}
    return {"request_id": rid, "rows": len(payload), "results": results, "errors": errors}


@router.post("/what-if", response_model=WhatIfResult)
def what_if(request: Request, body: WhatIfRequest, regulatory_mode: Mode = Query(None)):
    svc = request.app.state.scoring
    if body.feature not in svc.p.schema or body.feature in ("application_month", "bureau_report_date"):
        raise HTTPException(422, [{"loc": ["feature"], "type": "unknown_feature", "msg": "feature is not a model input"}])
    try:
        before = svc.validate(body.applicant)
        after = svc.validate({**body.applicant, body.feature: body.value})
    except ValidationError as e:
        raise HTTPException(422, clean_errors(e))
    b, a = svc.score([before, after], regulatory_mode, record=False)
    request.state.log = {"request_id": a["request_id"], "model_version": a["model_version"], "decision": a["decision"], "band": a["band"]}
    return {"request_id": a["request_id"], "model_version": a["model_version"], "feature": body.feature,
            "pd_before": b["pd"], "pd_after": a["pd"], "pd_change": a["pd"] - b["pd"],
            "score_before": b["score"], "score_after": a["score"], "decision_before": b["decision"], "decision_after": a["decision"],
            "band_before": b["band"], "band_after": a["band"], "warning": svc.p.cfg["api"]["what_if_warning"], "disclaimer": svc.disclaimer}


@router.post("/reassess")
def reassess():
    raise HTTPException(501, "not available: this project has no re-scoring (post-origination) data, so SICR cannot be assessed")
