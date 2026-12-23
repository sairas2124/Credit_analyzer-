"""Features A and B through the API (example records)."""
from __future__ import annotations

import psycopg
import pytest

from tests.nepal.helpers import home_app, make_app, make_borrower


def test_assess_records_decision_with_reasons_and_rules(client, users, db):
    h = users["m1"]
    aid = make_app(client, h, make_borrower(client, h))
    r = client.post(f"/applications/{aid}/assess", headers=h)
    assert r.status_code == 201 and r.json()["outcome"] == "approve"
    seq = r.json()["seq"]
    rules = client.get(f"/decisions/{seq}/rules", headers=h).json()
    assert rules["rule_version"] == "2026-12-brief"
    assert all(x["verified"] is False for x in rules["rules_applied"])
    with pytest.raises(psycopg.errors.RaiseException):
        with db.conn() as c:
            c.execute("UPDATE decision_log SET outcome = 'decline'")


def test_analysis_contains_manager_tools(client, users):
    h = users["m1"]
    aid = make_app(client, h, make_borrower(client, h))
    a = client.get(f"/applications/{aid}/analysis", headers=h).json()
    for k in ("reasons", "metrics", "missing", "conflicts", "flags", "schedule_preview", "offers", "stress", "trap", "collateral", "documents", "rules_applied"):
        assert k in a, k
    assert a["application_date"]["bs"] == "2083-09-08"
    assert a["schedule_preview"]["n_instalments"] == 240 and len(a["schedule_preview"]["rows"]) == 12
    assert a["stress"]["decides"] is False


def test_refer_then_resolve_then_override_and_outcome(client, users):
    h = users["m1"]
    aid = make_app(client, h, make_borrower(client, h), cib=False)      # CIB not checked -> refer
    assert client.post(f"/applications/{aid}/assess", headers=h).json()["outcome"] == "refer"
    q = client.get("/referrals?status=open", headers=h).json()
    assert len(q) == 1 and q[0]["application_id"] == aid
    seq = q[0]["seq"]
    assert client.post(f"/referrals/{seq}/resolve", headers=h, json={"outcome": "approve", "rationale": "short"}).status_code == 422
    assert client.post(f"/referrals/{seq}/resolve", headers=h, json={"outcome": "approve", "rationale": "CIB report checked by phone with the bureau"}).status_code == 201
    assert client.post(f"/referrals/{seq}/resolve", headers=h, json={"outcome": "approve", "rationale": "second attempt here"}).status_code == 409
    assert client.get("/referrals?status=open", headers=h).json() == []
    dec = [d for d in client.get(f"/applications/{aid}", headers=h).json()["decisions"] if d["event"] == "referral_resolved"][0]
    o = client.post(f"/decisions/{dec['seq']}/override", headers=h, json={"outcome": "decline", "reason": "Valuer later reported a title dispute"})
    assert o.status_code == 201
    assert client.post(f"/overrides/{o.json()['seq']}/outcome", headers=h, json={"later_outcome": "closed_repaid"}).status_code == 201
    ov = client.get("/overrides", headers=h).json()
    assert ov[0]["reason"].startswith("Valuer") and ov[0]["later"]["later_outcome"] == "closed_repaid"
    assert client.get("/applications", headers=h).json()[0]["outcome"] == "decline"


def test_what_if_and_schedule(client, users):
    h = users["m1"]
    aid = make_app(client, h, make_borrower(client, h))
    w = client.post(f"/applications/{aid}/what-if", headers=h, json={"changes": {"amount": 7_000_000}}).json()
    assert w["outcome_before"] == "approve" and w["outcome_after"] == "decline"
    assert client.post(f"/applications/{aid}/what-if", headers=h, json={"changes": {"district": 1}}).status_code == 422
    s = client.get(f"/applications/{aid}/schedule", headers=h).json()
    assert s["n_instalments"] == 240 and s["rows"][0]["due_bs"]


def test_rule_change_impact(client, users):
    h = users["m1"]
    b = make_borrower(client, h)
    a1 = make_app(client, h, b)                                          # LTV 62.5%
    a2 = make_app(client, h, b, amount=6_000_000)                        # LTV 75%
    r = client.post("/rulebook/impact", headers=h, json={"changes": {"nrb.home_first.ltv_max": 0.70}}).json()
    by = {x["application_id"]: x for x in r["files_affected"]}
    assert r["files_checked"] == 2 and by[a2]["outcome_changes"] and by[a2]["outcome_with_change"] == "decline"
    assert not by[a1]["outcome_changes"]                                 # uses the rule, outcome unchanged
    assert client.post("/rulebook/impact", headers=h, json={"changes": {"nrb.nope": 1}}).status_code == 422
    rb = client.get("/rulebook", headers=h).json()
    assert rb["compliance_claim"] == "none" and rb["versions"][0]["rules"]


def test_disburse_needs_approve(client, users):
    h = users["m1"]
    aid = make_app(client, h, make_borrower(client, h), cib=False)
    client.post(f"/applications/{aid}/assess", headers=h)
    assert client.post(f"/applications/{aid}/disburse", headers=h, json={"disbursed_on": "2027-01-01", "first_due_date": "2027-02-01"}).status_code == 409
    aid2 = make_app(client, h, make_borrower(client, h, "Example Second"))
    client.post(f"/applications/{aid2}/assess", headers=h)
    r = client.post(f"/applications/{aid2}/disburse", headers=h, json={"disbursed_on": "2027-01-01", "first_due_date": "2027-02-01"})
    assert r.status_code == 201
    assert client.post(f"/applications/{aid2}/disburse", headers=h, json={"disbursed_on": "2027-01-01", "first_due_date": "2027-02-01"}).status_code == 409


def test_application_validation(client, users):
    h = users["m1"]
    b = make_borrower(client, h)
    assert client.post("/applications", headers=h, json=home_app(b, amount=-1)).status_code == 422
    assert client.post("/applications", headers=h, json=home_app(b, caste="x")).status_code == 422
    assert client.post("/applications", headers=h, json=home_app(999)).status_code == 404
    bad = home_app(b, incomes=[{"kind": "agriculture", "monthly_amount": 1, "basis": "verified", "seasonal_months": [13]}])
    assert client.post("/applications", headers=h, json=bad).status_code == 422
