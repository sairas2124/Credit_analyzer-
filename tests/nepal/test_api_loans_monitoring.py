"""Features C (borrower) and D (monitoring) through the API, with example records. Also the role
tests: a borrower sees only their own loans and cannot reach manager routes."""
from __future__ import annotations

from datetime import date, timedelta

import pytest

from kista.calc import loan as L
from tests.nepal.helpers import make_app, make_borrower

TODAY = date.today()


def disbursed_loan(client, h, db, user_id=None, name="Example Borrower", months_ago=6, **app_kw):
    bid = make_borrower(client, h, name)
    if user_id:
        with db.conn() as c:
            c.execute("UPDATE borrower SET user_id = %s WHERE id = %s", (user_id, bid))
    aid = make_app(client, h, bid, **app_kw)
    assert client.post(f"/applications/{aid}/assess", headers=h).json()["outcome"] == "approve"
    d0 = L.add_months(TODAY, -months_ago)
    r = client.post(f"/applications/{aid}/disburse", headers=h, json={"disbursed_on": d0.isoformat(), "first_due_date": L.add_months(d0, 1).isoformat()})
    assert r.status_code == 201, r.text
    return r.json()["loan_id"], bid, aid


def pay(client, hb, hm, loan_id, no, amount, paid_on, verify=True):
    assert client.post(f"/loans/{loan_id}/payments", headers=hb, json={"instalment_no": no, "amount": amount, "paid_on": paid_on.isoformat()}).status_code == 201
    if verify:
        assert client.post(f"/loans/{loan_id}/payments/{no}/verify", headers=hm,
                           json={"result": "verified", "amount": amount, "paid_on": paid_on.isoformat()}).status_code == 201


# ---------- roles ----------
def test_borrower_sees_only_own_loans(client, users, db):
    m = users["m1"]
    l1, _, _ = disbursed_loan(client, m, db, "b1", "Example One")
    l2, _, _ = disbursed_loan(client, m, db, "b2", "Example Two")
    assert [x["id"] for x in client.get("/loans", headers=users["b1"]).json()] == [l1]
    assert {x["id"] for x in client.get("/loans", headers=m).json()} == {l1, l2}
    assert client.get(f"/loans/{l1}", headers=users["b1"]).status_code == 200
    for path in (f"/loans/{l2}", f"/loans/{l2}/prepayment?lump_sum=1000"):
        assert client.get(path, headers=users["b1"]).status_code == 404
    assert client.post(f"/loans/{l2}/payments", headers=users["b1"], json={"instalment_no": 1, "amount": 1, "paid_on": TODAY.isoformat()}).status_code == 404


@pytest.mark.parametrize("method,path", [
    ("get", "/applications"), ("get", "/borrowers"), ("get", "/referrals"), ("get", "/overrides"), ("get", "/monitoring/overdue"),
    ("get", "/monitoring/early-warning"), ("get", "/monitoring/concentration"), ("get", "/monitoring/evergreening"),
    ("get", "/monitoring/network"), ("get", "/hazards"), ("get", "/monitoring/hazards"), ("post", "/rulebook/impact"),
    ("post", "/applications"), ("post", "/consents"), ("post", "/hazards"), ("post", "/loans/1/payments/1/verify"),
    ("post", "/loans/1/rate-changes"), ("post", "/applications/1/statement"), ("get", "/applications/1/analysis"),
])
def test_borrower_refused_on_manager_routes(client, users, method, path):
    r = getattr(client, method)(path, headers=users["b1"], **({"json": {}} if method == "post" else {}))
    assert r.status_code in (403, 422) and (r.status_code == 403 or method == "post")
    r = getattr(client, method)(path, headers=users["b1"])
    assert r.status_code == 403


def test_manager_has_no_borrower_alert_route(client, users):
    assert client.get("/my/alerts", headers=users["m1"]).status_code == 403


