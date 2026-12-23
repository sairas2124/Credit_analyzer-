"""Builders for EXAMPLE records used in API tests (labelled is_example, never in reports/)."""
from __future__ import annotations

from kista.routers.people import TERMS_VERSION


def make_borrower(client, h, name="Example Borrower", **kw) -> int:
    cid = client.post("/consents", headers=h, json={"given_by_name": name, "method": "signed_paper",
                                                    "purposes": ["credit_assessment", "loan_servicing"], "accepted_terms_version": TERMS_VERSION}).json()["consent_id"]
    body = {"consent_id": cid, "full_name": name, "date_of_birth": "1990-05-01", "district": "Kaski", "sector": "services", "is_example": True, **kw}
    r = client.post("/borrowers", headers=h, json=body)
    assert r.status_code == 201, r.text
    return r.json()["borrower_id"]


def home_app(borrower_id: int, **kw) -> dict:
    body = {"borrower_id": borrower_id, "product": "home_first", "amount": 5_000_000, "annual_rate_pct": 10.0, "term_months": 240,
            "property_value": 8_000_000, "floor_area_sqft": 1800, "application_date": "2026-12-23", "is_example": True,
            "incomes": [{"kind": "salary", "monthly_amount": 120_000, "basis": "verified"}],
            "collateral": [{"kind": "house_land", "market_value": 8_000_000, "plot_ref": "EX-KSK-001"}]}
    body.update(kw)
    return body


def make_app(client, h, borrower_id, cib=True, **kw) -> int:
    r = client.post("/applications", headers=h, json=home_app(borrower_id, **kw))
    assert r.status_code == 201, r.text
    aid = r.json()["application_id"]
    if cib:
        r = client.post(f"/applications/{aid}/cib", headers=h, json={"checked_on": "2026-12-22", "cib_status": "clear", "blacklist_status": "not_listed"})
        assert r.status_code == 201, r.text
    return aid
