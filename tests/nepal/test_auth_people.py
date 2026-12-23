"""Step 1: database, auth, roles, consent-before-data, append-only log."""
from __future__ import annotations

import psycopg
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from kista.routers.people import FORBIDDEN, TERMS_VERSION


def consent(client, h, name="Example Borrower"):
    r = client.post("/consents", headers=h, json={"given_by_name": name, "method": "signed_paper",
                                                   "purposes": ["credit_assessment"], "accepted_terms_version": TERMS_VERSION})
    assert r.status_code == 201, r.text
    return r.json()["consent_id"]


def test_never_served_open(db, tmp_path):
    from kista.app import create_app
    from fastapi.testclient import TestClient
    c = TestClient(create_app(db=db, auth_settings={}, log_file=tmp_path / "l.jsonl"))
    c.app.state.auth_settings = None
    assert c.get("/me").status_code == 503
    assert c.get("/health").status_code == 200


def test_tokens_checked(client, users, token):
    assert client.get("/me").status_code == 401
    assert client.get("/me", headers={"Authorization": "Bearer nonsense"}).status_code == 401
    assert client.get("/me", headers={"Authorization": f"Bearer {token('m1', exp_in=-10)}"}).status_code == 401
    other = Ed25519PrivateKey.generate()
    assert client.get("/me", headers={"Authorization": f"Bearer {token('m1', key=other)}"}).status_code == 401
    assert client.get("/me", headers={"Authorization": f"Bearer {token('m1', iss='http://evil')}"}).status_code == 401
    assert client.get("/me", headers={"Authorization": f"Bearer {token('stranger')}"}).status_code == 403
    assert client.get("/me", headers=users["m1"]).json()["role"] == "manager"


def test_consent_before_borrower_data(client, users):
    r = client.post("/borrowers", headers=users["m1"], json={"consent_id": 999, "full_name": "Example Person"})
    assert r.status_code == 409
    cid = consent(client, users["m1"])
    r = client.post("/borrowers", headers=users["m1"], json={"consent_id": cid, "full_name": "Example Person", "is_example": True})
    assert r.status_code == 201
    assert client.post("/borrowers", headers=users["m1"], json={"consent_id": cid, "full_name": "Example Other"}).status_code == 409
    r = client.post("/consents", headers=users["m1"], json={"given_by_name": "X Y", "method": "in_app", "purposes": ["cib_check"],
                                                            "accepted_terms_version": "old"})
    assert r.status_code == 409


@pytest.mark.parametrize("field", sorted(FORBIDDEN))
def test_protected_fields_refused(client, users, field):
    cid = consent(client, users["m1"])
    r = client.post("/borrowers", headers=users["m1"], json={"consent_id": cid, "full_name": "Example Person", field: "SECRETVAL"})
    assert r.status_code == 422
    assert "SECRETVAL" not in r.text and field not in r.text   # neither value nor field name echoed


def test_borrower_cannot_enter_data_or_list(client, users):
    assert client.post("/consents", headers=users["b1"], json={"given_by_name": "Example", "method": "in_app",
                       "purposes": ["credit_assessment"], "accepted_terms_version": TERMS_VERSION}).status_code == 403
    assert client.get("/borrowers", headers=users["b1"]).status_code == 403


def test_borrower_sees_only_own_record(client, users, db):
    ids = {}
    for b in ("b1", "b2"):
        cid = consent(client, users["m1"], f"Example {b}")
        ids[b] = client.post("/borrowers", headers=users["m1"], json={"consent_id": cid, "full_name": f"Example {b}", "is_example": True}).json()["borrower_id"]
        with db.conn() as c:
            c.execute("UPDATE borrower SET user_id = %s WHERE id = %s", (b, ids[b]))
    assert client.get(f"/borrowers/{ids['b1']}", headers=users["b1"]).status_code == 200
    assert client.get(f"/borrowers/{ids['b2']}", headers=users["b1"]).status_code == 404
    assert client.get("/me", headers=users["b1"]).json()["borrower_id"] == ids["b1"]


def test_link_login_by_email(client, users, token):
    cid = consent(client, users["m1"])
    bid = client.post("/borrowers", headers=users["m1"], json={"consent_id": cid, "full_name": "Example New"}).json()["borrower_id"]
    h = {"Authorization": f"Bearer {token('newuser', email='new@example.test')}"}
    assert client.get("/me", headers=h).status_code == 403        # signed in, no role yet
    assert client.post(f"/borrowers/{bid}/link-login", headers=users["m1"], json={"email": "nobody@example.test", "display_name": "Nobody"}).status_code == 404
    r = client.post(f"/borrowers/{bid}/link-login", headers=users["m1"], json={"email": "new@example.test", "display_name": "Example New"})
    assert r.status_code == 200
    assert client.get("/me", headers=h).json() == {"id": "newuser", "role": "borrower", "name": "Example New",
                                                  "terms_version": TERMS_VERSION, "borrower_id": bid}
    assert client.post(f"/borrowers/{bid}/link-login", headers=users["m1"], json={"email": "m1@example.test", "display_name": "Manager"}).status_code == 409


def test_append_only_tables(db, users):
    with db.conn() as c:
        cid = c.execute("INSERT INTO consent (terms_version, purposes, given_by_name, method, recorded_by) VALUES ('t', '{x}', 'n', 'in_app', 'm1') RETURNING id").fetchone()["id"]
    for sql in (f"UPDATE consent SET given_by_name = 'z' WHERE id = {cid}", f"DELETE FROM consent WHERE id = {cid}"):
        with pytest.raises(psycopg.errors.RaiseException):
            with db.conn() as c:
                c.execute(sql)


def test_log_has_no_personal_data(client, users, tmp_path, app):
    cid = consent(client, users["m1"], "Example Secretname")
    client.post("/borrowers", headers=users["m1"], json={"consent_id": cid, "full_name": "Example Secretname", "district": "Kaski"})
    import logging
    for h in logging.getLogger("credit_api").handlers:
        h.flush()
    text = "".join(p.read_text() for p in tmp_path.glob("*.jsonl"))
    assert "Secretname" not in text and "Kaski" not in text
