"""Referral workflow on an APPEND-ONLY decision_log (SQLite triggers abort any UPDATE or DELETE).
Rows hold model outputs and reason codes only, never raw applicant values. A correction is a new row.
No model output ever resolves a referral: only POST /referrals/{id}/resolve by a committee/admin role."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np

COLS = ["seq", "ts_utc", "event", "request_id", "model_version", "model_decision", "score_only_recommendation", "final_decision",
        "referral_reason", "referral_reasons_all", "committee_queue", "due_date", "band", "pd", "score", "reason_features",
        "reviewer_role", "reviewer_id", "rationale", "overridden"]


class DecisionLog:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        with self._c() as c:
            c.execute(f"""CREATE TABLE IF NOT EXISTS decision_log (seq INTEGER PRIMARY KEY AUTOINCREMENT, {", ".join(f"{k} TEXT" for k in COLS[1:])})""")
            c.execute("CREATE TRIGGER IF NOT EXISTS no_update BEFORE UPDATE ON decision_log BEGIN SELECT RAISE(ABORT, 'decision_log is append-only'); END")
            c.execute("CREATE TRIGGER IF NOT EXISTS no_delete BEFORE DELETE ON decision_log BEGIN SELECT RAISE(ABORT, 'decision_log is append-only'); END")

    def _c(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path)

    def append(self, **row: Any) -> None:
        row["ts_utc"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        keys = [k for k in COLS[1:] if k in row]
        with self._c() as c:
            c.execute(f"INSERT INTO decision_log ({', '.join(keys)}) VALUES ({', '.join('?' * len(keys))})",
                      [json.dumps(row[k]) if isinstance(row[k], (list, dict)) else row[k] for k in keys])

    def rows(self, request_id: str | None = None) -> list[dict[str, Any]]:
        q, a = "SELECT * FROM decision_log", []
        if request_id:
            q += " WHERE request_id = ?"; a = [request_id]
        with self._c() as c:
            c.row_factory = sqlite3.Row
            return [dict(r) for r in c.execute(q + " ORDER BY seq", a)]

    def record_prediction(self, request_id: str, res: dict[str, Any], be: float, due_days: int) -> str | None:
        rec = "approve" if res["pd"] <= be else "decline"
        base = dict(request_id=request_id, model_version=res["model_version"], model_decision=res["decision"],
                    score_only_recommendation=rec, band=res["band"], pd=res["pd"], score=res["score"],
                    reason_features=[r["feature"] for r in res["reasons_raise"]])
        self.append(event="model_decision", **base)
        if res["decision"] != "refer":
            return None
        due = str(np.busday_offset(datetime.now(timezone.utc).date(), due_days, roll="forward"))
        self.append(event="referral_opened", referral_reason=res["referral_reason"], referral_reasons_all=res["referral_reasons_all"],
                    committee_queue=res["committee_queue"], due_date=due, **base)
        return due

    def referrals(self) -> list[dict[str, Any]]:
        out = {}
        for r in self.rows():
            if r["event"] == "referral_opened":
                out[r["request_id"]] = {**r, "status": "open", "history": [r["seq"]]}
            elif r["event"] in ("referral_resolved", "referral_corrected") and r["request_id"] in out:
                o = out[r["request_id"]]
                o.update(status="resolved", final_decision=r["final_decision"], overridden=r["overridden"], resolved_ts_utc=r["ts_utc"],
                         reviewer_role=r["reviewer_role"], reviewer_id=r["reviewer_id"], rationale=r["rationale"])
                o["history"].append(r["seq"])
        return list(out.values())

    def resolve(self, request_id: str, final: str, rationale: str, reviewer_id: str, role: str, correction: bool) -> dict[str, Any]:
        ref = {r["request_id"]: r for r in self.referrals()}.get(request_id)
        if ref is None:
            raise KeyError(request_id)
        if ref["status"] == "resolved" and not correction:
            raise ValueError("already resolved; send correction=true to append a correction row")
        overridden = final != ref["score_only_recommendation"]
        self.append(event="referral_corrected" if ref["status"] == "resolved" else "referral_resolved", request_id=request_id,
                    model_version=ref["model_version"], model_decision=ref["model_decision"], score_only_recommendation=ref["score_only_recommendation"],
                    final_decision=final, referral_reason=ref["referral_reason"], committee_queue=ref["committee_queue"],
                    reviewer_role=role, reviewer_id=reviewer_id, rationale=rationale, overridden=str(overridden).lower())
        return {r["request_id"]: r for r in self.referrals()}[request_id]
