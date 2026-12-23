"""Applications (manager only): enter, check CIB, assess, analyse, what-if, refer, override, disburse.
Every recorded decision goes to the append-only decision_log with its reasons and the rules applied."""
from __future__ import annotations

import json
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from kista.auth import User, require
from kista.calc import loan as L
from kista.calc import tools as T
from kista.calc.assess import BUSINESS, assess, business_analysis, working_capital_limit
from kista.calc.fmt import both_dates, to_bs
from kista.store import application_input, latest_decision, plain

router = APIRouter(tags=["applications"])
manager = require("manager")


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class IncomeIn(Strict):
    kind: Literal["salary", "business", "remittance", "rental", "agriculture", "pension", "other"]
    monthly_amount: float = Field(ge=0, le=1e9)
    basis: Literal["declared", "verified"]
    evidence: str | None = Field(None, max_length=200)
    seasonal_months: list[int] | None = Field(None, max_length=12)


class ObligationIn(Strict):
    lender: str | None = Field(None, max_length=120)
    kind: Literal["home_property", "other_installment", "business", "credit_card"]
    monthly_installment: float = Field(ge=0, le=1e9)
    outstanding: float | None = Field(None, ge=0)
    source: Literal["declared", "cib", "statement"]
    opened_on: date | None = None


class CollateralIn(Strict):
    kind: Literal["land", "house_land", "apartment", "vehicle", "fixed_deposit", "other"]
    market_value: float = Field(ge=0, le=1e11)
    valuation_date: date | None = None
    valuer: str | None = Field(None, max_length=120)
    district: str | None = Field(None, max_length=60)
    plot_ref: str | None = Field(None, max_length=80)


class GuaranteeIn(Strict):
    guarantor_name: str = Field(min_length=2, max_length=120)
    guarantor_borrower_id: int | None = None
    amount: float | None = Field(None, ge=0)


class BusinessIn(Strict):
    annual_cash_for_debt: float | None = None
    existing_annual_debt_service: float | None = None
    current_assets: float | None = None
    current_liabilities: float | None = None
    total_debt: float | None = None
    equity: float | None = None
    net_profit: float | None = None


class ApplicationIn(Strict):
    borrower_id: int
    product: Literal["home_first", "home_other", "vehicle", "working_capital", "business_term", "personal"]
    amount: float = Field(gt=0, le=1e11)
    annual_rate_pct: float = Field(ge=0, lt=100)
    term_months: int = Field(gt=0, le=600)
    purpose: str | None = Field(None, max_length=200)
    property_value: float | None = Field(None, gt=0)
    floor_area_sqft: float | None = Field(None, gt=0)
    vehicle_kind: Literal["private", "private_ev", "large_public_ev", "other_public"] | None = None
    vehicle_value: float | None = Field(None, gt=0)
    annual_sales: float | None = Field(None, ge=0)
    is_manufacturing: bool = False
    business: BusinessIn = BusinessIn()
    application_date: date | None = None
    is_example: bool = False
    incomes: list[IncomeIn] = Field(default_factory=list, max_length=20)
    obligations: list[ObligationIn] = Field(default_factory=list, max_length=30)
    collateral: list[CollateralIn] = Field(default_factory=list, max_length=20)
    guarantees: list[GuaranteeIn] = Field(default_factory=list, max_length=10)


class CibIn(Strict):
    checked_on: date
    report_ref: str | None = Field(None, max_length=80)
    cib_status: Literal["clear", "adverse", "not_found", "not_checked"]
    blacklist_status: Literal["not_listed", "listed", "not_checked"]
    notes: str | None = Field(None, max_length=500)


class WhatIfIn(Strict):
    changes: dict[str, float]


class ResolveIn(Strict):
    outcome: Literal["approve", "decline"]
    rationale: str = Field(min_length=10, max_length=1000)


class OverrideIn(Strict):
    outcome: Literal["approve", "refer", "decline"]
    reason: str = Field(min_length=10, max_length=1000)


class LaterOutcomeIn(Strict):
    later_outcome: Literal["performing", "overdue", "restructured", "closed_repaid", "written_off"]
    note: str | None = Field(None, max_length=500)


class DisburseIn(Strict):
    disbursed_on: date
    first_due_date: date


def _rules(request: Request, inp: dict):
    return request.app.state.rules.for_date(inp["application_date"])


