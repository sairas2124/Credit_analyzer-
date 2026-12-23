"""Shared by the US API and KistaSathi: request ids and validation errors without submitted values."""
from __future__ import annotations

import uuid
from typing import Any

from pydantic import ValidationError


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
