"""Business layer: validation, scoring through src/predict.py, referral recording."""
from __future__ import annotations

import uuid
from typing import Any

from pydantic import ValidationError

from src.predict import Predictor


def new_request_id() -> str:
    return uuid.uuid4().hex


def clean_errors(e: ValidationError | list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Validation errors WITHOUT the submitted values (no 'input', no 'ctx', extra-field names masked)."""
    errs = e.errors() if isinstance(e, ValidationError) else e
    out = []
    for x in errs:
        loc = list(x.get("loc", ()))
        if x.get("type") == "extra_forbidden" and loc:
            loc[-1] = "<extra field not allowed>"
        out.append({"loc": [str(l) for l in loc], "type": x.get("type"), "msg": str(x.get("msg", ""))[:200]})
    return out


class ScoringService:
    def __init__(self, predictor: Predictor, applicant_model, decisions, disclaimer: str) -> None:
        self.p, self.model, self.log, self.disclaimer = predictor, applicant_model, decisions, disclaimer

    def validate(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self.model.model_validate(payload).model_dump(mode="json")

    def score(self, recs: list[dict[str, Any]], mode: str | None, explain: bool = False, record: bool = True) -> list[dict[str, Any]]:
        out = self.p.predict(recs, mode=mode, explain=explain)
        for r in out:
            r["request_id"] = new_request_id()
            r["disclaimer"] = self.disclaimer
            if record:
                r["due_date"] = self.log.record_prediction(r["request_id"], r, self.p.be, self.p.cfg["referral"]["due_business_days"])
        return out