# ---------- C: borrower ----------
def test_borrower_home_schedule_payments_and_alerts(client, users, db):
    m, b = users["m1"], users["b1"]
    loan_id, _, _ = disbursed_loan(client, m, db, "b1", months_ago=3)
    st = client.get(f"/loans/{loan_id}", headers=b).json()
    e = st["schedule"]["rows"][0]["instalment"]
    assert st["overdue_days"] > 0 and any(a["kind"] == "red" for a in st["alerts"])
    due1 = date.fromisoformat(st["schedule"]["rows"][0]["due_date"])
    due2 = date.fromisoformat(st["schedule"]["rows"][1]["due_date"])
    due3 = date.fromisoformat(st["schedule"]["rows"][2]["due_date"])
    pay(client, b, m, loan_id, 1, e, due1)
    pay(client, b, m, loan_id, 2, e, due2)
    pay(client, b, m, loan_id, 3, e, min(due3, TODAY), verify=False)
    st = client.get(f"/loans/{loan_id}", headers=b).json()
    assert [r["state"] for r in st["schedule"]["rows"][:3]] == ["paid", "paid", "pending"]
    assert st["principal_paid"] > 0 and st["interest_paid"] > 0
    assert st["outstanding"] == pytest.approx(5_000_000 - st["principal_paid"], abs=0.02)
    assert len(st["pending_confirmations"]) == 1
    assert st["schedule"]["rows"][0]["due_bs"]
    p = client.get(f"/loans/{loan_id}/prepayment?lump_sum=500000", headers=b).json()
    assert p["keep_instalment"]["months_saved"] > 0 and p["after_instalment"] == 2
    al = client.get("/my/alerts", headers=b).json()
    assert all(a["loan_id"] == loan_id for a in al)
    assert client.post(f"/loans/{loan_id}/payments", headers=b, json={"instalment_no": 4, "amount": e, "paid_on": (TODAY + timedelta(days=5)).isoformat()}).status_code == 422


def test_rate_rise_absorbed_flag_via_api(client, users, db):
    m = users["m1"]
    loan_id, _, _ = disbursed_loan(client, m, db, months_ago=2)
    e = round(L.emi(5_000_000, 10, 240), 2)
    r = client.post(f"/loans/{loan_id}/rate-changes", headers=m, json={"effective_date": TODAY.isoformat(), "new_rate_pct": 11.0, "new_instalment": e})
    assert r.status_code == 201 and r.json()["rate_rise_flags"][0]["extra_months"] > 0


# ---------- D: monitoring ----------
def test_overdue_dashboard_and_concentration(client, users, db):
    m = users["m1"]
    disbursed_loan(client, m, db, months_ago=5)
    disbursed_loan(client, m, db, name="Example Second", months_ago=1)
    o = client.get("/monitoring/overdue", headers=m).json()
    assert len(o["loans"]) == 2 and o["loans"][0]["overdue_days"] >= o["loans"][1]["overdue_days"]
    assert o["total_provision"] == pytest.approx(sum(x["provision"] for x in o["loans"]))
    c = client.get("/monitoring/concentration", headers=m).json()
    assert c["sector"]["groups"][0]["share"] == pytest.approx(1.0) and c["collateral"]["groups"][0]["group"] == "house_land"
    assert c["single_obligor_limit"]["value"] is None


EXAMPLE_CSV = """date,description,debit,credit,balance
{rows}"""


def example_statement(months=6, salary=60_000, hidden=12_000):
    rows = []
    for k in range(months):
        d = L.add_months(date(2026, 6, 5), k)
        rows.append(f"{d.isoformat()},SALARY EXAMPLE EMPLOYER,,{salary},100000")
        rows.append(f"{(d + timedelta(days=3)).isoformat()},TRANSFER TO EXAMPLE FINANCE,{hidden},,88000")
        rows.append(f"{(d + timedelta(days=10)).isoformat()},IME REMIT EXAMPLE,,20000,108000")
    return EXAMPLE_CSV.format(rows="\n".join(rows))


