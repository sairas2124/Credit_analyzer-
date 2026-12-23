"""Manager tools: maximum safe loan and alternative offers, stress test, instalment-trap rate,
realisable collateral value, next documents to check, provision by overdue. All rule-based."""
from __future__ import annotations

from datetime import date

from kista.calc import loan as L
from kista.calc.assess import (HOME, assess, dti_limit_path, eligible_income, existing_instalments, ltv_limit_path,
                               metrics, security_value, working_capital_limit)
from kista.calc.fmt import npr, npr_ne, pct, years_between
from kista.rules import RuleSet


def _term_cap_months(inp: dict, rules: RuleSet, as_of: date) -> int:
    """Longest term the rules allow: product cap, age at loan end, and visa / contract end when that
    income is counted."""
    caps = [rules.v("nrb.home_first.max_term_years") * 12] if inp["product"] == "home_first" else [480]
    b = inp.get("borrower") or {}
    if b.get("date_of_birth"):
        caps.append(int((rules.v("policy.max_age_at_maturity") - years_between(b["date_of_birth"], as_of)) * 12))
    kinds = {i["kind"] for i in inp.get("incomes", [])}
    for fld, kind in (("visa_end", "remittance"), ("employment_end", "salary")):
        if b.get(fld) and kind in kinds and b[fld] > as_of:
            caps.append(int(years_between(as_of, b[fld]) * 12))
    return max(1, min(caps))


