"""Reads database rows into the plain dicts the calculations take (Decimal -> float). The input built
here never contains caste, religion, gender or surname; the borrower's district is passed only to
fetch hazard entries."""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from fastapi import HTTPException

from kista.calc.loan import RateChange
from kista.db import Database


def plain(x: Any) -> Any:
    if isinstance(x, Decimal):
        return float(x)
    if isinstance(x, dict):
        return {k: plain(v) for k, v in x.items()}
    if isinstance(x, list):
        return [plain(v) for v in x]
    return x


def application_input(db: Database, app_id: int) -> dict:
    a = db.one("SELECT * FROM application WHERE id = %s", (app_id,))
    if a is None:
        raise HTTPException(404, "no such application")
    b = db.one("SELECT date_of_birth, district, sector, employment_end, visa_end, lease_end FROM borrower WHERE id = %s", (a["borrower_id"],))
    inp = plain({k: a[k] for k in ("product", "amount", "annual_rate_pct", "term_months", "property_value", "floor_area_sqft", "vehicle_kind",
                                   "vehicle_value", "annual_sales", "is_manufacturing", "business", "application_date")})
    inp["borrower"] = {k: b[k] for k in ("date_of_birth", "employment_end", "visa_end", "lease_end")}
    inp["incomes"] = plain(db.all("SELECT kind, monthly_amount, basis, seasonal_months FROM income WHERE application_id = %s ORDER BY id", (app_id,)))
    inp["obligations"] = plain(db.all("SELECT lender, kind, monthly_installment, outstanding, source, opened_on FROM obligation WHERE application_id = %s ORDER BY id", (app_id,)))
    inp["collateral"] = plain(db.all("SELECT kind, market_value, valuation_date, plot_ref FROM collateral WHERE application_id = %s ORDER BY id", (app_id,)))
    inp["cib"] = db.one("SELECT cib_status, blacklist_status, checked_on, report_ref FROM cib_check WHERE application_id = %s ORDER BY id DESC LIMIT 1", (app_id,))
    st = db.one("SELECT summary FROM statement_summary WHERE application_id = %s ORDER BY id DESC LIMIT 1", (app_id,))
    inp["statement"] = st["summary"] if st else None
    inp["hazards"] = db.all("SELECT hazard, level, months FROM hazard_entry WHERE lower(district) = lower(%s) ORDER BY id", (b["district"] or "",)) if b["district"] else []
    return inp


def rate_changes(db: Database, loan_id: int) -> list[RateChange]:
    return [RateChange(r["effective_date"], float(r["new_rate_pct"]), float(r["new_instalment"]))
            for r in db.all("SELECT effective_date, new_rate_pct, new_instalment FROM rate_change WHERE loan_id = %s ORDER BY effective_date, id", (loan_id,))]


def rate_changes_for(db: Database, loan_ids: list[int]) -> dict[int, list[RateChange]]:
    out: dict[int, list[RateChange]] = {}
    for r in db.all("SELECT loan_id, effective_date, new_rate_pct, new_instalment FROM rate_change WHERE loan_id = ANY(%s) ORDER BY effective_date, id", (loan_ids,)):
        out.setdefault(r["loan_id"], []).append(RateChange(r["effective_date"], float(r["new_rate_pct"]), float(r["new_instalment"])))
    return out


def group_by(rows: list[dict], key: str) -> dict:
    out: dict = {}
    for r in rows:
        out.setdefault(r[key], []).append(r)
    return out


def latest_decision(db: Database, app_id: int) -> dict | None:
    """The outcome in force: the last decision, unless a later override or referral resolution changed it."""
    rows = db.all("SELECT seq, event, outcome, ts, actor, rationale FROM decision_log WHERE application_id = %s AND event IN ('decision', 'override', 'referral_resolved') ORDER BY seq", (app_id,))
    return rows[-1] if rows else None


def today() -> date:
    return date.today()