@router.post("/applications", status_code=201)
def create_application(request: Request, body: ApplicationIn, user: User = Depends(manager)):
    db = request.app.state.db
    if db.one("SELECT id FROM borrower WHERE id = %s", (body.borrower_id,)) is None:
        raise HTTPException(404, "no such borrower")
    for i in body.incomes:
        if i.seasonal_months and not all(1 <= m <= 12 for m in i.seasonal_months):
            raise HTTPException(422, [{"loc": ["incomes", "seasonal_months"], "type": "value_error", "msg": "months are 1-12"}])
    d = body.model_dump(exclude={"incomes", "obligations", "collateral", "guarantees"})
    d["business"] = json.dumps({k: v for k, v in d["business"].items() if v is not None})
    d["application_date"] = d["application_date"] or date.today()
    with db.conn() as c:
        aid = c.execute(f"INSERT INTO application ({', '.join(d)}, created_by) VALUES ({', '.join(['%s'] * len(d))}, %s) RETURNING id",
                        (*d.values(), user.id)).fetchone()["id"]
        for table, rows in (("income", body.incomes), ("obligation", body.obligations), ("collateral", body.collateral), ("guarantee", body.guarantees)):
            for r in rows:
                x = r.model_dump()
                c.execute(f"INSERT INTO {table} (application_id, {', '.join(x)}) VALUES (%s, {', '.join(['%s'] * len(x))})", (aid, *x.values()))
    request.state.log = {"event": "application_created"}
    return {"application_id": aid}


@router.get("/applications")
def list_applications(request: Request, user: User = Depends(manager)):
    db = request.app.state.db
    rows = plain(db.all("""SELECT a.id, a.borrower_id, b.full_name, a.product, a.amount, a.term_months, a.application_date, a.is_example, b.district,
                                  d.outcome, l.id AS loan_id
                           FROM application a JOIN borrower b ON b.id = a.borrower_id
                           LEFT JOIN LATERAL (SELECT outcome FROM decision_log WHERE application_id = a.id
                                              AND event IN ('decision', 'override', 'referral_resolved') ORDER BY seq DESC LIMIT 1) d ON true
                           LEFT JOIN LATERAL (SELECT id FROM loan WHERE application_id = a.id ORDER BY id LIMIT 1) l ON true
                           ORDER BY a.id DESC"""))
    for r in rows:
        r["application_date_bs"] = to_bs(r["application_date"])
    return rows


@router.get("/applications/{app_id}")
def get_application(request: Request, app_id: int, user: User = Depends(manager)):
    db = request.app.state.db
    a = plain(db.one("SELECT * FROM application WHERE id = %s", (app_id,)))
    if a is None:
        raise HTTPException(404, "no such application")
    a["borrower"] = plain(db.one("SELECT id, full_name, date_of_birth, district, occupation, sector, employment_end, visa_end, lease_end, is_example FROM borrower WHERE id = %s", (a["borrower_id"],)))
    for t in ("income", "obligation", "collateral", "guarantee", "cib_check"):
        a[t] = plain(db.all(f"SELECT * FROM {t} WHERE application_id = %s ORDER BY id", (app_id,)))
    a["decisions"] = plain(db.all("SELECT d.*, u.display_name AS actor_name FROM decision_log d LEFT JOIN app_user u ON u.id = d.actor WHERE d.application_id = %s ORDER BY d.seq", (app_id,)))
    a["loan_id"] = (db.one("SELECT id FROM loan WHERE application_id = %s", (app_id,)) or {}).get("id")
    return a


@router.post("/applications/{app_id}/cib", status_code=201)
def enter_cib(request: Request, app_id: int, body: CibIn, user: User = Depends(manager)):
    application_input(request.app.state.db, app_id)
    request.app.state.db.one("INSERT INTO cib_check (application_id, checked_on, report_ref, cib_status, blacklist_status, notes, entered_by) "
                             "VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id", (app_id, *body.model_dump().values(), user.id))
    request.state.log = {"event": "cib_entered"}
    return {"ok": True}


