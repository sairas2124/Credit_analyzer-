"""Dated rulebook: every rule value with source, date and 'unverified'; which rules each recorded
decision applied; and which application files a proposed rule change would affect (nothing is
changed: new rules are added as a new dated version in configs/nepal/nrb_rules.yaml)."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict

from kista.auth import User, require
from kista.calc.assess import assess
from kista.store import application_input, latest_decision, plain, today

router = APIRouter(tags=["rulebook"])
manager = require("manager")


class ImpactIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    changes: dict[str, Any]


@router.get("/rulebook")
def rulebook(request: Request, user: User = Depends(require("manager", "borrower"))):
    rb = request.app.state.rules
    cur = rb.for_date(today())
    return {"compliance_claim": rb.compliance_claim, "in_force": cur.version,
            "versions": [{"version": v.version, "effective_from": v.effective_from.isoformat(), "note": v.note,
                          "in_force": v.version == cur.version, "rules": v.all_entries()} for v in rb.versions]}


@router.get("/decisions/{seq}/rules")
def decision_rules(request: Request, seq: int, user: User = Depends(manager)):
    d = plain(request.app.state.db.one("SELECT seq, ts, application_id, rule_version, outcome, rules_applied FROM decision_log WHERE seq = %s AND event = 'decision'", (seq,)))
    if d is None:
        raise HTTPException(404, "no decision with that seq")
    return d


@router.post("/rulebook/impact")
def impact(request: Request, body: ImpactIn, user: User = Depends(manager)):
    """Re-checks every application file under the current rules and under the proposed change; lists
    the files whose outcome or reasons would change. Nothing is recorded."""
    db = request.app.state.db
    cur = request.app.state.rules.for_date(today())
    try:
        draft = cur.with_changes(body.changes)
    except KeyError as e:
        raise HTTPException(422, [{"loc": ["changes"], "type": "unknown_rule", "msg": f"unknown rule: {e.args[0]}"}])
    affected, checked = [], 0
    for a in db.all("SELECT a.id, b.full_name, a.product, a.is_example FROM application a JOIN borrower b ON b.id = a.borrower_id ORDER BY a.id"):
        inp = application_input(db, a["id"])
        before, after = assess(inp, cur), assess(inp, draft)
        checked += 1
        changed = [r for r in after["reasons"] if any(p["rule"] in body.changes for p in r["rules"])
                   and r["status"] != next((x["status"] for x in before["reasons"] if x["id"] == r["id"]), None)]
        uses = any(p["rule"] in body.changes for r in before["reasons"] for p in r["rules"])
        if before["outcome"] != after["outcome"] or changed or uses:
            d = latest_decision(db, a["id"])
            affected.append({"application_id": a["id"], "full_name": a["full_name"], "product": a["product"], "is_example": a["is_example"],
                             "outcome_now": before["outcome"], "outcome_with_change": after["outcome"], "outcome_changes": before["outcome"] != after["outcome"],
                             "outcome_in_force": d["outcome"] if d else None, "reasons_changed": changed})
    request.state.log = {"event": "rule_impact", "rows": checked}
    return {"from_version": cur.version, "changes": body.changes,
            "changed_rules": [draft.cite(p) for p in body.changes], "files_checked": checked, "files_affected": affected}
