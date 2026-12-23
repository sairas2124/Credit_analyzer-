"""Instalment arithmetic: EMI, amortization schedule (with rate changes), inverse solvers and
prepayment savings. Monthly reducing-balance interest = annual rate / 12. Amounts in NPR."""
from __future__ import annotations

import calendar
import math
from dataclasses import dataclass
from datetime import date

MAX_ROWS = 1200          # 100 years: a schedule that has not closed by then is negative amortization


def add_months(d: date, k: int) -> date:
    m = d.month - 1 + k
    y, m = d.year + m // 12, m % 12 + 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def monthly_rate(annual_rate_pct: float) -> float:
    return annual_rate_pct / 100 / 12


def emi(principal: float, annual_rate_pct: float, n_months: int) -> float:
    if n_months <= 0:
        raise ValueError("term must be positive")
    r = monthly_rate(annual_rate_pct)
    if r == 0:
        return principal / n_months
    f = (1 + r) ** n_months
    return principal * r * f / (f - 1)


def principal_for_emi(instalment: float, annual_rate_pct: float, n_months: int) -> float:
    """The largest principal an instalment repays in n months (present value of an annuity)."""
    if instalment <= 0:
        return 0.0
    r = monthly_rate(annual_rate_pct)
    if r == 0:
        return instalment * n_months
    return instalment * (1 - (1 + r) ** -n_months) / r


def term_for_emi(principal: float, annual_rate_pct: float, instalment: float) -> int | None:
    """Months needed to repay at a fixed instalment; None if the instalment never repays (it does not
    cover the monthly interest)."""
    r = monthly_rate(annual_rate_pct)
    if r == 0:
        return math.ceil(principal / instalment) if instalment > 0 else None
    if instalment <= principal * r:
        return None
    return math.ceil(-math.log(1 - principal * r / instalment) / math.log(1 + r) - 1e-9)


def rate_for_emi(principal: float, instalment: float, n_months: int, hi: float = 99.0) -> float | None:
    """Annual rate (%) at which `instalment` exactly repays `principal` in n months (bisection)."""
    if instalment * n_months < principal:
        return None
    if emi(principal, hi, n_months) < instalment:
        return hi
    lo = 0.0
    for _ in range(100):
        mid = (lo + hi) / 2
        if emi(principal, mid, n_months) > instalment:
            hi = mid
        else:
            lo = mid
    return (lo + hi) / 2


@dataclass(frozen=True)
class RateChange:
    effective_date: date
    new_rate_pct: float
    new_instalment: float


def schedule(principal: float, annual_rate_pct: float, n_months: int, first_due: date,
             rate_changes: list[RateChange] | None = None) -> dict:
    """Row per instalment. Before any change the instalment is the EMI. A rate change applies from the
    first due date on or after its effective date, with the instalment the bank set. If that instalment
    does not cover interest the balance grows: flagged as negative amortization."""
    changes = sorted(rate_changes or [], key=lambda c: c.effective_date)
    rate, inst = annual_rate_pct, round(emi(principal, annual_rate_pct, n_months), 2)
    bal, rows, k, negative, changed = principal, [], 0, False, False
    while bal > 0.005 and k < MAX_ROWS:
        due = add_months(first_due, k)
        while changes and changes[0].effective_date <= due:
            c = changes.pop(0)
            rate, inst, changed = c.new_rate_pct, round(c.new_instalment, 2), True
        interest = round(bal * monthly_rate(rate), 2)
        pay = inst
        if interest >= pay:
            negative = True
        last_contract_row = k == n_months - 1 and not changed      # final payment absorbs paisa rounding
        if bal + interest <= pay or last_contract_row:
            pay = round(bal + interest, 2)
        prin = round(pay - interest, 2)
        closing = round(bal - prin, 2)
        rows.append({"no": k + 1, "due_date": due.isoformat(), "rate_pct": rate, "opening": round(bal, 2), "instalment": pay,
                     "interest": interest, "principal": prin, "closing": max(closing, 0.0)})
        bal = closing
        k += 1
    closed = bal <= 0.005
    return {"rows": rows, "n_instalments": len(rows), "closed": closed, "negative_amortization": negative or not closed,
            "total_interest": round(sum(r["interest"] for r in rows), 2), "total_paid": round(sum(r["instalment"] for r in rows), 2),
            "contract_months": n_months, "extra_months": max(0, len(rows) - n_months) if closed else None}


def balance_after(principal: float, annual_rate_pct: float, n_months: int, paid: int) -> float:
    """Outstanding principal after `paid` scheduled EMIs (closed form)."""
    r = monthly_rate(annual_rate_pct)
    e = emi(principal, annual_rate_pct, n_months)
    if r == 0:
        return max(principal - e * paid, 0.0)
    return max(principal * (1 + r) ** paid - e * ((1 + r) ** paid - 1) / r, 0.0)


def prepayment(principal: float, annual_rate_pct: float, n_months: int, paid: int, lump_sum: float) -> dict:
    """Savings from a lump-sum prepayment right after instalment `paid`: (a) keep the instalment and
    finish earlier, (b) keep the end date and pay a lower instalment."""
    if not 0 <= paid < n_months:
        raise ValueError("paid must be between 0 and term - 1")
    e = emi(principal, annual_rate_pct, n_months)
    bal = balance_after(principal, annual_rate_pct, n_months, paid)
    remaining = n_months - paid
    base_interest = e * remaining - bal
    lump = min(lump_sum, bal)
    new_bal = bal - lump
    if new_bal <= 0.005:
        return {"balance_before": round(bal, 2), "lump_sum": round(lump, 2), "closes_loan": True,
                "keep_instalment": {"months_saved": remaining, "interest_saved": round(base_interest, 2)},
                "keep_term": {"new_instalment": 0.0, "interest_saved": round(base_interest, 2)}}
    m = term_for_emi(new_bal, annual_rate_pct, e) or remaining
    # interest when keeping the instalment: simulate exactly
    s = schedule(new_bal, annual_rate_pct, m, date(2000, 1, 1), [RateChange(date(1999, 1, 1), annual_rate_pct, e)])
    keep_inst_interest = s["total_interest"]
    e2 = emi(new_bal, annual_rate_pct, remaining)
    keep_term_interest = e2 * remaining - new_bal
    return {"balance_before": round(bal, 2), "lump_sum": round(lump, 2), "closes_loan": False,
            "keep_instalment": {"instalment": round(e, 2), "months_left": s["n_instalments"], "months_saved": remaining - s["n_instalments"],
                                "interest_saved": round(base_interest - keep_inst_interest, 2)},
            "keep_term": {"new_instalment": round(e2, 2), "months_left": remaining, "interest_saved": round(base_interest - keep_term_interest, 2)}}