def full_analysis(request: Request, app_id: int) -> dict:
    db = request.app.state.db
    inp = application_input(db, app_id)
    rules = _rules(request, inp)
    res = assess(inp, rules)
    first_due = L.add_months(inp["application_date"], 1)
    sch = L.schedule(inp["amount"], inp["annual_rate_pct"], inp["term_months"], first_due)
    out = {**res, "application_id": app_id, "application_date": both_dates(inp["application_date"]),
           "schedule_preview": {**{k: v for k, v in sch.items() if k != "rows"}, "rows": sch["rows"][:12], "first_due": both_dates(first_due)},
           "offers": T.offers(inp, rules), "stress": T.stress(inp, rules), "trap": T.trap_rates(inp, rules),
           "collateral": T.realisable(inp["collateral"], rules, inp["annual_rate_pct"], inp["amount"]),
           "documents": T.next_documents(inp, res),
           "business": business_analysis(inp) if inp["product"] in BUSINESS else None,
           "working_capital": working_capital_limit(inp, rules) if inp["product"] == "working_capital" else None,
           "in_force": latest_decision(db, app_id), "disclaimer": request.app.state.disclaimer}
    return plain(out)


@router.get("/applications/{app_id}/analysis")
def analysis(request: Request, app_id: int, user: User = Depends(manager)):
    """Everything the manager needs, computed now; nothing is recorded (use POST .../assess for that)."""
    return full_analysis(request, app_id)


@router.post("/applications/{app_id}/assess", status_code=201)
def record_assessment(request: Request, app_id: int, user: User = Depends(manager)):
    db = request.app.state.db
    inp = application_input(db, app_id)
    res = assess(inp, _rules(request, inp))
    reasons = [{k: r[k] for k in ("id", "status", "en", "ne")} for r in res["reasons"]]
    with db.conn() as c:
        seq = c.execute("INSERT INTO decision_log (event, application_id, rule_version, outcome, reasons, rules_applied, actor) "
                        "VALUES ('decision', %s, %s, %s, %s, %s, %s) RETURNING seq",
                        (app_id, res["rule_version"], res["outcome"], json.dumps(reasons), json.dumps(res["rules_applied"]), user.id)).fetchone()["seq"]
        if res["outcome"] == "refer":
            c.execute("INSERT INTO decision_log (event, application_id, rule_version, outcome, reasons, ref_seq, actor) "
                      "VALUES ('referral_opened', %s, %s, 'refer', %s, %s, %s)",
                      (app_id, res["rule_version"], json.dumps([r for r in reasons if r["status"] == "refer"]), seq, user.id))
    request.state.log = {"event": "decision_recorded", "decision": res["outcome"]}
    return {"seq": seq, "outcome": res["outcome"], "rule_version": res["rule_version"]}


@router.post("/applications/{app_id}/what-if")
def what_if(request: Request, app_id: int, body: WhatIfIn, user: User = Depends(manager)):
    inp = application_input(request.app.state.db, app_id)
    try:
        out = T.what_if(inp, _rules(request, inp), body.changes)
    except ValueError as e:
        raise HTTPException(422, [{"loc": ["changes"], "type": "value_error", "msg": str(e)}])
    except Exception:
        raise HTTPException(422, [{"loc": ["changes"], "type": "value_error", "msg": "values out of range"}])
    return plain(out)


@router.get("/applications/{app_id}/schedule")
def application_schedule(request: Request, app_id: int, user: User = Depends(manager)):
    inp = application_input(request.app.state.db, app_id)
    first_due = L.add_months(inp["application_date"], 1)
    s = L.schedule(inp["amount"], inp["annual_rate_pct"], inp["term_months"], first_due)
    for r in s["rows"]:
        r["due_bs"] = both_dates(date.fromisoformat(r["due_date"]))["bs"]
    return s


# ---------- referral queue (same event model as api/services/referrals.py) ----------
@router.get("/referrals")
def referrals(request: Request, status: Literal["open", "resolved"] | None = None, user: User = Depends(manager)):
    db = request.app.state.db
    rows = plain(db.all("""SELECT d.seq, d.ts, d.application_id, d.reasons, b.full_name, a.product, a.amount, a.is_example
                           FROM decision_log d JOIN application a ON a.id = d.application_id JOIN borrower b ON b.id = a.borrower_id
                           WHERE d.event = 'referral_opened' ORDER BY d.seq"""))
    resolved = {r["ref_seq"]: r for r in plain(db.all("SELECT ref_seq, outcome, rationale, actor, ts FROM decision_log WHERE event = 'referral_resolved'"))}
    out = []
    for r in rows:
        res = resolved.get(r["seq"])
        r.update(status="resolved" if res else "open", resolution=res)
        if status is None or r["status"] == status:
            out.append(r)
    return out


