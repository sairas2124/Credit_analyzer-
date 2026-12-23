"""Portfolio monitoring. Every output here is a FLAG for a person to look at; none of it changes a
decision. Early warning, concentration, evergreening, loan-use, network and hazard checks."""
from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta

from kista.calc.fmt import bs_quarter_ends, npr, npr_ne, to_bs


def early_warning(st: dict, loan: dict, borrower: dict, events: list[dict], hazards: list[dict], incomes: list[dict],
                  statement: dict | None, uses: list[dict], th: dict, as_of: date) -> list[dict]:
    out = []

    def f(cid, level, en, ne):
        out.append({"id": cid, "level": level, "en": en, "ne": ne, "decides": False})
    if st["overdue_days"] > 0:
        f("overdue", "high" if st["overdue_days"] > 90 else "medium", f"{st['overdue_days']} days overdue ({st['classification']['class']}).",
          f"{st['overdue_days']} दिन ढिलो ({st['classification']['class']})।")
    due = {r["no"]: date.fromisoformat(r["due_date"]) for r in st["schedule"]["rows"]}
    late = [e for e in events if e["event"] == "manager_verified" and e["instalment_no"] in due
            and (e["paid_on"] - due[e["instalment_no"]]).days > th["late_days"]]
    if len(late) >= 2:
        f("late_pattern", "medium", f"{len(late)} instalments were paid more than {th['late_days']} days late.",
          f"{len(late)} किस्ता {th['late_days']} दिनभन्दा ढिलो तिरिए।")
    partial = [r for r in st["schedule"]["rows"] if 0 < r["paid_verified"] < r["instalment"] - 0.5]
    if partial:
        f("partial", "medium", f"{len(partial)} instalments were paid only in part.", f"{len(partial)} किस्ता आंशिक मात्र तिरिए।")
    for x in st["rate_rise_flags"]:
        f("rate_rise_absorbed", "high" if x["negative_amortization"] else "medium", x["en"], x["ne"])
    kinds = {i["kind"] for i in incomes}
    v = borrower.get("visa_end")
    if v and "remittance" in kinds and as_of <= v <= as_of + timedelta(days=30 * th["visa_end_months"]):
        f("visa_end", "medium", f"Visa / work permit ends on {v.isoformat()}; remittance income may stop.",
          f"भिसा / श्रम स्वीकृति {v.isoformat()} मा सकिन्छ; विप्रेषण आम्दानी रोकिन सक्छ।")
    soon = {(as_of.month + k - 1) % 12 + 1 for k in range(0, 3)}
    for h in hazards:
        if soon & set(h["months"]):
            f("hazard_season", h["level"], f"{h['hazard'].title()} season ({h['level']}) is near for the borrower's district.",
              f"ऋणीको जिल्लामा {h['hazard']} मौसम ({h['level']}) नजिक छ।")
    if statement and statement.get("income_gap") is not None and statement["income_gap"] > th["statement_income_gap"]:
        f("statement_gap", "medium", f"Bank statement credits are {100 * statement['income_gap']:.0f}% below the income given.",
          f"बैंक विवरणको जम्मा दिइएको आम्दानीभन्दा {100 * statement['income_gap']:.0f}% कम छ।")
    if statement and statement.get("possible_hidden_debt"):
        f("hidden_debt", "high", f"{len(statement['possible_hidden_debt'])} recurring payments in the statement look like undeclared instalments.",
          f"बैंक विवरणमा {len(statement['possible_hidden_debt'])} नियमित भुक्तानी अघोषित किस्ताजस्ता देखिन्छन्।")
    used = sum(float(u["amount"]) for u in uses if u["verified"])
    if (as_of - loan["disbursed_on"]).days > 90 and used < 0.5 * float(loan["principal"]):
        f("loan_use", "medium", f"Only {npr(used, False)} of {npr(float(loan['principal']), False)} has verified use after 90 days.",
          f"९० दिनपछि {npr_ne(float(loan['principal']))} मध्ये {npr_ne(used)} को मात्र प्रयोग प्रमाणित।")
    return out


def concentration(rows: list[dict], key: str) -> dict:
    tot = sum(r["outstanding"] for r in rows)
    g: dict[str, float] = defaultdict(float)
    for r in rows:
        g[r.get(key) or "not given"] += r["outstanding"]
    parts = sorted(({"group": k, "outstanding": round(v, 2), "share": v / tot if tot else 0.0} for k, v in g.items()), key=lambda x: -x["outstanding"])
    return {"by": key, "total": round(tot, 2), "groups": parts, "hhi": round(sum(p["share"] ** 2 for p in parts), 4),
            "largest_share": parts[0]["share"] if parts else None}


