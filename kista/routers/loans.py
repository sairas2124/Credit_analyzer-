"""Loans and the borrower view. A borrower sees ONLY their own loans (others return 404). No money
moves: the borrower confirms a payment they made at the bank; a manager verifies it."""
from __future__ import annotations

from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from kista.auth import User, current_user, require
from kista.calc import loan as L
from kista.calc.fmt import to_bs
from kista.calc.servicing import loan_status
from kista.store import group_by, plain, rate_changes, rate_changes_for, today

router = APIRouter(tags=["loans"])
manager = require("manager")


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PaymentIn(Strict):
    instalment_no: int = Field(gt=0)
    amount: float = Field(gt=0, le=1e10)
    paid_on: date
    reference: str | None = Field(None, max_length=80)


class VerifyIn(Strict):
    result: Literal["verified", "rejected"]
    amount: float = Field(ge=0, le=1e10)
    paid_on: date
    reference: str | None = Field(None, max_length=80)


class RateChangeIn(Strict):
    effective_date: date
    new_rate_pct: float = Field(ge=0, lt=100)
    new_instalment: float = Field(gt=0)


class UseIn(Strict):
    declared_purpose: str = Field(min_length=3, max_length=200)
    amount: float = Field(gt=0)
    evidence: str | None = Field(None, max_length=200)
    verified: bool = False


def loan_for(request: Request, user: User, loan_id: int) -> dict:
    db = request.app.state.db
    ln = db.one("SELECT l.*, b.user_id FROM loan l JOIN borrower b ON b.id = l.borrower_id WHERE l.id = %s", (loan_id,))
    if ln is None or (user.role == "borrower" and ln["user_id"] != user.id):
        raise HTTPException(404, "no such loan")
    return ln


def statuses_of(request: Request, loans: list[dict], as_of: date | None = None) -> dict[int, dict]:
    """Status of many loans with two queries in all (not two per loan)."""
    if not loans:
        return {}
    db = request.app.state.db
    ids = [ln["id"] for ln in loans]
    ev = group_by(plain(db.all("SELECT * FROM payment_event WHERE loan_id = ANY(%s) ORDER BY seq", (ids,))), "loan_id")
    rc = rate_changes_for(db, ids)
    rules = request.app.state.rules.for_date(as_of or today())
    return {ln["id"]: loan_status(plain(ln), rc.get(ln["id"], []), ev.get(ln["id"], []), rules, as_of or today()) for ln in loans}


def status_of(request: Request, ln: dict, as_of: date | None = None) -> dict:
    return statuses_of(request, [ln], as_of)[ln["id"]]


@router.get("/loans")
def list_loans(request: Request, user: User = Depends(current_user)):
    db = request.app.state.db
    q = "SELECT l.*, b.full_name, b.user_id FROM loan l JOIN borrower b ON b.id = l.borrower_id"
    rows = db.all(q + (" WHERE b.user_id = %s ORDER BY l.id" if user.role == "borrower" else " ORDER BY l.id"),
                  (user.id,) if user.role == "borrower" else None)
    out, sts = [], statuses_of(request, rows)
    for ln in rows:
        st = sts[ln["id"]]
        out.append({"id": ln["id"], "full_name": ln["full_name"], "product": ln["product"], "principal": float(ln["principal"]),
                    "annual_rate_pct": float(ln["annual_rate_pct"]), "outstanding": st["outstanding"], "overdue_days": st["overdue_days"],
                    "class": st["classification"]["class"], "next_due": st["next_due"], "is_example": ln["is_example"],
                    "alerts": len([a for a in st["alerts"] if a["kind"] in ("red", "warning")])})
    return out


@router.get("/loans/{loan_id}")
def get_loan(request: Request, loan_id: int, user: User = Depends(current_user)):
    ln = loan_for(request, user, loan_id)
    st = status_of(request, ln)
    st["loan"] = {k: plain(ln[k]) for k in ("id", "product", "principal", "annual_rate_pct", "term_months", "disbursed_on", "first_due_date", "status", "is_example")}
    st["loan"]["disbursed_on_bs"] = to_bs(ln["disbursed_on"])
    return st


