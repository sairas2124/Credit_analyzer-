"""Business layer: validation, scoring through src/predict.py, referral recording."""
from __future__ import annotations

import uuid
from typing import Any

from pydantic import ValidationError

from api.services.errors import clean_errors, new_request_id  # noqa: F401 (re-exported)
from src.predict import Predictor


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
