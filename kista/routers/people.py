"""Who is logged in, consent, borrower records and login links. Managers enter data; a borrower can
only read their own record and loans. Consent is recorded before any borrower data is entered."""
from __future__ import annotations

from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from kista.auth import User, current_user, require

router = APIRouter(tags=["people"])
TERMS_VERSION = "kista-terms-2026-12-v1"

# Fields that must never be stored or used (rule 6). A request carrying one is refused (422).
FORBIDDEN = {"caste", "religion", "gender", "sex", "surname", "ethnicity", "marital_status"}


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ConsentIn(Strict):
    given_by_name: str = Field(min_length=2, max_length=120)
    method: Literal["signed_paper", "in_app"]
    purposes: list[Literal["credit_assessment", "loan_servicing", "cib_check", "reminders"]] = Field(min_length=1)
    accepted_terms_version: str


class BorrowerIn(Strict):
    consent_id: int
    full_name: str = Field(min_length=2, max_length=120)
    date_of_birth: date | None = None
    district: str | None = Field(None, max_length=60)
    occupation: str | None = Field(None, max_length=80)
    sector: str | None = Field(None, max_length=60)
    employment_end: date | None = None
    visa_end: date | None = None
    lease_end: date | None = None
    is_example: bool = False


class LinkIn(Strict):
    email: str = Field(min_length=3, max_length=200)
    display_name: str = Field(min_length=2, max_length=120)


@router.get("/me")
def me(request: Request, user: User = Depends(current_user)):
    out = {"id": user.id, "role": user.role, "name": user.name, "terms_version": TERMS_VERSION}
    if user.role == "borrower":
        b = request.app.state.db.one("SELECT id FROM borrower WHERE user_id = %s", (user.id,))
        out["borrower_id"] = b["id"] if b else None
    return out


@router.get("/terms")
def terms():
    return {"version": TERMS_VERSION, "purposes": ["credit_assessment", "loan_servicing", "cib_check", "reminders"],
            "text_en": ("Your information is used only to assess and service your loan. It stays with the bank "
                        "(banking secrecy). It is not sold or shared, except for the CIB check you agree to. You may "
                        "ask to see what is held about you. No money moves through this app."),
            "text_ne": ("तपाईंको जानकारी तपाईंको कर्जा मूल्याङ्कन र सेवाका लागि मात्र प्रयोग हुन्छ। यो बैंकमै रहन्छ "
                        "(बैंकिङ गोपनीयता)। तपाईंले सहमति दिनुभएको CIB जाँच बाहेक यो बेचिँदैन वा बाँडिँदैन। "
                        "तपाईंबारे राखिएको जानकारी हेर्न माग्न सक्नुहुन्छ। यो एपबाट पैसा सर्दैन।")}


@router.post("/consents", status_code=201)
def record_consent(request: Request, body: ConsentIn, user: User = Depends(require("manager"))):
    if body.accepted_terms_version != TERMS_VERSION:
        raise HTTPException(409, f"terms changed: show version {TERMS_VERSION} and record consent again")
    row = request.app.state.db.one(
        "INSERT INTO consent (terms_version, purposes, given_by_name, method, recorded_by) VALUES (%s, %s, %s, %s, %s) RETURNING id, recorded_at",
        (TERMS_VERSION, list(body.purposes), body.given_by_name, body.method, user.id))
    request.state.log = {"event": "consent_recorded"}
    return {"consent_id": row["id"], "recorded_at": row["recorded_at"].isoformat(), "terms_version": TERMS_VERSION}


@router.post("/borrowers", status_code=201)
def create_borrower(request: Request, body: BorrowerIn, user: User = Depends(require("manager"))):
    db = request.app.state.db
    if db.one("SELECT id FROM consent WHERE id = %s", (body.consent_id,)) is None:
        raise HTTPException(409, "record consent first (POST /consents); no borrower data is stored without it")
    if db.one("SELECT id FROM borrower WHERE consent_id = %s", (body.consent_id,)):
        raise HTTPException(409, "this consent is already used by another borrower record")
    d = body.model_dump()
    row = db.one(f"INSERT INTO borrower ({', '.join(d)}, created_by) VALUES ({', '.join(['%s'] * len(d))}, %s) RETURNING id",
                 (*d.values(), user.id))
    request.state.log = {"event": "borrower_created"}
    return {"borrower_id": row["id"]}


@router.get("/borrowers")
def list_borrowers(request: Request, user: User = Depends(require("manager"))):
    return request.app.state.db.all("SELECT id, full_name, district, occupation, sector, is_example, user_id IS NOT NULL AS has_login, created_at FROM borrower ORDER BY id")


def borrower_for(request: Request, user: User, borrower_id: int) -> dict:
    """The borrower row if this user may see it: managers see all, a borrower only their own (else 404)."""
    b = request.app.state.db.one("SELECT * FROM borrower WHERE id = %s", (borrower_id,))
    if b is None or (user.role == "borrower" and b["user_id"] != user.id):
        raise HTTPException(404, "no such borrower")
    return b


@router.get("/borrowers/{borrower_id}")
def get_borrower(request: Request, borrower_id: int, user: User = Depends(current_user)):
    return borrower_for(request, user, borrower_id)


@router.post("/borrowers/{borrower_id}/link-login")
def link_login(request: Request, borrower_id: int, body: LinkIn, user: User = Depends(require("manager"))):
    """Give a borrower login access to this record. The person must have signed in once (so their
    verified email is known); the email must match exactly one login."""
    db = request.app.state.db
    borrower_for(request, user, borrower_id)
    ids = db.all("SELECT sub FROM auth_identity WHERE lower(email) = lower(%s)", (body.email,))
    if len(ids) != 1:
        raise HTTPException(404, "no single login with that email has signed in yet")
    sub = ids[0]["sub"]
    existing = db.one("SELECT role FROM app_user WHERE id = %s", (sub,))
    if existing and existing["role"] != "borrower":
        raise HTTPException(409, "that login already has the manager role")
    with db.conn() as c:
        c.execute("INSERT INTO app_user (id, role, display_name) VALUES (%s, 'borrower', %s) ON CONFLICT (id) DO NOTHING", (sub, body.display_name))
        c.execute("UPDATE borrower SET user_id = %s WHERE id = %s", (sub, borrower_id))
    request.state.log = {"event": "login_linked"}
    return {"borrower_id": borrower_id, "linked": True}