@router.get("/loans/{loan_id}/prepayment")
def prepayment(request: Request, loan_id: int, lump_sum: float = Query(gt=0, le=1e11), user: User = Depends(current_user)):
    ln = loan_for(request, user, loan_id)
    st = status_of(request, ln)
    paid = len([r for r in st["schedule"]["rows"] if r["state"] == "paid"])
    n = int(ln["term_months"])
    if paid >= n:
        raise HTTPException(409, "no instalments left")
    if rate_changes(request.app.state.db, loan_id):
        rate = st["schedule"]["rows"][paid]["rate_pct"]
        bal = st["outstanding"]
        p = L.prepayment(bal, rate, n - paid, 0, lump_sum)
    else:
        p = L.prepayment(float(ln["principal"]), float(ln["annual_rate_pct"]), n, paid, lump_sum)
    return {**p, "after_instalment": paid, "note": "Estimate at the current rate; the bank may charge a prepayment fee (not included)."}


@router.post("/loans/{loan_id}/payments", status_code=201)
def confirm_payment(request: Request, loan_id: int, body: PaymentIn, user: User = Depends(current_user)):
    ln = loan_for(request, user, loan_id)
    if body.instalment_no > int(ln["term_months"]) + 600:
        raise HTTPException(422, [{"loc": ["instalment_no"], "type": "value_error", "msg": "no such instalment"}])
    if body.paid_on > today():
        raise HTTPException(422, [{"loc": ["paid_on"], "type": "value_error", "msg": "payment date is in the future"}])
    request.app.state.db.one("INSERT INTO payment_event (loan_id, instalment_no, event, amount, paid_on, reference, actor) VALUES (%s, %s, 'borrower_confirmed', %s, %s, %s, %s) RETURNING seq",
                             (loan_id, body.instalment_no, body.amount, body.paid_on, body.reference, user.id))
    request.state.log = {"event": "payment_confirmed"}
    return {"ok": True, "status": "pending verification by the bank"}


@router.post("/loans/{loan_id}/payments/{instalment_no}/verify", status_code=201)
def verify_payment(request: Request, loan_id: int, instalment_no: int, body: VerifyIn, user: User = Depends(manager)):
    loan_for(request, user, loan_id)
    ev = "manager_verified" if body.result == "verified" else "manager_rejected"
    request.app.state.db.one("INSERT INTO payment_event (loan_id, instalment_no, event, amount, paid_on, reference, actor) VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING seq",
                             (loan_id, instalment_no, ev, body.amount, body.paid_on, body.reference, user.id))
    request.state.log = {"event": ev}
    return {"ok": True}


@router.get("/my/alerts")
def my_alerts(request: Request, user: User = Depends(require("borrower"))):
    db = request.app.state.db
    out = []
    loans = db.all("SELECT l.*, b.user_id FROM loan l JOIN borrower b ON b.id = l.borrower_id WHERE b.user_id = %s ORDER BY l.id", (user.id,))
    sts = statuses_of(request, loans)
    for ln in loans:
        for a in sts[ln["id"]]["alerts"]:
            out.append({"loan_id": ln["id"], **a})
    order = {"red": 0, "warning": 1, "reminder": 2}
    return sorted(out, key=lambda a: order.get(a["kind"], 3))


@router.post("/loans/{loan_id}/rate-changes", status_code=201)
def add_rate_change(request: Request, loan_id: int, body: RateChangeIn, user: User = Depends(manager)):
    loan_for(request, user, loan_id)
    request.app.state.db.one("INSERT INTO rate_change (loan_id, effective_date, new_rate_pct, new_instalment, entered_by) VALUES (%s, %s, %s, %s, %s) RETURNING id",
                             (loan_id, body.effective_date, body.new_rate_pct, body.new_instalment, user.id))
    ln = loan_for(request, user, loan_id)
    return {"rate_rise_flags": status_of(request, ln)["rate_rise_flags"]}


@router.post("/loans/{loan_id}/use", status_code=201)
def add_use(request: Request, loan_id: int, body: UseIn, user: User = Depends(manager)):
    loan_for(request, user, loan_id)
    request.app.state.db.one("INSERT INTO loan_use (loan_id, declared_purpose, amount, evidence, verified, entered_by) VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
                             (loan_id, body.declared_purpose, body.amount, body.evidence, body.verified, user.id))
    return {"ok": True}


@router.get("/loans/{loan_id}/use")
def list_use(request: Request, loan_id: int, user: User = Depends(manager)):
    ln = loan_for(request, user, loan_id)
    rows = plain(request.app.state.db.all("SELECT declared_purpose, amount, evidence, verified, entered_at FROM loan_use WHERE loan_id = %s ORDER BY id", (loan_id,)))
    v = sum(r["amount"] for r in rows if r["verified"])
    return {"principal": float(ln["principal"]), "verified_use": v, "verified_share": v / float(ln["principal"]), "entries": rows}
