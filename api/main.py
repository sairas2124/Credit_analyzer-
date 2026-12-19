"""FastAPI app factory. Start with `make api` (uvicorn api.main:app). Loads the bundle named in
models/bundles/ACTIVE (changed only by `make rollback VERSION=...`)."""
from __future__ import annotations

import os
import time
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from api.routers import info, predict, referrals
from api.schemas import applicant_model
from api.services import audit_log
from api.services.referrals import DecisionLog
from api.services.scoring import ScoringService, clean_errors, new_request_id
from src.predict import Predictor
from src.utils import ROOT, load_config


def create_app(version: str | None = None, decision_db: Path | None = None, log_file: Path | None = None) -> FastAPI:
    cfg = load_config()
    a = cfg["api"]
    try:
        predictor, load_error = Predictor(version or os.environ.get("MODEL_VERSION") or None), None
    except Exception as e:                           # no bundle, or it failed to load: serve 503, never guess
        predictor, load_error = None, type(e).__name__
    app = FastAPI(title="Credit-risk PD API (research prototype)", version=predictor.version if predictor else "not-loaded",
                  description=a["disclaimer"])
    app.state.cfg = cfg
    app.state.predictor = predictor
    app.state.decisions = DecisionLog(decision_db or Path(os.environ.get("DECISION_DB", ROOT / a["decision_db"])))
    audit_log.setup(log_file or Path(os.environ.get("API_LOG_FILE", ROOT / a["log_file"])))
    app.state.scoring = ScoringService(predictor, applicant_model(predictor.schema), app.state.decisions, a["disclaimer"]) if predictor else None

    @app.middleware("http")
    async def log_requests(request: Request, call_next):
        t0 = time.perf_counter()
        request.state.log = {}
        if app.state.predictor is None and request.url.path not in ("/docs", "/openapi.json"):
            audit_log.log(request_id=new_request_id(), endpoint=request.url.path, status=503, error_type=load_error,
                          latency_ms=round(1000 * (time.perf_counter() - t0), 1))
            return JSONResponse({"detail": "model not loaded: the serving bundle named in models/bundles/ACTIVE is missing or failed to load"},
                                status_code=503)
        try:
            response = await call_next(request)
        except Exception as e:                       # message deliberately NOT logged or returned
            rid = new_request_id()
            audit_log.log(request_id=rid, endpoint=request.url.path, status=500, error_type=type(e).__name__,
                          latency_ms=round(1000 * (time.perf_counter() - t0), 1))
            return JSONResponse({"detail": "internal error", "request_id": rid}, status_code=500)
        fields = {"request_id": new_request_id(), **request.state.log}
        audit_log.log(endpoint=request.url.path, status=response.status_code,
                      latency_ms=round(1000 * (time.perf_counter() - t0), 1), **fields)
        return response

    @app.exception_handler(RequestValidationError)
    async def validation_handler(request: Request, exc: RequestValidationError):
        return JSONResponse({"detail": clean_errors(exc.errors())}, status_code=422)

    @app.exception_handler(HTTPException)
    async def http_handler(request: Request, exc: HTTPException):
        return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)

    for r in (info.router, predict.router, referrals.router):
        app.include_router(r)

    def openapi_with_applicant():
        if app.openapi_schema:
            return app.openapi_schema
        from fastapi.openapi.utils import get_openapi
        schema = get_openapi(title=app.title, version=app.version, description=app.description, routes=app.routes)
        if app.state.scoring is None:
            return schema
        model = app.state.scoring.model.model_json_schema(ref_template="#/components/schemas/{model}")
        schema.setdefault("components", {}).setdefault("schemas", {}).update(model.pop("$defs", {}))
        schema["components"]["schemas"]["Applicant"] = model
        ref = {"$ref": "#/components/schemas/Applicant"}
        for path, body in (("/predict", ref), ("/predict/explain", ref), ("/predict/batch", {"type": "array", "items": ref, "maxItems": a["batch_max_rows"]})):
            schema["paths"][path]["post"]["requestBody"] = {"required": True, "content": {"application/json": {"schema": body}}}
        app.openapi_schema = schema
        return schema

    app.openapi = openapi_with_applicant
    return app


app = create_app() if os.environ.get("CREDIT_API_NO_AUTOLOAD") != "1" else None