def evergreening(loans: list[dict], overdue_at, verified_events: dict[int, list[dict]], th: dict) -> list[dict]:
    """loans: all loans (any borrower). overdue_at(loan, d) -> days overdue on date d.
    Flags: (1) new loan while another loan of the borrower was overdue; (2) an overdue loan repaid soon
    after a new disbursement to the same borrower; (3) disbursement in the days before a BS quarter end."""
    out = []
    by_b: dict[int, list[dict]] = defaultdict(list)
    for ln in loans:
        by_b[ln["borrower_id"]].append(ln)
    for b, ls in by_b.items():
        for new in ls:
            for old in ls:
                if old["id"] == new["id"] or old["disbursed_on"] >= new["disbursed_on"]:
                    continue
                od = overdue_at(old, new["disbursed_on"])
                if od > 0:
                    out.append({"id": "new_loan_while_overdue", "loan_id": new["id"], "other_loan_id": old["id"], "decides": False,
                                "en": f"Loan {new['id']} was disbursed on {new['disbursed_on']} while loan {old['id']} was {od} days overdue.",
                                "ne": f"कर्जा {old['id']} {od} दिन ढिलो हुँदा कर्जा {new['id']} {new['disbursed_on']} मा दिइयो।"})
                    win = new["disbursed_on"] + timedelta(days=th["evergreen_days"])
                    paid = [e for e in verified_events.get(old["id"], []) if new["disbursed_on"] <= e["paid_on"] <= win]
                    if paid:
                        out.append({"id": "repaid_from_new_loan", "loan_id": new["id"], "other_loan_id": old["id"], "decides": False,
                                    "en": f"Overdue loan {old['id']} received {len(paid)} payments within {th['evergreen_days']} days after loan {new['id']} was disbursed.",
                                    "ne": f"कर्जा {new['id']} दिएको {th['evergreen_days']} दिनभित्र ढिलो कर्जा {old['id']} मा {len(paid)} भुक्तानी आयो।"})
    for ln in loans:
        d = ln["disbursed_on"]
        bs = to_bs(d)
        if bs is None:
            continue
        y = int(bs[:4])
        for qe in bs_quarter_ends(y - 1) + bs_quarter_ends(y):
            if 0 <= (qe - d).days <= th["quarter_end_days"]:
                out.append({"id": "quarter_end", "loan_id": ln["id"], "decides": False,
                            "en": f"Loan {ln['id']} was disbursed {(qe - d).days} days before the quarter end ({qe.isoformat()}, {to_bs(qe)} BS).",
                            "ne": f"कर्जा {ln['id']} त्रैमास अन्त्य ({to_bs(qe)} वि.सं.) भन्दा {(qe - d).days} दिन अघि दिइयो।"})
                break
    return out


def network(borrowers: list[dict], guarantees: list[dict], collateral: list[dict]) -> dict:
    """Nodes: borrowers, outside guarantors, collateral plots. Edges: guarantees and pledges.
    Flags: mutual guarantees, and one plot pledged for more than one borrower."""
    nodes, edges, flags = {}, [], []
    for b in borrowers:
        nodes[f"b{b['id']}"] = {"id": f"b{b['id']}", "kind": "borrower", "label": b["full_name"], "is_example": b["is_example"]}
    for g in guarantees:
        src = f"b{g['guarantor_borrower_id']}" if g["guarantor_borrower_id"] else f"g:{g['guarantor_name'].strip().lower()}"
        if src not in nodes:
            nodes[src] = {"id": src, "kind": "guarantor", "label": g["guarantor_name"]}
        edges.append({"from": src, "to": f"b{g['borrower_id']}", "kind": "guarantees", "application_id": g["application_id"]})
    plots: dict[str, set] = defaultdict(set)
    for c in collateral:
        if not c.get("plot_ref"):
            continue
        pid = f"p:{c['plot_ref'].strip().upper()}"
        nodes.setdefault(pid, {"id": pid, "kind": "collateral", "label": c["plot_ref"].strip().upper()})
        edges.append({"from": pid, "to": f"b{c['borrower_id']}", "kind": "pledged_for", "application_id": c["application_id"]})
        plots[pid].add(c["borrower_id"])
    pairs = {(e["from"], e["to"]) for e in edges if e["kind"] == "guarantees"}
    for a, b in sorted(pairs):
        if (b, a) in pairs and a < b:
            flags.append({"id": "mutual_guarantee", "nodes": [a, b], "decides": False,
                          "en": f"{nodes[a]['label']} and {nodes[b]['label']} guarantee each other.",
                          "ne": f"{nodes[a]['label']} र {nodes[b]['label']} एकअर्काका जमानी छन्।"})
    for pid, bs in plots.items():
        if len(bs) > 1:
            flags.append({"id": "shared_collateral", "nodes": [pid, *[f"b{x}" for x in sorted(bs)]], "decides": False,
                          "en": f"Plot {nodes[pid]['label']} is pledged for {len(bs)} different borrowers.",
                          "ne": f"जग्गा {nodes[pid]['label']} {len(bs)} फरक ऋणीका लागि धितो राखिएको छ।"})
    return {"nodes": list(nodes.values()), "edges": edges, "flags": flags}
