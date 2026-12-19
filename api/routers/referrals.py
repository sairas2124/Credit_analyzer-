from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request

from api.schemas import ReferralDetail, ReferralList, Referral, ResolveRequest
from api.services.security import require

router = APIRouter(prefix="/referrals", tags=["referrals"])


def _roles(request: Request, key: str):
    return request.app.state.cfg["referral"][key]


@router.get("", response_model=ReferralList)
def list_referrals(request: Request, status: str | None = None, role: str = Depends(require(["analyst", "committee", "admin"]))):
    refs = request.app.state.decisions.referrals()
    if status:
        refs = [r for r in refs if r["status"] == status]
    request.state.log = {"event": "list_referrals"}
    return {"count": len(refs), "referrals": refs}


@router.get("/{request_id}", response_model=ReferralDetail)
def get_referral(request: Request, request_id: str, role: str = Depends(require(["analyst", "committee", "admin"]))):
    ref = {r["request_id"]: r for r in request.app.state.decisions.referrals()}.get(request_id)
    if ref is None:
        raise HTTPException(404, "no referral with that request_id")
    return {**ref, "log_rows": request.app.state.decisions.rows(request_id)}


@router.post("/{request_id}/resolve", response_model=Referral)
def resolve(request: Request, request_id: str, body: ResolveRequest, role: str = Depends(require(["committee", "admin"]))):
    try:
        ref = request.app.state.decisions.resolve(request_id, body.final_decision, body.rationale, body.reviewer_id, role, body.correction)
    except KeyError:
        raise HTTPException(404, "no referral with that request_id")
    except ValueError as e:
        raise HTTPException(409, str(e))
    request.state.log = {"request_id": request_id, "decision": body.final_decision, "event": "referral_resolved"}
    return ref
