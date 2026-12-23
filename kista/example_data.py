"""EXAMPLE data for demonstrations: every row is labelled is_example and every name starts with
"Example". These are not real people or loans and must never be reported as results.
It goes through the same API routes a manager uses (consent first, then the borrower record).

  make kista-example                 # uses the first manager in kista.app_user
  python -m kista.example_data --manager <auth_user_id> [--link-borrower-email someone@example.com]
"""
from __future__ import annotations

import argparse
import time
from datetime import date

import jwt
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient

from kista.calc import loan as L
from kista.db import Database, database_url
from kista.routers.people import TERMS_VERSION

ISS = "kista-example-loader"


def _client(db: Database, manager_id: str) -> tuple[TestClient, dict]:
    """In-process API with a throwaway signing key, so the loader passes the same validation and role
    checks as the app without needing a password."""
    from kista.app import create_app
    key = Ed25519PrivateKey.generate()
    app = create_app(db=db, auth_settings={"jwks_url": "in-process", "issuer": ISS, "audience": ISS}, key_resolver=lambda t: key.public_key())
    now = int(time.time())
    tok = jwt.encode({"sub": manager_id, "iss": ISS, "aud": ISS, "iat": now, "exp": now + 600}, key, algorithm="EdDSA")
    return TestClient(app), {"Authorization": f"Bearer {tok}"}


def borrower(c, h, name: str, **kw) -> int:
    cid = c.post("/consents", headers=h, json={"given_by_name": name, "method": "signed_paper",
                                               "purposes": ["credit_assessment", "loan_servicing", "cib_check", "reminders"],
                                               "accepted_terms_version": TERMS_VERSION}).json()["consent_id"]
    r = c.post("/borrowers", headers=h, json={"consent_id": cid, "full_name": name, "is_example": True, **kw})
    r.raise_for_status()
    return r.json()["borrower_id"]


def application(c, h, **body) -> int:
    r = c.post("/applications", headers=h, json={"is_example": True, **body})
    r.raise_for_status()
    return r.json()["application_id"]


def cib(c, h, aid: int, status="clear", black="not_listed") -> None:
    c.post(f"/applications/{aid}/cib", headers=h, json={"checked_on": date.today().isoformat(), "cib_status": status,
                                                         "blacklist_status": black, "report_ref": "EXAMPLE-CIB"}).raise_for_status()