@router.post("/referrals/{seq}/resolve", status_code=201)
def resolve(request: Request, seq: int, body: ResolveIn, user: User = Depends(manager)):
    db = request.app.state.db
    ref = db.one("SELECT application_id FROM decision_log WHERE seq = %s AND event = 'referral_opened'", (seq,))
    if ref is None:
        raise HTTPException(404, "no such referral")
    if db.one("SELECT seq FROM decision_log WHERE ref_seq = %s AND event = 'referral_resolved'", (seq,)):
        raise HTTPException(409, "already resolved; use an override to change the outcome")
    db.one("INSERT INTO decision_log (event, application_id, outcome, ref_seq, rationale, actor) VALUES ('referral_resolved', %s, %s, %s, %s, %s) RETURNING seq",
           (ref["application_id"], body.outcome, seq, body.rationale, user.id))
    request.state.log = {"event": "referral_resolved", "decision": body.outcome}
    return {"ok": True}


# ---------- overrides with reason, and their later outcome ----------
@router.post("/decisions/{seq}/override", status_code=201)
def override(request: Request, seq: int, body: OverrideIn, user: User = Depends(manager)):
    db = request.app.state.db
    d = db.one("SELECT application_id, outcome FROM decision_log WHERE seq = %s AND event IN ('decision', 'referral_resolved')", (seq,))
    if d is None:
        raise HTTPException(404, "no decision with that seq")
    if d["outcome"] == body.outcome:
        raise HTTPException(409, "the override must change the outcome")
    row = db.one("INSERT INTO decision_log (event, application_id, outcome, ref_seq, rationale, actor) VALUES ('override', %s, %s, %s, %s, %s) RETURNING seq",
                 (d["application_id"], body.outcome, seq, body.reason, user.id))
    request.state.log = {"event": "override", "decision": body.outcome}
    return {"seq": row["seq"]}


@router.post("/overrides/{seq}/outcome", status_code=201)
def override_outcome(request: Request, seq: int, body: LaterOutcomeIn, user: User = Depends(manager)):
    db = request.app.state.db
    o = db.one("SELECT application_id FROM decision_log WHERE seq = %s AND event = 'override'", (seq,))
    if o is None:
        raise HTTPException(404, "no override with that seq")
    db.one("INSERT INTO decision_log (event, application_id, ref_seq, later_outcome, rationale, actor) VALUES ('override_outcome', %s, %s, %s, %s, %s) RETURNING seq",
           (o["application_id"], seq, body.later_outcome, body.note, user.id))
    return {"ok": True}


@router.get("/overrides")
def overrides(request: Request, user: User = Depends(manager)):
    db = request.app.state.db
    rows = plain(db.all("""SELECT o.seq, o.ts, o.application_id, o.outcome, o.rationale AS reason, o.actor, d.outcome AS rules_outcome
                           FROM decision_log o JOIN decision_log d ON d.seq = o.ref_seq WHERE o.event = 'override' ORDER BY o.seq"""))
    later = {}
    for r in plain(db.all("SELECT ref_seq, later_outcome, ts FROM decision_log WHERE event = 'override_outcome' ORDER BY seq")):
        later[r["ref_seq"]] = r
    for r in rows:
        r["later"] = later.get(r["seq"])
    return rows


@router.post("/applications/{app_id}/disburse", status_code=201)
def disburse(request: Request, app_id: int, body: DisburseIn, user: User = Depends(manager)):
    """Record that the bank disbursed (outside the app; no money moves here). Needs an approve in force."""
    db = request.app.state.db
    d = latest_decision(db, app_id)
    if d is None or d["outcome"] != "approve":
        raise HTTPException(409, "the outcome in force is not approve")
    if body.first_due_date <= body.disbursed_on:
        raise HTTPException(422, [{"loc": ["first_due_date"], "type": "value_error", "msg": "first due date must be after disbursement"}])
    if db.one("SELECT id FROM loan WHERE application_id = %s", (app_id,)):
        raise HTTPException(409, "already disbursed")
    a = db.one("SELECT a.*, b.sector FROM application a JOIN borrower b ON b.id = a.borrower_id WHERE a.id = %s", (app_id,))
    row = db.one("""INSERT INTO loan (application_id, borrower_id, product, sector, principal, annual_rate_pct, term_months, disbursed_on, first_due_date, is_example, created_by)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
                 (app_id, a["borrower_id"], a["product"], a["sector"], a["amount"], a["annual_rate_pct"], a["term_months"], body.disbursed_on,
                  body.first_due_date, a["is_example"], user.id))
    request.state.log = {"event": "loan_recorded"}
    return {"loan_id": row["id"]}
