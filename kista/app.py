"""KistaSathi API (FastAPI). Start: make kista-api (uvicorn kista.app:app on 127.0.0.1:8100).

Reuses from api/: the 422 error cleaner, the HTTP error shape and the allow-listed operational log
(no bodies, no personal data, no exception messages). Separate app so it runs without the US model."""
from __future__ import annotations

import os
import time
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from api.services import audit_log
from api.services.errors import clean_errors, new_request_id
from kista import auth
from kista.db import ROOT, Database, database_url
from kista.rules import Rulebook

DISCLAIMER = ("Decision support only. Rules and calculations, no statistical default prediction. NRB values are "
              "unverified copies from the project brief; a manager decides. No regulatory compliance is claimed.")


def create_app(db: Database | None = None, auth_settings: dict | None = None, key_resolver=None,
               log_file: Path | None = None) -> FastAPI:
    app = FastAPI(title="KistaSathi API", version="0.1.0", description=DISCLAIMER)
    if db is None:
        url = database_url()
        db = Database(url) if url else None
    app.state.db = db
    app.state.auth_settings = auth_settings if auth_settings is not None else auth.settings()
    s = app.state.auth_settings
    app.state.key_resolver = key_resolver or (auth.jwks_key_resolver(s["jwks_url"]) if s else None)
    app.state.rules = Rulebook.load()
    audit_log.setup(log_file or Path(os.environ.get("KISTA_LOG_FILE", ROOT / "logs" / "kista_api.jsonl")))

    @app.middleware("http")
    async def log_requests(request: Request, call_next):
        t0 = time.perf_counter()
        request.state.log = {}
        if app.state.db is None and request.url.path not in ("/docs", "/openapi.json", "/health"):
            return JSONResponse({"detail": "database not configured (set DATABASE_URL in .env)"}, status_code=503)
        try:
            response = await call_next(request)
        except Exception as e:                     # message deliberately not logged or returned
            rid = new_request_id()
            audit_log.log(request_id=rid, endpoint=request.url.path, status=500, error_type=type(e).__name__,
                          latency_ms=round(1000 * (time.perf_counter() - t0), 1))
            return JSONResponse({"detail": "internal error", "request_id": rid}, status_code=500)
        audit_log.log(request_id=new_request_id(), endpoint=request.url.path, status=response.status_code,
                      latency_ms=round(1000 * (time.perf_counter() - t0), 1), **request.state.log)
        return response

    @app.exception_handler(RequestValidationError)
    async def validation_handler(request: Request, exc: RequestValidationError):
        return JSONResponse({"detail": clean_errors(exc.errors())}, status_code=422)

    @app.exception_handler(HTTPException)
    async def http_handler(request: Request, exc: HTTPException):
        return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)

    @app.get("/health")
    def health():
        return {"status": "ok", "database": app.state.db is not None, "auth": app.state.auth_settings is not None,
                "rule_versions": [v.version for v in app.state.rules.versions]}

    from kista.routers import people
    app.include_router(people.router)
    for name in ("applications", "loans", "monitoring", "rulebook"):
        try:
            mod = __import__(f"kista.routers.{name}", fromlist=["router"])
        except ModuleNotFoundError:
            continue
        app.include_router(mod.router)
    return app


app = create_app() if os.environ.get("KISTA_NO_AUTOLOAD") != "1" else None
