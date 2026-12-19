"""Pydantic schemas. The applicant model is GENERATED from the serving bundle's training schema:
types, units, hard limits (income > 0, DTI 0-100, ...), category levels; extra="forbid"; no
protected attribute or geography field exists to be accepted."""
from __future__ import annotations

from datetime import date
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, constr, create_model

MONTH = constr(pattern=r"^(19[5-9]\d|20\d\d)-(0[1-9]|1[0-2])$")


def applicant_model(schema: dict[str, Any]) -> type[BaseModel]:
    fields: dict[str, Any] = {}
    for name, s in schema.items():
        desc = s.get("label", name) + (f" [{s['unit']}]" if s.get("unit") else "")
        if "train_p001" in s:
            desc += f"; training range {s['train_p001']:g} to {s['train_p999']:g} (outside: warning and review flag)"
        lim = {k: s[k] for k in ("gt", "ge", "le") if k in s}
        if s["type"] == "month":
            t: Any = MONTH
        elif s["type"] == "date":
            t = date
        elif s["type"] == "enum_int":
            t = Literal[tuple(s["values"])]
        elif s["type"] == "category":
            t = Literal[tuple(s["values"])]
        elif s["type"] == "integer":
            t = int
        else:
            t = float
        if s.get("required"):
            fields[name] = (t, Field(..., description=desc, **lim))
        else:
            fields[name] = (Optional[t], Field(None, description=desc, **lim))
    return create_model("Applicant", __config__=ConfigDict(extra="forbid", strict=False), **fields)


class Reason(BaseModel):
    feature: str
    group: str
    text: str
    shap_log_odds: float


class Prediction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_id: str
    model_version: str
    pd: float
    pd_raw_model: float
    score: float
    band: Literal["Low", "Medium", "High"]
    decision: Literal["approve", "refer", "decline"]
    referral_reason: Optional[str]
    referral_reasons_all: list[str]
    committee_queue: Optional[str]
    due_date: Optional[str] = None
    reasons_raise: list[Reason]
    reasons_lower: list[Reason]
    applicant_sentence: str
    affordability_status: Literal["ok", "stretched", "unaffordable", "not_assessable"]
    payment_to_income_pct: Optional[float]
    reliability: Literal["normal", "review"]
    calibration_status: str
    feature_tier: Literal["A"]
    data_staleness_warning: Optional[str]
    sicr_flag: Literal["not_assessed"]
    expected_loss: dict[str, Any]
    regulatory: dict[str, Any]
    warnings: list[str]
    pd_interval: None
    disclaimer: str
    shap_log_odds: Optional[dict[str, float]] = None
    shap_base_log_odds: Optional[float] = None


class BatchResult(BaseModel):
    request_id: str
    rows: int
    results: list[dict[str, Any]]
    errors: list[dict[str, Any]]


class WhatIfRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    applicant: dict[str, Any]
    feature: str
    value: Any


class ResolveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    final_decision: Literal["approve", "decline"]
    rationale: str = Field(..., min_length=20, max_length=2000, description="Mandatory written rationale")
    reviewer_id: constr(pattern=r"^[A-Za-z0-9_-]{3,40}$") = Field(..., description="Pseudonymous reviewer ID, never a name")
    correction: bool = Field(False, description="True to append a correction row to an already-resolved referral")


# ---- response models (Phase 10B: the React app generates its TypeScript types from these) ----
class Health(BaseModel):
    status: str
    model_version: str
    bundle_status: str


class DataAsOf(BaseModel):
    latest_issue_month: str
    retrieved: str
    note: str


class ModelInfo(BaseModel):
    model_config = ConfigDict(extra="allow")
    model_version: str
    model_name: str
    status: str
    built_utc: str
    metrics_test: dict[str, Any]
    break_even_pd: float
    margin_of_safety: float
    approve_pd_max: float
    bands_pd_from: dict[str, float]
    regulatory_mode: str
    compliance_claim: str
    validation: str
    pd_interval: str
    known_weaknesses: list[str]
    feature_schema: dict[str, dict[str, Any]]
    data_as_of: DataAsOf
    tier_b_available: bool
    monitoring_thresholds: dict[str, Any]
    disclaimer: str


class ImportanceRow(BaseModel):
    feature: str
    label: str
    group: str
    mean_abs_shap: float
    rank_gain: Optional[float] = None
    rank_permutation_auc_drop_validation: Optional[float] = None


class FeatureImportance(BaseModel):
    source: str
    features: list[ImportanceRow]


class WhatIfResult(BaseModel):
    request_id: str
    model_version: str
    feature: str
    pd_before: float
    pd_after: float
    pd_change: float
    score_before: float
    score_after: float
    decision_before: str
    decision_after: str
    band_before: str
    band_after: str
    warning: str
    disclaimer: str


class PolicySimulation(BaseModel):
    model_config = ConfigDict(extra="allow")
    label: str
    approval_rate: float
    bad_rate_approved: float


class Referral(BaseModel):
    """One referral, folded from the append-only decision_log (stored values are text)."""
    seq: int
    ts_utc: str
    event: str
    request_id: str
    status: Literal["open", "resolved"]
    history: list[int]
    model_version: Optional[str] = None
    model_decision: Optional[str] = None
    score_only_recommendation: Optional[str] = None
    final_decision: Optional[str] = None
    referral_reason: Optional[str] = None
    referral_reasons_all: Optional[str] = None
    committee_queue: Optional[str] = None
    due_date: Optional[str] = None
    band: Optional[str] = None
    pd: Optional[str] = None
    score: Optional[str] = None
    reason_features: Optional[str] = None
    reviewer_role: Optional[str] = None
    reviewer_id: Optional[str] = None
    rationale: Optional[str] = None
    overridden: Optional[str] = None
    resolved_ts_utc: Optional[str] = None


class ReferralList(BaseModel):
    count: int
    referrals: list[Referral]


class ReferralDetail(Referral):
    log_rows: list[dict[str, Any]]