def run(manager_id: str, link_email: str | None = None) -> dict:
    db = Database(database_url())
    db.migrate()
    c, h = _client(db, manager_id)
    today = date.today()
    out = {}
    # 1. salaried first-home buyer: approve, disbursed 5 months ago, 3 instalments paid
    b1 = borrower(c, h, "Example Sita Home", date_of_birth="1988-03-12", district="Kaski", occupation="teacher", sector="education")
    a1 = application(c, h, borrower_id=b1, product="home_first", amount=4_500_000, annual_rate_pct=10.5, term_months=240,
                     property_value=7_500_000, floor_area_sqft=1600, purpose="Example first home",
                     incomes=[{"kind": "salary", "monthly_amount": 95_000, "basis": "verified", "evidence": "example salary letter"},
                              {"kind": "agriculture", "monthly_amount": 8_000, "basis": "declared", "seasonal_months": [10, 11]}],
                     collateral=[{"kind": "house_land", "market_value": 7_500_000, "plot_ref": "EX-KSK-101", "valuation_date": today.isoformat()}])
    cib(c, h, a1)
    c.post(f"/applications/{a1}/assess", headers=h).raise_for_status()
    d0 = L.add_months(today, -5)
    loan1 = c.post(f"/applications/{a1}/disburse", headers=h, json={"disbursed_on": d0.isoformat(), "first_due_date": L.add_months(d0, 1).isoformat()}).json()["loan_id"]
    st = c.get(f"/loans/{loan1}", headers=h).json()
    for row in st["schedule"]["rows"][:3]:
        body = {"instalment_no": row["no"], "amount": row["instalment"], "paid_on": row["due_date"], "reference": "EXAMPLE-RCPT"}
        c.post(f"/loans/{loan1}/payments", headers=h, json=body).raise_for_status()
        c.post(f"/loans/{loan1}/payments/{row['no']}/verify", headers=h, json={"result": "verified", "amount": row["instalment"], "paid_on": row["due_date"]}).raise_for_status()
    c.post(f"/loans/{loan1}/use", headers=h, json={"declared_purpose": "Example: purchase of house", "amount": 4_500_000, "evidence": "example deed", "verified": True})
    out["approve_loan"] = loan1
    # 2. remittance earner: visa ends before the loan -> refer
    b2 = borrower(c, h, "Example Ram Remit", date_of_birth="1992-07-01", district="Jhapa", occupation="worker abroad", sector="remittance",
                  visa_end=L.add_months(today, 30).isoformat())
    a2 = application(c, h, borrower_id=b2, product="home_first", amount=3_000_000, annual_rate_pct=11.0, term_months=180,
                     property_value=5_000_000, floor_area_sqft=1200,
                     incomes=[{"kind": "remittance", "monthly_amount": 120_000, "basis": "declared"}],
                     collateral=[{"kind": "land", "market_value": 5_000_000, "plot_ref": "EX-JHP-202"}],
                     guarantees=[{"guarantor_name": "Example Hari Guarantor", "amount": 1_000_000}])
    cib(c, h, a2)
    c.post(f"/applications/{a2}/assess", headers=h).raise_for_status()
    out["refer_application"] = a2
    # 3. over the first-home LTV: decline
    b3 = borrower(c, h, "Example Gita Highltv", date_of_birth="1985-01-20", district="Lalitpur", occupation="shop owner", sector="trade")
    a3 = application(c, h, borrower_id=b3, product="home_first", amount=6_800_000, annual_rate_pct=10.0, term_months=240,
                     property_value=8_000_000, floor_area_sqft=2000,
                     incomes=[{"kind": "business", "monthly_amount": 160_000, "basis": "verified"}, {"kind": "rental", "monthly_amount": 30_000, "basis": "verified"}],
                     collateral=[{"kind": "house_land", "market_value": 8_000_000, "plot_ref": "EX-KSK-101"}])
    cib(c, h, a3)
    c.post(f"/applications/{a3}/assess", headers=h).raise_for_status()
    out["decline_application"] = a3
    # 4. working capital (manufacturing), overdue loan for the monitoring screens
    b4 = borrower(c, h, "Example Bikash Factory", date_of_birth="1979-11-02", district="Sunsari", occupation="manufacturer", sector="manufacturing",
                  lease_end=L.add_months(today, 60).isoformat())
    a4 = application(c, h, borrower_id=b4, product="working_capital", amount=2_000_000, annual_rate_pct=12.0, term_months=12,
                     annual_sales=15_000_000, is_manufacturing=True,
                     business={"annual_cash_for_debt": 2_400_000, "existing_annual_debt_service": 300_000, "current_assets": 6_000_000,
                               "current_liabilities": 4_000_000, "total_debt": 3_000_000, "equity": 7_000_000, "net_profit": 900_000},
                     incomes=[{"kind": "business", "monthly_amount": 150_000, "basis": "verified"}],
                     collateral=[{"kind": "land", "market_value": 4_000_000, "plot_ref": "EX-SUN-303"}],
                     guarantees=[{"guarantor_name": "Example Hari Guarantor"}])
    cib(c, h, a4)
    r4 = c.post(f"/applications/{a4}/assess", headers=h).json()
    if r4["outcome"] != "approve":
        c.post(f"/decisions/{r4['seq']}/override", headers=h, json={"outcome": "approve", "reason": "Example override: manager accepted after reviewing stock records"})
    d4 = L.add_months(today, -4)
    loan4 = c.post(f"/applications/{a4}/disburse", headers=h, json={"disbursed_on": d4.isoformat(), "first_due_date": L.add_months(d4, 1).isoformat()}).json()["loan_id"]
    out["overdue_loan"] = loan4
    c.post("/hazards", headers=h, json={"district": "Kaski", "hazard": "landslide", "level": "high", "months": [6, 7, 8, 9],
                                        "source_note": "Example manual entry by the branch"}).raise_for_status()
    if link_email:
        r = c.post(f"/borrowers/{b1}/link-login", headers=h, json={"email": link_email, "display_name": "Example Sita Home"})
        out["linked"] = r.status_code == 200
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--manager")
    ap.add_argument("--link-borrower-email")
    a = ap.parse_args()
    url = database_url()
    if not url:
        raise SystemExit("DATABASE_URL is not set")
    db = Database(url)
    db.migrate()
    mid = a.manager or (db.one("SELECT id FROM app_user WHERE role = 'manager' ORDER BY created_at LIMIT 1") or {}).get("id")
    if not mid:
        raise SystemExit("no manager yet: sign up, then make kista-grant USER_ID=... ROLE=manager NAME=...")
    print("example data created (all labelled example):", run(mid, a.link_borrower_email))
    db.close()


if __name__ == "__main__":
    main()
