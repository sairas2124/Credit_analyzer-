"""Operational log: one JSON line per request with ONLY request_id, endpoint, status, model version,
decision, band and latency. Never bodies, never raw feature values, never exception messages."""
from __future__ import annotations

import json
import logging
from pathlib import Path

ALLOWED = {"request_id", "endpoint", "status", "model_version", "decision", "band", "latency_ms", "event", "error_type", "rows"}
_logger = logging.getLogger("credit_api")


def setup(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    _logger.setLevel(logging.INFO)
    _logger.propagate = True
    if not any(isinstance(h, logging.FileHandler) and Path(h.baseFilename) == path.resolve() for h in _logger.handlers):
        h = logging.FileHandler(path)
        h.setFormatter(logging.Formatter("%(message)s"))
        _logger.addHandler(h)


def log(**fields) -> None:
    bad = set(fields) - ALLOWED
    if bad:
        raise ValueError(f"field not allowed in the log: {sorted(bad)}")
    _logger.info(json.dumps(fields, default=str))
