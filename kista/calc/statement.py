"""Bank statement CSV analysis: monthly credits and debits, income cross-check, remittance and
salary-like credits, recurring debits that look like instalments (hidden debt), returned cheques.
Only the monthly summary is kept; the rows are not stored."""
from __future__ import annotations

import csv
import io
import re
from collections import defaultdict
from datetime import date, datetime

COLS = {"date": ("date", "txn date", "transaction date", "value date", "मिति"),
        "description": ("description", "particulars", "narration", "remarks", "details", "विवरण"),
        "debit": ("debit", "withdrawal", "withdraw", "dr", "debit amount", "निकासी"),
        "credit": ("credit", "deposit", "cr", "credit amount", "जम्मा"),
        "balance": ("balance", "closing balance", "मौज्दात")}
REMIT = re.compile(r"remit|ime\b|prabhu|western union|moneygram|city express|विप्रेषण", re.I)
LOAN = re.compile(r"\bemi\b|loan|kista|किस्ता|instal", re.I)
RETURNED = re.compile(r"return|bounce|insufficient|dishonou?r", re.I)
MAX_ROWS = 20_000


def _num(s: str | None) -> float:
    s = (s or "").replace(",", "").replace("Rs", "").replace("रु", "").strip()
    if s in ("", "-"):
        return 0.0
    return float(s)


def _date(s: str) -> date:
    s = s.strip()
    for f in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%m/%d/%Y", "%d %b %Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(s, f).date()
        except ValueError:
            continue
    raise ValueError("unrecognised date format (use YYYY-MM-DD, AD)")


def parse(text: str) -> list[dict]:
    rd = csv.DictReader(io.StringIO(text))
    if not rd.fieldnames:
        raise ValueError("empty file")
    m = {}
    for key, names in COLS.items():
        for f in rd.fieldnames:
            if f and f.strip().lower() in names:
                m[key] = f
                break
    if not {"date", "debit", "credit"} <= set(m):
        raise ValueError("need columns: date, debit (or withdrawal), credit (or deposit)")
    rows = []
    for i, r in enumerate(rd):
        if i >= MAX_ROWS:
            raise ValueError(f"more than {MAX_ROWS} rows")
        if not (r.get(m["date"]) or "").strip():
            continue
        rows.append({"date": _date(r[m["date"]]), "description": (r.get(m.get("description", ""), "") or "").strip(),
                     "debit": abs(_num(r.get(m["debit"]))), "credit": abs(_num(r.get(m["credit"]))),
                     "balance": _num(r.get(m["balance"])) if "balance" in m else None})
    if not rows:
        raise ValueError("no transactions")
    return rows


def _recurring(items: list[tuple[str, float]], tol: float, min_months: int) -> list[dict]:
    """Groups amounts (by month) that repeat within tol in at least min_months distinct months."""
    groups: list[dict] = []
    for month, amt in sorted(items, key=lambda x: x[1]):
        for g in groups:
            if abs(amt - g["amount"]) <= tol * g["amount"]:
                g["months"].add(month); g["amounts"].append(amt)
                break
        else:
            groups.append({"amount": amt, "months": {month}, "amounts": [amt]})
    out = []
    for g in groups:
        if len(g["months"]) >= min_months:
            out.append({"amount": round(sum(g["amounts"]) / len(g["amounts"]), 2), "months": sorted(g["months"]), "count": len(g["amounts"])})
    return sorted(out, key=lambda g: -g["amount"])


def analyse(rows: list[dict], declared_monthly_income: float, declared_instalments: list[float]) -> dict:
    by_month: dict[str, dict] = defaultdict(lambda: {"credits": 0.0, "debits": 0.0, "remittance": 0.0})
    credits, debits, loanlike, returned = [], [], [], 0
    for r in rows:
        mo = r["date"].strftime("%Y-%m")
        b = by_month[mo]
        b["credits"] += r["credit"]; b["debits"] += r["debit"]
        if r["credit"] and REMIT.search(r["description"]):
            b["remittance"] += r["credit"]
        if r["credit"]:
            credits.append((mo, r["credit"]))
        if r["debit"]:
            debits.append((mo, r["debit"]))
            if LOAN.search(r["description"]):
                loanlike.append(r["debit"])
        if RETURNED.search(r["description"]):
            returned += 1
    months = sorted(by_month)
    n = len(months)
    avg_c = sum(by_month[m]["credits"] for m in months) / n
    regular_credits = [g for g in _recurring(credits, 0.05, max(3, n // 2)) if g["amount"] >= 5000]
    recurring_debits = [g for g in _recurring(debits, 0.02, max(3, n // 2)) if g["amount"] >= 2000]
    unexplained = [g for g in recurring_debits if not any(abs(g["amount"] - d) <= 0.05 * d for d in declared_instalments if d > 0)]
    gap = 1 - avg_c / declared_monthly_income if declared_monthly_income else None
    bal = [r["balance"] for r in rows if r["balance"] is not None]
    return {"months": [{"month": m, **{k: round(v, 2) for k, v in by_month[m].items()}} for m in months],
            "n_months": n, "from": min(r["date"] for r in rows).isoformat(), "to": max(r["date"] for r in rows).isoformat(),
            "avg_monthly_credits": round(avg_c, 2), "avg_monthly_remittance": round(sum(by_month[m]["remittance"] for m in months) / n, 2),
            "regular_credits": regular_credits, "recurring_debits": recurring_debits,
            "possible_hidden_debt": unexplained, "loan_keyword_debits": len(loanlike), "returned_items": returned,
            "min_balance": min(bal) if bal else None,
            "declared_monthly_income": declared_monthly_income, "income_gap": None if gap is None else round(gap, 4),
            "decides": False}
