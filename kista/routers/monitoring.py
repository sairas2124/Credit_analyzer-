"""Monitoring (manager only). Every result is a flag for a person; nothing here changes a decision."""
from __future__ import annotations

import json
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from kista.auth import User, require
from kista.calc import monitor as M
from kista.calc.loan import emi
from kista.calc import statement as S
from kista.calc.servicing import loan_status
from kista.routers.loans import statuses_of
from kista.store import group_by, plain, rate_changes_for, today

router = APIRouter(tags=["monitoring"])
manager = require("manager")


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class HazardIn(Strict):
    district: str = Field(min_length=2, max_length=60)
    hazard: Literal["flood", "landslide", "other"]
    level: Literal["low", "medium", "high"]
    months: list[int] = Field(min_length=1, max_length=12)
    source_note: str = Field(min_length=3, max_length=300)


class StatementIn(Strict):
    csv_text: str = Field(min_length=10, max_length=3_000_000)


def _active(db):
    return db.all("SELECT l.*, b.full_name, b.district, b.visa_end, b.user_id FROM loan l JOIN borrower b ON b.id = l.borrower_id WHERE l.status = 'active' ORDER BY l.id")


@router.get("/monitoring/overdue")
def overdue(request: Request, user: User = Depends(manager)):
    rows, by_class = [], {}
    loans = _active(request.app.state.db)
    sts = statuses_of(request, loans)
    for ln in loans:
        st = sts[ln["id"]]
        c = st["classification"]
        rows.append({"loan_id": ln["id"], "full_name": ln["full_name"], "product": ln["product"], "is_example": ln["is_example"],
                     "outstanding": st["outstanding"], "overdue_days": st["overdue_days"], "overdue_amount": st["overdue_amount"],
                     "class": c["class"], "provision_rate": c["rate"], "provision": c["provision"]})
        b = by_class.setdefault(c["class"], {"class": c["class"], "loans": 0, "outstanding": 0.0, "provision": 0.0})
        b["loans"] += 1; b["outstanding"] += st["outstanding"]; b["provision"] += c["provision"]
    rows.sort(key=lambda r: -r["overdue_days"])
    rule = request.app.state.rules.for_date(today()).cite("nrb.provision.buckets")
    return {"loans": rows, "by_class": list(by_class.values()), "total_provision": round(sum(r["provision"] for r in rows), 2),
            "rule": rule, "month_basis": "1 month = 30 days (assumption)"}


@router.get("/monitoring/early-warning")
def early_warning(request: Request, user: User = Depends(manager)):
    db = request.app.state.db
    th = request.app.state.rules.for_date(today()).v("policy.early_warning")
    out = []
    loans = _active(db)
    if not loans:
        return {"loans": out, "decides": False}
    sts = statuses_of(request, loans)
    ids = [ln["id"] for ln in loans]
    apps = [ln["application_id"] for ln in loans if ln["application_id"]]
    evs = group_by(plain(db.all("SELECT * FROM payment_event WHERE loan_id = ANY(%s) ORDER BY seq", (ids,))), "loan_id")
    hzs = group_by(db.all("SELECT lower(district) AS d, hazard, level, months FROM hazard_entry ORDER BY id"), "d")
    incs = group_by(plain(db.all("SELECT application_id, kind FROM income WHERE application_id = ANY(%s) ORDER BY id", (apps,))), "application_id")
    sums = {r["application_id"]: r["summary"] for r in db.all(
        "SELECT DISTINCT ON (application_id) application_id, summary FROM statement_summary WHERE application_id = ANY(%s) ORDER BY application_id, id DESC", (apps,))}
    usess = group_by(plain(db.all("SELECT loan_id, amount, verified FROM loan_use WHERE loan_id = ANY(%s) ORDER BY id", (ids,))), "loan_id")
    for ln in loans:
        st = sts[ln["id"]]
        hz = [{k: h[k] for k in ("hazard", "level", "months")} for h in hzs.get((ln["district"] or "").lower(), [])] if ln["district"] else []
        inc = [{"kind": r["kind"]} for r in incs.get(ln["application_id"], [])]
        uses = [{"amount": u["amount"], "verified": u["verified"]} for u in usess.get(ln["id"], [])]
        flags = M.early_warning(st, plain(ln), plain({"visa_end": ln["visa_end"]}), evs.get(ln["id"], []), hz, inc,
                                sums.get(ln["application_id"]), uses, th, today())
        if flags:
            out.append({"loan_id": ln["id"], "full_name": ln["full_name"], "is_example": ln["is_example"], "flags": flags})
    return {"loans": out, "decides": False}


@router.get("/monitoring/concentration")
def concentration(request: Request, user: User = Depends(manager)):
    db = request.app.state.db
    rows = []
    loans = _active(db)
    sts = statuses_of(request, loans)
    apps = [ln["application_id"] for ln in loans if ln["application_id"]]
    cols = group_by(db.all("SELECT application_id, kind, market_value FROM collateral WHERE application_id = ANY(%s) ORDER BY market_value DESC, id", (apps,)), "application_id")
    for ln in loans:
        st = sts[ln["id"]]
        kinds = cols.get(ln["application_id"], [])
        rows.append({"outstanding": st["outstanding"], "sector": ln["sector"], "product": ln["product"],
                     "collateral": kinds[0]["kind"] if kinds else "unsecured"})
    return {"sector": M.concentration(rows, "sector"), "collateral": M.concentration(rows, "collateral"),
            "product": M.concentration(rows, "product"), "single_obligor_limit": request.app.state.rules.for_date(today()).cite("nrb.limits.single_obligor_limit")}