def max_safe_loan(inp: dict, rules: RuleSet, term: int | None = None, rate: float | None = None) -> dict:
    """Largest amount that passes every hard limit (LTV, DTI, product and working-capital caps) at the
    given term and rate. 'binding' names the limit that sets it."""
    term = term or int(inp["term_months"])
    rate = float(inp["annual_rate_pct"]) if rate is None else rate
    lim: dict[str, float] = {}
    lp = ltv_limit_path(inp)
    val = security_value(inp)
    if lp and rules.v(lp) is not None and val:
        lim["ltv"] = rules.v(lp) * val
    dp = dti_limit_path(inp["product"])
    inc = eligible_income(inp, rules)["counted"]
    if dp:
        capacity = rules.v(dp) * inc - existing_instalments(inp)
        lim["dti"] = max(0.0, L.principal_for_emi(capacity, rate, term))
    if inp["product"] == "home_first":
        lim["product_cap"] = rules.v("nrb.home_first.max_amount_npr")
    if inp["product"] == "working_capital" and inp.get("annual_sales") is not None:
        lim["working_capital"] = working_capital_limit(inp, rules)["limit"]
    if not lim:
        return {"max_amount": None, "binding": None, "limits": {}, "term_months": term, "annual_rate_pct": rate}
    binding = min(lim, key=lim.get)
    amt = float(int(lim[binding] // 1000) * 1000)                 # round down to Rs 1,000
    return {"max_amount": amt, "binding": binding, "limits": {k: round(v, 2) for k, v in lim.items()},
            "term_months": term, "annual_rate_pct": rate, "emi": round(L.emi(amt, rate, term), 2) if amt > 0 else 0.0}


def offers(inp: dict, rules: RuleSet, as_of: date | None = None) -> dict:
    as_of = as_of or inp.get("application_date") or date.today()
    amount, term, rate = float(inp["amount"]), int(inp["term_months"]), float(inp["annual_rate_pct"])
    base = max_safe_loan(inp, rules)
    alts = []
    if base["max_amount"] is not None and base["max_amount"] < amount:
        alts.append({"kind": "lower_amount", "amount": base["max_amount"], "term_months": term, "emi": base["emi"],
                     "en": f"Lend {npr(base['max_amount'])} over the same term (limited by {base['binding'].replace('_', ' ')}).",
                     "ne": f"उही अवधिमा {npr_ne(base['max_amount'])} कर्जा ({base['binding']} सीमाले)।"})
    cap = _term_cap_months(inp, rules, as_of)
    if cap > term:
        longer = max_safe_loan(inp, rules, term=cap)
        if longer["max_amount"] and longer["max_amount"] > (base["max_amount"] or 0):
            need = next((t for t in range(term + 12, cap + 1, 12) if (max_safe_loan(inp, rules, term=t)["max_amount"] or 0) >= amount), None)
            t = need or cap
            alts.append({"kind": "longer_term", "amount": min(amount, max_safe_loan(inp, rules, term=t)["max_amount"]), "term_months": t,
                         "emi": round(L.emi(min(amount, max_safe_loan(inp, rules, term=t)["max_amount"]), rate, t), 2),
                         "en": f"A {t // 12}-year term (longest allowed: {cap // 12} years {cap % 12} months) lowers the instalment; more total interest is paid.",
                         "ne": f"{t // 12} वर्षको अवधि (अधिकतम {cap // 12} वर्ष {cap % 12} महिना) ले किस्ता घटाउँछ; कुल ब्याज बढी तिरिन्छ।"})
    lp = ltv_limit_path(inp)
    val = security_value(inp)
    if lp and rules.v(lp) and val and amount / val > rules.v(lp):
        extra = amount / rules.v(lp) - val
        alts.append({"kind": "more_collateral", "additional_value": round(extra, 2), "amount": amount, "term_months": term,
                     "en": f"Add collateral worth about {npr(extra)} more (or a larger down payment) so loan-to-value fits {pct(rules.v(lp), 0)}.",
                     "ne": f"करिब {npr_ne(extra)} थप धितो (वा बढी आफ्नो लगानी) ले कर्जा-मूल्य अनुपात {pct(rules.v(lp), 0)} भित्र पर्छ।"})
    return {"max_safe": base, "term_cap_months": cap, "alternatives": alts}


def stress(inp: dict, rules: RuleSet) -> dict:
    """Each shock alone and all together. Shown to the manager; does not change the decision."""
    s = rules.v("policy.stress")
    rate = float(inp["annual_rate_pct"])
    dp, lp = dti_limit_path(inp["product"]), ltv_limit_path(inp)
    dlim = rules.v(dp) if dp else None
    llim = rules.v(lp) if lp else None
    scen = {"base": {}, "rate_up": {"rate": rate + s["rate_up_pp"]},
            "income_down": {"income_scale": {"_all": s["income_down"], "remittance": s["income_down"]}},
            "remittance_down": {"income_scale": {"remittance": s["remittance_down"]}},
            "property_value_down": {"value_scale": 1 - s["property_value_down"]},
            "combined": {"rate": rate + s["rate_up_pp"], "income_scale": {"_all": s["income_down"], "remittance": max(s["income_down"], s["remittance_down"])},
                         "value_scale": 1 - s["property_value_down"]}}
    out = []
    for name, kw in scen.items():
        m = metrics(inp, rules, **kw)
        out.append({"scenario": name, "emi": round(m["emi"], 2), "dti": m["dti"], "ltv": m["ltv"],
                    "dti_ok": None if dlim is None or m["dti"] is None else m["dti"] <= dlim,
                    "ltv_ok": None if llim is None or m["ltv"] is None else m["ltv"] <= llim})
    return {"settings": s, "dti_limit": dlim, "ltv_limit": llim, "scenarios": out, "decides": False,
            "rule": rules.cite("policy.stress")}


def trap_rates(inp: dict, rules: RuleSet) -> dict:
    """(1) The rate at which the instalment breaks the DTI limit. (2) The rate at which a FIXED
    instalment no longer covers interest: if rates rise past it and the bank keeps the instalment,
    the debt grows (the instalment trap)."""
    amount, term = float(inp["amount"]), int(inp["term_months"])
    e = L.emi(amount, float(inp["annual_rate_pct"]), term)
    dp = dti_limit_path(inp["product"])
    breach = None
    if dp:
        cap = rules.v(dp) * eligible_income(inp, rules)["counted"] - existing_instalments(inp)
        breach = L.rate_for_emi(amount, cap, term) if cap > 0 else 0.0
    return {"dti_breach_rate_pct": None if breach is None else round(breach, 3),
            "interest_only_rate_pct": round(e / amount * 12 * 100, 3),
            "current_rate_pct": float(inp["annual_rate_pct"]),
            "en": (f"At about {breach:.2f}% the instalment would break the DTI limit. " if breach is not None else "")
                  + f"If the instalment stays at {npr(e, False)} and the rate rises above {e / amount * 1200:.2f}%, interest exceeds the instalment and the debt grows.",
            "ne": (f"करिब {breach:.2f}% ब्याजदरमा किस्ताले DTI सीमा नाघ्छ। " if breach is not None else "")
                  + f"किस्ता {npr_ne(e)} नै रहँदा ब्याजदर {e / amount * 1200:.2f}% भन्दा माथि गए ब्याज किस्ताभन्दा बढी हुन्छ र ऋण बढ्छ।"}


def realisable(collateral: list[dict], rules: RuleSet, annual_rate_pct: float, loan_amount: float | None = None) -> dict:
    """Value the bank could expect from a forced sale: market value less haircut and auction cost,
    discounted at the loan rate for the months an auction takes."""
    tab = rules.v("policy.collateral")
    rows, total = [], 0.0
    for c in collateral:
        t = tab.get(c["kind"], tab["other"])
        mv = float(c["market_value"])
        net = mv * (1 - t["haircut"]) * (1 - t["auction_cost"]) / (1 + annual_rate_pct / 100) ** (t["auction_months"] / 12)
        rows.append({"kind": c["kind"], "market_value": mv, "haircut": t["haircut"], "auction_months": t["auction_months"],
                     "auction_cost": t["auction_cost"], "realisable": round(net, 2)})
        total += net
    return {"items": rows, "total_realisable": round(total, 2),
            "coverage": (total / loan_amount) if loan_amount else None, "rule": rules.cite("policy.collateral")}


DOC_HINTS = {
    "salary": ("salary certificate and 6 months of bank statements", "तलब प्रमाणपत्र र ६ महिनाको बैंक विवरण"),
    "remittance": ("remittance receipts for 12 months and the visa / work permit", "१२ महिनाको विप्रेषण रसिद र भिसा / श्रम स्वीकृति"),
    "business": ("audited accounts or tax returns (PAN/VAT) for 2 years", "२ वर्षको लेखापरीक्षित हिसाब वा कर विवरण (PAN/VAT)"),
    "agriculture": ("sales receipts or cooperative records for the last harvests", "पछिल्ला बालीको बिक्री रसिद वा सहकारी अभिलेख"),
    "rental": ("rental agreement and rent receipts", "भाडा सम्झौता र भाडा रसिद"),
    "pension": ("pension book or payment letter", "निवृत्तिभरण पुस्तिका वा भुक्तानी पत्र"),
    "other": ("proof of the other income", "अन्य आम्दानीको प्रमाण"),
}


def next_documents(inp: dict, result: dict) -> list[dict]:
    """Top 1-3 documents to check next, chosen by what most affects the decision: missing data first,
    then CIB, then the largest declared (unverified) income, then the valuation."""
    out: list[dict] = []
    ids = {r["id"] for r in result["reasons"] if r["status"] in ("refer", "decline")}
    if "cib.not_checked" in ids or "blacklist.not_checked" in ids:
        out.append({"doc": "CIB credit report (with blacklist status)", "doc_ne": "CIB कर्जा सूचना प्रतिवेदन (कालोसूची स्थितिसहित)",
                    "why": "the decision cannot be completed without it", "why_ne": "यो बिना निर्णय पूरा हुँदैन"})
    for x in result["missing"]:
        if x["field"] in ("property_value", "collateral"):
            out.append({"doc": "independent valuation report and land ownership certificate (Lalpurja)", "doc_ne": "स्वतन्त्र मूल्याङ्कन प्रतिवेदन र जग्गाधनी प्रमाणपुर्जा",
                        "why": "loan-to-value cannot be checked", "why_ne": "कर्जा-मूल्य अनुपात जाँच्न सकिँदैन"})
            break
    declared = sorted((i for i in inp.get("incomes", []) if i["basis"] == "declared"), key=lambda i: -float(i["monthly_amount"]))
    for i in declared:
        en, ne = DOC_HINTS.get(i["kind"], DOC_HINTS["other"])
        out.append({"doc": en, "doc_ne": ne, "why": f"{i['kind']} income of {npr(float(i['monthly_amount']), False)} a month is declared, not verified",
                    "why_ne": f"मासिक {npr_ne(float(i['monthly_amount']))} {i['kind']} आम्दानी घोषित मात्र हो"})
    if inp["product"] in HOME and not out:
        out.append({"doc": "building permit and approved drawings (floor area)", "doc_ne": "भवन निर्माण इजाजत र स्वीकृत नक्सा (क्षेत्रफल)",
                    "why": "confirms the first-home floor-area rule", "why_ne": "पहिलो घरको क्षेत्रफल नियम पुष्टि गर्छ"})
    seen, uniq = set(), []
    for d in out:
        if d["doc"] not in seen:
            seen.add(d["doc"]); uniq.append(d)
    return uniq[:3]


def provision(outstanding: float, overdue_days: int, rules: RuleSet) -> dict:
    """Loan class and provision by months overdue (1 month counted as 30 days: assumption)."""
    months = overdue_days / 30
    for b in rules.v("nrb.provision.buckets"):
        if b["max_overdue_months"] is None or months <= b["max_overdue_months"]:
            return {"class": b["class"], "rate": b["rate"], "overdue_days": overdue_days, "overdue_months": round(months, 2),
                    "provision": round(outstanding * b["rate"], 2), "rule": rules.cite("nrb.provision.buckets"),
                    "month_basis": "1 month = 30 days (assumption)"}
    raise AssertionError("provision table must end with an open bucket")


def what_if(inp: dict, rules: RuleSet, changes: dict) -> dict:
    """Same before/after shape as the US API's /predict/what-if, on rule outcomes."""
    allowed = {"amount", "term_months", "annual_rate_pct", "property_value", "vehicle_value"}
    bad = set(changes) - allowed
    if bad:
        raise ValueError(f"cannot change: {sorted(bad)}")
    before = assess(inp, rules)
    after = assess({**inp, **changes}, rules)
    changed = [r for r in after["reasons"] if r["status"] != next((x["status"] for x in before["reasons"] if x["id"] == r["id"]), None)]
    return {"changes": changes, "outcome_before": before["outcome"], "outcome_after": after["outcome"],
            "metrics_before": before["metrics"], "metrics_after": after["metrics"], "reasons_changed": changed}
