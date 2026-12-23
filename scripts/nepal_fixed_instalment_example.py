"""Worked example: a home loan whose monthly instalment stays fixed while its rate rises.

Illustrative arithmetic only (no borrower data). Writes reports/nepal/fixed_instalment_example.csv.
"""
import csv
import math
from pathlib import Path

PRINCIPAL = 10_000_000  # NPR 1 crore
BASE_RATE = 0.07        # illustrative
OUT = Path(__file__).resolve().parents[1] / "reports/nepal/fixed_instalment_example.csv"


def instalment(principal: float, rate: float, months: int) -> float:
    r = rate / 12
    return principal * r / (1 - (1 + r) ** -months)


def months_to_repay(principal: float, rate: float, payment: float) -> float | None:
    """Months needed at a fixed payment, or None if the payment never covers the interest."""
    r = rate / 12
    if payment <= principal * r:
        return None
    return -math.log(1 - principal * r / payment) / math.log(1 + r)


rows = []
for years in (15, 20, 30, 40):
    emi = instalment(PRINCIPAL, BASE_RATE, years * 12)
    for rise in (0, 0.005, 0.01, 0.02, 0.03):
        rate = BASE_RATE + rise
        n = months_to_repay(PRINCIPAL, rate, emi)
        balance = PRINCIPAL
        for _ in range(60):
            balance = balance * (1 + rate / 12) - emi
        rows.append({
            "principal_npr": PRINCIPAL, "term_years": years, "base_rate_pct": 7.0,
            "rate_after_rise_pct": round(rate * 100, 2), "fixed_instalment_npr": round(emi),
            "first_month_interest_npr": round(PRINCIPAL * rate / 12),
            "years_to_repay": "never" if n is None else round(n / 12, 1),
            "balance_after_5y_npr": round(balance),
            "break_even_rate_pct": round(emi * 12 / PRINCIPAL * 100, 2),
        })
OUT.parent.mkdir(parents=True, exist_ok=True)
with OUT.open("w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0]))
    w.writeheader()
    w.writerows(rows)