@router.post("/applications/{app_id}/statement", status_code=201)
def statement(request: Request, app_id: int, body: StatementIn, user: User = Depends(manager)):
    """CSV statement analysis; only the monthly summary is saved (the rows are discarded)."""
    db = request.app.state.db
    if db.one("SELECT id FROM application WHERE id = %s", (app_id,)) is None:
        raise HTTPException(404, "no such application")
    try:
        rows = S.parse(body.csv_text)
    except (ValueError, KeyError) as e:
        raise HTTPException(422, [{"loc": ["csv_text"], "type": "value_error", "msg": str(e)[:200]}])
    inc = sum(float(r["monthly_amount"]) for r in db.all("SELECT monthly_amount FROM income WHERE application_id = %s", (app_id,)))
    inst = [float(r["monthly_installment"]) for r in db.all("SELECT monthly_installment FROM obligation WHERE application_id = %s", (app_id,))]
    a = db.one("SELECT amount, annual_rate_pct, term_months FROM application WHERE id = %s", (app_id,))
    inst.append(emi(float(a["amount"]), float(a["annual_rate_pct"]), int(a["term_months"])))
    summary = S.analyse(rows, inc, inst)
    db.one("INSERT INTO statement_summary (application_id, n_rows, summary) VALUES (%s, %s, %s) RETURNING id", (app_id, len(rows), json.dumps(summary)))
    request.state.log = {"event": "statement_analysed", "rows": len(rows)}
    return summary


@router.get("/monitoring/evergreening")
def evergreening(request: Request, user: User = Depends(manager)):
    db = request.app.state.db
    loans = plain(db.all("SELECT * FROM loan ORDER BY id"))
    rules = request.app.state.rules.for_date(today())
    ev_all = plain(db.all("SELECT * FROM payment_event ORDER BY seq"))
    by_loan: dict[int, list] = {}
    for e in ev_all:
        by_loan.setdefault(e["loan_id"], []).append(e)

    rcs = rate_changes_for(db, [ln["id"] for ln in loans])

    def overdue_at(ln: dict, d: date) -> int:
        evs = [e for e in by_loan.get(ln["id"], []) if e["paid_on"] <= d]
        return loan_status(ln, rcs.get(ln["id"], []), evs, rules, d)["overdue_days"]
    verified = {k: [e for e in v if e["event"] == "manager_verified"] for k, v in by_loan.items()}
    return {"flags": M.evergreening(loans, overdue_at, verified, rules.v("policy.early_warning")), "decides": False}


@router.get("/monitoring/network")
def network(request: Request, user: User = Depends(manager)):
    db = request.app.state.db
    b = db.all("SELECT id, full_name, is_example FROM borrower ORDER BY id")
    g = db.all("SELECT g.*, a.borrower_id FROM guarantee g JOIN application a ON a.id = g.application_id")
    c = db.all("SELECT c.plot_ref, c.application_id, a.borrower_id FROM collateral c JOIN application a ON a.id = c.application_id WHERE c.plot_ref IS NOT NULL")
    return {**M.network(b, g, c), "decides": False}


@router.post("/hazards", status_code=201)
def add_hazard(request: Request, body: HazardIn, user: User = Depends(manager)):
    if not all(1 <= m <= 12 for m in body.months):
        raise HTTPException(422, [{"loc": ["months"], "type": "value_error", "msg": "months are 1-12"}])
    request.app.state.db.one("INSERT INTO hazard_entry (district, hazard, level, months, source_note, entered_by) VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
                             (body.district, body.hazard, body.level, body.months, body.source_note, user.id))
    return {"ok": True}


@router.get("/hazards")
def hazards(request: Request, user: User = Depends(manager)):
    return plain(request.app.state.db.all("SELECT id, district, hazard, level, months, source_note, entered_at FROM hazard_entry ORDER BY district, id"))


@router.get("/monitoring/hazards")
def hazard_exposure(request: Request, user: User = Depends(manager)):
    """Active loans in districts with a manual hazard entry, with seasonal-income overlap. District is
    used here only (rule 6)."""
    db = request.app.state.db
    out = []
    hzs = group_by(db.all("SELECT lower(district) AS d, hazard, level, months FROM hazard_entry ORDER BY id"), "d")
    loans = [ln for ln in _active(db) if ln["district"] and ln["district"].lower() in hzs]
    if not loans:
        return out
    sts = statuses_of(request, loans)
    apps = [ln["application_id"] for ln in loans if ln["application_id"]]
    seas = group_by(db.all("SELECT application_id, seasonal_months FROM income WHERE application_id = ANY(%s)", (apps,)), "application_id")
    for ln in loans:
        hz = [{k: h[k] for k in ("hazard", "level", "months")} for h in hzs[ln["district"].lower()]]
        season = sorted({m for r in seas.get(ln["application_id"], []) for m in (r["seasonal_months"] or [])})
        st = sts[ln["id"]]
        out.append({"loan_id": ln["id"], "full_name": ln["full_name"], "district": ln["district"], "outstanding": st["outstanding"],
                    "hazards": hz, "seasonal_income_months": season,
                    "overlap": sorted(set(season) & {m for h in hz for m in h["months"]}), "decides": False})
    return out
