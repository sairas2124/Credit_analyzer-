"""Loan servicing from the schedule and payment confirmations: balance, overdue, class and provision,
reminders and red alerts, and the rate-rise-absorbed flag. No money moves: payments are confirmations
entered by the borrower and verified by a manager; only verified amounts count."""
from __future__ import annotations

from datetime import date, timedelta

from kista.calc import loan as L
from kista.calc.fmt import both_dates, npr, npr_ne
from kista.calc.tools import provision
from kista.rules import RuleSet

REMIND_DAYS = 7


def rate_rise_flags(principal: float, rate: float, term: int, first_due: date, changes: list[L.RateChange]) -> list[dict]:
    """Flag each rate rise that the bank absorbed without raising the instalment (NRB rule in the
    brief): the loan silently gets longer, or the balance stops falling."""
    out, cur_rate, cur_inst = [], rate, round(L.emi(principal, rate, term), 2)
    for i, c in enumerate(sorted(changes, key=lambda c: c.effective_date)):
        if c.new_rate_pct > cur_rate and c.new_instalment <= cur_inst + 0.5:
            s = L.schedule(principal, rate, term, first_due, sorted(changes, key=lambda c: c.effective_date)[: i + 1])
            neg = s["negative_amortization"]
            en = (f"On {c.effective_date.isoformat()} the rate rose from {cur_rate:g}% to {c.new_rate_pct:g}% but the instalment stayed at "
                  f"{npr(c.new_instalment, False)}. " + ("The instalment no longer covers interest: the debt grows."
                                                          if neg else f"The loan now runs {s['extra_months']} months longer than agreed."))
            ne = (f"{c.effective_date.isoformat()} मा ब्याजदर {cur_rate:g}% बाट {c.new_rate_pct:g}% पुग्यो तर किस्ता {npr_ne(c.new_instalment)} नै रह्यो। "
                  + ("किस्ताले ब्याज पनि धान्दैन: ऋण बढ्दैछ।" if neg else f"कर्जा सम्झौताभन्दा {s['extra_months']} महिना लामो भयो।"))
            out.append({"id": "rate_rise_absorbed", "effective_date": c.effective_date.isoformat(), "old_rate": cur_rate,
                        "new_rate": c.new_rate_pct, "instalment": c.new_instalment, "negative_amortization": neg,
                        "extra_months": s["extra_months"], "en": en, "ne": ne})
        cur_rate, cur_inst = c.new_rate_pct, c.new_instalment
    return out


def loan_status(loan: dict, rate_changes: list[L.RateChange], events: list[dict], rules: RuleSet, as_of: date) -> dict:
    P, rate, n, first = float(loan["principal"]), float(loan["annual_rate_pct"]), int(loan["term_months"]), loan["first_due_date"]
    sch = L.schedule(P, rate, n, first, rate_changes)
    verified: dict[int, float] = {}
    pending: dict[int, dict] = {}
    for e in sorted(events, key=lambda e: e["seq"]):
        k = int(e["instalment_no"])
        if e["event"] == "manager_verified":
            verified[k] = verified.get(k, 0.0) + float(e["amount"])
            pending.pop(k, None)
        elif e["event"] == "manager_rejected":
            pending.pop(k, None)
        else:
            pending[k] = {"instalment_no": k, "amount": float(e["amount"]), "paid_on": e["paid_on"].isoformat(), "reference": e.get("reference")}
    rows, outstanding, oldest_unpaid, overdue_amount, next_due = [], P, None, 0.0, None
    for r in sch["rows"]:
        due = date.fromisoformat(r["due_date"])
        paid = verified.get(r["no"], 0.0)
        state = "paid" if paid >= r["instalment"] - 0.5 else "pending" if r["no"] in pending else "due" if due >= as_of else "overdue"
        if state == "paid":
            outstanding -= r["principal"]
        elif due < as_of:
            overdue_amount += r["instalment"] - paid
            oldest_unpaid = oldest_unpaid or due
        rows.append({**r, "paid_verified": round(paid, 2), "state": state, "due_bs": both_dates(due)["bs"]})
        if next_due is None and state != "paid" and due >= as_of:
            next_due = rows[-1]
    overdue_days = (as_of - oldest_unpaid).days if oldest_unpaid else 0
    prov = provision(outstanding, overdue_days, rules)
    alerts = []
    if overdue_days > 0:
        alerts.append({"kind": "red", "en": f"Instalment overdue by {overdue_days} days: {npr(overdue_amount, False)} unpaid. Please pay or contact the bank.",
                       "ne": f"किस्ता {overdue_days} दिन ढिलो: {npr_ne(overdue_amount)} बाँकी। कृपया तिर्नुहोस् वा बैंकमा सम्पर्क गर्नुहोस्।"})
    if next_due and date.fromisoformat(next_due["due_date"]) <= as_of + timedelta(days=REMIND_DAYS):
        d = date.fromisoformat(next_due["due_date"])
        alerts.append({"kind": "reminder", "en": f"Instalment {next_due['no']} of {npr(next_due['instalment'], False)} is due on {d.isoformat()} ({both_dates(d)['bs']} BS).",
                       "ne": f"किस्ता {next_due['no']} ({npr_ne(next_due['instalment'])}) {both_dates(d)['bs']} वि.सं. मा तिर्नुपर्छ।"})
    flags = rate_rise_flags(P, rate, n, first, rate_changes)
    for f in flags:
        alerts.append({"kind": "warning", "en": f["en"], "ne": f["ne"]})
    paid_rows = [r for r in rows if r["state"] == "paid"]
    return {"loan_id": loan["id"], "outstanding": round(outstanding, 2), "overdue_days": overdue_days, "overdue_amount": round(overdue_amount, 2),
            "classification": prov, "next_due": next_due, "pending_confirmations": list(pending.values()), "alerts": alerts,
            "rate_rise_flags": flags, "schedule": {**sch, "rows": rows}, "principal_paid": round(sum(r["principal"] for r in paid_rows), 2),
            "interest_paid": round(sum(r["interest"] for r in paid_rows), 2), "as_of": both_dates(as_of)}