def test_statement_analysis_income_check_and_hidden_debt(client, users, db):
    m = users["m1"]
    aid = make_app(client, m, make_borrower(client, m), incomes=[{"kind": "salary", "monthly_amount": 120_000, "basis": "declared"}])
    s = client.post(f"/applications/{aid}/statement", headers=m, json={"csv_text": example_statement()}).json()
    assert s["n_months"] == 6 and s["avg_monthly_credits"] == pytest.approx(80_000)
    assert s["income_gap"] == pytest.approx(1 - 80_000 / 120_000, abs=1e-4)
    assert s["possible_hidden_debt"] and s["possible_hidden_debt"][0]["amount"] == pytest.approx(12_000)
    assert s["avg_monthly_remittance"] == pytest.approx(20_000)
    a = client.get(f"/applications/{aid}/analysis", headers=m).json()
    assert any("bank statement" in c["en"] for c in a["conflicts"])
    assert client.post(f"/applications/{aid}/statement", headers=m, json={"csv_text": "a,b\n1,2\n3,4"}).status_code == 422
    stored = db.one("SELECT summary FROM statement_summary WHERE application_id = %s", (aid,))["summary"]
    assert "SALARY EXAMPLE" not in str(stored)                         # rows are not stored


def test_evergreening_network_hazard_early_warning(client, users, db):
    m = users["m1"]
    l1, bid, aid1 = disbursed_loan(client, m, db, months_ago=4)
    # second loan to the same borrower while the first is overdue
    aid2 = make_app(client, m, bid, amount=1_000_000, guarantees=[{"guarantor_name": "Example Guarantor"}],
                    collateral=[{"kind": "land", "market_value": 3_000_000, "plot_ref": "EX-KSK-001"}],
                    property_value=3_000_000)
    client.post(f"/applications/{aid2}/assess", headers=m)
    d = client.get(f"/applications/{aid2}", headers=m).json()["decisions"][0]
    if d["outcome"] != "approve":
        client.post(f"/decisions/{d['seq']}/override", headers=m, json={"outcome": "approve", "reason": "Example override for the evergreening test"})
    r = client.post(f"/applications/{aid2}/disburse", headers=m, json={"disbursed_on": TODAY.isoformat(), "first_due_date": L.add_months(TODAY, 1).isoformat()})
    assert r.status_code == 201, r.text
    ev = client.get("/monitoring/evergreening", headers=m).json()["flags"]
    assert any(f["id"] == "new_loan_while_overdue" and f["other_loan_id"] == l1 for f in ev)
    other = make_borrower(client, m, "Example Other")
    make_app(client, m, other, collateral=[{"kind": "house_land", "market_value": 8_000_000, "plot_ref": "ex-ksk-001"}])
    net = client.get("/monitoring/network", headers=m).json()
    assert any(f["id"] == "shared_collateral" for f in net["flags"]) and any(e["kind"] == "guarantees" for e in net["edges"])
    assert client.post("/hazards", headers=m, json={"district": "kaski", "hazard": "landslide", "level": "high",
                                                    "months": [(TODAY.month - 1) % 12 + 1, TODAY.month % 12 + 1], "source_note": "Example entry by the branch"}).status_code == 201
    hz = client.get("/monitoring/hazards", headers=m).json()
    assert hz and all(x["decides"] is False for x in hz)
    ew = client.get("/monitoring/early-warning", headers=m).json()
    ids = {f["id"] for x in ew["loans"] for f in x["flags"]}
    assert {"overdue", "hazard_season", "loan_use"} <= ids
    assert client.get("/monitoring/overdue", headers=m).status_code == 200


def test_example_loader_outcomes(db, users, monkeypatch, client):
    """The example loader goes through the API and yields approve, refer and decline."""
    from kista import example_data
    monkeypatch.setattr(example_data, "database_url", lambda: __import__("tests.nepal.conftest", fromlist=["TEST_URL"]).TEST_URL)
    out = example_data.run("m1")
    m = users["m1"]
    apps = {a["id"]: a for a in client.get("/applications", headers=m).json()}
    assert apps[out["refer_application"]]["outcome"] == "refer"
    assert apps[out["decline_application"]]["outcome"] == "decline"
    assert all(a["is_example"] for a in apps.values())
    assert client.get(f"/loans/{out['overdue_loan']}", headers=m).json()["overdue_days"] > 0
    assert client.get(f"/loans/{out['approve_loan']}", headers=m).json()["principal_paid"] > 0
