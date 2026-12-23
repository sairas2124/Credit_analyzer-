"""Approve / Refer / Decline from rules only, with a plain-language reason (English and Nepali) for
every check and the exact rule version used. Hard NRB limits decline; missing or conflicting data,
CIB results and bank-policy checks refer to a manager; everything else approves.

Inputs never include caste, religion, gender or surname. District is used only for hazard FLAGS,
which (like stress results) are shown but never change the outcome."""
from __future__ import annotations

from datetime import date
from typing import Any

from kista.calc import loan as L
from kista.calc.fmt import npr, npr_ne, pct, years_between
from kista.rules import RuleSet

HOME = ("home_first", "home_other")
BUSINESS = ("working_capital", "business_term")
ORDER = {"pass": 0, "not_set": 1, "refer": 2, "decline": 3}


def _f(x: Any) -> float | None:
    return None if x is None else float(x)


class Checks:
    def __init__(self, rules: RuleSet) -> None:
        self.rules = rules
        self.items: list[dict] = []

    def add(self, cid: str, status: str, en: str, ne: str, *paths: str) -> None:
        self.items.append({"id": cid, "status": status, "en": en, "ne": ne, "rules": [self.rules.cite(p) for p in paths]})


def eligible_income(inp: dict, rules: RuleSet) -> dict:
    """Monthly income that counts. Rental income is excluded for first-home eligibility (NRB rule)."""
    counted, excluded, declared = 0.0, 0.0, 0.0
    by_kind: dict[str, float] = {}
    rental_ok = inp["product"] != "home_first" or rules.v("nrb.home_first.rental_income_counted")
    for i in inp.get("incomes", []):
        amt = float(i["monthly_amount"])
        if i["kind"] == "rental" and not rental_ok:
            excluded += amt
            continue
        counted += amt
        by_kind[i["kind"]] = by_kind.get(i["kind"], 0.0) + amt
        if i["basis"] == "declared":
            declared += amt
    return {"counted": counted, "excluded_rental": excluded, "declared": declared, "by_kind": by_kind,
            "declared_share": (declared / counted) if counted else None}


def dti_limit_path(product: str) -> str | None:
    if product in HOME:
        return "nrb.dti.home_property_max"
    if product in BUSINESS:
        return None                                  # business loans: DSCR instead of DTI
    return "nrb.dti.other_non_business_max"


def ltv_limit_path(inp: dict) -> str | None:
    p = inp["product"]
    if p == "home_first":
        return "nrb.home_first.ltv_max"
    if p == "home_other":
        return "nrb.home_other.ltv_max"
    if p == "vehicle":
        return {"private": "nrb.vehicle.ltv_private", "private_ev": "nrb.vehicle.ltv_private_ev",
                "large_public_ev": "nrb.vehicle.ltv_large_public_ev", "other_public": "nrb.vehicle.ltv_other_public"}.get(inp.get("vehicle_kind") or "")
    return None


def security_value(inp: dict) -> float | None:
    if inp["product"] in HOME:
        return _f(inp.get("property_value"))
    if inp["product"] == "vehicle":
        return _f(inp.get("vehicle_value"))
    return None


def existing_instalments(inp: dict) -> float:
    return sum(float(o["monthly_installment"]) for o in inp.get("obligations", []))


def metrics(inp: dict, rules: RuleSet, amount: float | None = None, term: int | None = None, rate: float | None = None,
            income_scale: dict | None = None, value_scale: float = 1.0) -> dict:
    """LTV, DTI and EMI for the application, or for a variant (what-if, offers, stress)."""
    amount = float(inp["amount"]) if amount is None else amount
    term = int(inp["term_months"]) if term is None else term
    rate = float(inp["annual_rate_pct"]) if rate is None else rate
    inc = eligible_income(inp, rules)
    counted = inc["counted"]
    if income_scale:
        counted = sum(v * (1 - income_scale.get(k, income_scale.get("_all", 0.0))) for k, v in inc["by_kind"].items())
    e = L.emi(amount, rate, term)
    other = existing_instalments(inp)
    dti = (other + e) / counted if counted > 0 else None
    val = security_value(inp)
    ltv = amount / (val * value_scale) if val else None
    return {"amount": amount, "term_months": term, "annual_rate_pct": rate, "emi": e, "existing_instalments": other,
            "eligible_income": counted, "dti": dti, "security_value": val, "ltv": ltv}


def assess(inp: dict, rules: RuleSet, as_of: date | None = None) -> dict:
    as_of = as_of or inp.get("application_date") or date.today()
    ck = Checks(rules)
    margin = rules.v("policy.near_limit_margin")
    p, amount, term = inp["product"], float(inp["amount"]), int(inp["term_months"])
    inc = eligible_income(inp, rules)
    m = metrics(inp, rules)
    missing, conflicts = missing_and_conflicts(inp, rules, as_of)

    # --- data completeness and consistency (refer: a person must look) ---
    for x in missing:
        ck.add("data.missing", "refer", f"Missing: {x['en']}. The rules cannot be checked without it.",
               f"नपुगेको: {x['ne']}। यो बिना नियम जाँच्न सकिँदैन।")
    for x in conflicts:
        ck.add("data.conflict", "refer", f"Conflicting information: {x['en']}.", f"बाझिएको जानकारी: {x['ne']}।")

    # --- CIB and blacklist (entered by the bank officer) ---
    cib = inp.get("cib")
    if cib is None or cib["cib_status"] == "not_checked":
        ck.add("cib.not_checked", "refer", "The CIB report has not been checked yet.", "CIB प्रतिवेदन अझै जाँचिएको छैन।")
    elif cib["cib_status"] == "adverse":
        ck.add("cib.adverse", "refer", "The CIB report shows adverse history; a manager must review it.",
               "CIB प्रतिवेदनमा प्रतिकूल इतिहास देखिन्छ; प्रबन्धकले हेर्नुपर्छ।")
    else:
        ck.add("cib.clear", "pass", "CIB report checked: no adverse history entered.", "CIB प्रतिवेदन जाँचियो: प्रतिकूल इतिहास छैन।")
    if cib is None or cib["blacklist_status"] == "not_checked":
        ck.add("blacklist.not_checked", "refer", "The blacklist has not been checked yet.", "कालोसूची अझै जाँचिएको छैन।")
    elif cib["blacklist_status"] == "listed":
        ck.add("blacklist.listed", "refer", "The borrower is entered as blacklisted. The blacklist rule is not set in this rulebook (not confirmed), so a manager must decide.",
               "ऋणी कालोसूचीमा छन् भनी प्रविष्टि गरिएको छ। यो नियम पुस्तिकामा कालोसूची नियम तय छैन, त्यसैले प्रबन्धकले निर्णय गर्नुपर्छ।", "nrb.limits.blacklist_rule")
    else:
        ck.add("blacklist.clear", "pass", "Blacklist checked: not listed.", "कालोसूची जाँचियो: सूचीमा छैन।")
    ck.add("limits.single_obligor", "not_set", "Single-obligor limit: not set in this rulebook (not confirmed); not checked.",
           "एकल ग्राहक सीमा: नियम पुस्तिकामा तय छैन (पुष्टि भएको छैन); जाँच गरिएको छैन।", "nrb.limits.single_obligor_limit")

    # --- first home product limits (decline when broken) ---
    if p == "home_first":
        cap = rules.v("nrb.home_first.max_amount_npr")
        if amount > cap:
            ck.add("home_first.max_amount", "decline", f"The amount {npr(amount)} is above the first-home limit of {npr(cap)}.",
                   f"रकम {npr_ne(amount)} पहिलो घर कर्जाको सीमा {npr_ne(cap)} भन्दा बढी छ।", "nrb.home_first.max_amount_npr")
        else:
            ck.add("home_first.max_amount", "pass", f"Amount within the first-home limit of {npr(cap)}.",
                   f"रकम पहिलो घर सीमा {npr_ne(cap)} भित्र छ।", "nrb.home_first.max_amount_npr")
        yrs = rules.v("nrb.home_first.max_term_years")
        ok = term <= yrs * 12
        ck.add("home_first.max_term", "pass" if ok else "decline",
               f"Term {term // 12} years {term % 12} months {'is within' if ok else 'is longer than'} the {yrs}-year limit.",
               f"अवधि {term // 12} वर्ष {term % 12} महिना {yrs} वर्ष सीमा {'भित्र छ' if ok else 'भन्दा लामो छ'}।", "nrb.home_first.max_term_years")
        area, lim = _f(inp.get("floor_area_sqft")), rules.v("nrb.home_first.max_floor_area_sqft")
        if area is not None:
            ok = area <= lim
            ck.add("home_first.floor_area", "pass" if ok else "decline",
                   f"Floor area {area:,.0f} sq ft {'is within' if ok else 'is above'} the {lim:,} sq ft limit.",
                   f"भुइँ क्षेत्रफल {area:,.0f} वर्ग फिट {lim:,} वर्ग फिट सीमा {'भित्र छ' if ok else 'भन्दा बढी छ'}।", "nrb.home_first.max_floor_area_sqft")
        if inc["excluded_rental"] > 0:
            ck.add("home_first.rental_excluded", "pass", f"Rental income of {npr(inc['excluded_rental'])} a month is not counted for a first home.",
                   f"पहिलो घरका लागि मासिक {npr_ne(inc['excluded_rental'])} भाडा आम्दानी गणना गरिएको छैन।", "nrb.home_first.rental_income_counted")

    # --- LTV ---
    lp = ltv_limit_path(inp)
    if lp:
        lim = rules.v(lp)
        if lim is None:
            ck.add("ltv.not_set", "refer", "No loan-to-value limit is set for this vehicle type, so a manager must decide.",
                   "यो सवारी प्रकारका लागि कर्जा-मूल्य अनुपात सीमा तय छैन, त्यसैले प्रबन्धकले निर्णय गर्नुपर्छ।", lp)
        elif m["ltv"] is not None:
            s = "decline" if m["ltv"] > lim else "refer" if m["ltv"] > lim - margin else "pass"
            word = {"decline": "is above", "refer": "is close to", "pass": "is within"}[s]
            wne = {"decline": "भन्दा बढी छ", "refer": "नजिक छ", "pass": "भित्र छ"}[s]
            ck.add("ltv", s, f"Loan-to-value {pct(m['ltv'])} {word} the {pct(lim, 0)} limit (loan {npr(amount)}, value {npr(m['security_value'])}).",
                   f"कर्जा-मूल्य अनुपात {pct(m['ltv'])} {pct(lim, 0)} सीमा {wne} (कर्जा {npr_ne(amount)}, मूल्य {npr_ne(m['security_value'])})।",
                   lp, *(["policy.near_limit_margin"] if s == "refer" else []))

    # --- DTI ---
    dp = dti_limit_path(p)
    if dp and m["dti"] is not None:
        lim = rules.v(dp)
        s = "decline" if m["dti"] > lim else "refer" if m["dti"] > lim - margin else "pass"
        word = {"decline": "is above", "refer": "is close to", "pass": "is within"}[s]
        wne = {"decline": "भन्दा बढी छ", "refer": "नजिक छ", "pass": "भित्र छ"}[s]
        ck.add("dti", s, f"Instalments take {pct(m['dti'])} of counted income, which {word} the {pct(lim, 0)} limit "
                         f"(new EMI {npr(m['emi'], False)} + existing {npr(m['existing_instalments'], False)} on income {npr(m['eligible_income'], False)} a month).",
               f"किस्ताले गणना गरिएको आम्दानीको {pct(m['dti'])} लिन्छ, जुन {pct(lim, 0)} सीमा {wne} "
               f"(नयाँ EMI {npr_ne(m['emi'])} + हालको {npr_ne(m['existing_instalments'])}, मासिक आम्दानी {npr_ne(m['eligible_income'])})।",
               dp, *(["policy.near_limit_margin"] if s == "refer" else []))

    # --- declared vs verified income ---
    share, mx = inc["declared_share"], rules.v("policy.max_declared_income_share")
    if share is not None and share > mx:
        ck.add("income.declared_share", "refer", f"{pct(share, 0)} of counted income is declared, not verified (bank policy: at most {pct(mx, 0)}).",
               f"गणना गरिएको आम्दानीको {pct(share, 0)} घोषित मात्र हो, प्रमाणित होइन (बैंक नीति: बढीमा {pct(mx, 0)})।", "policy.max_declared_income_share")

    # --- working capital (simple method) ---
    if p == "working_capital" and inp.get("annual_sales") is not None:
        wc = working_capital_limit(inp, rules)
        if amount > wc["cap"]:
            ck.add("wc.above_cap", "refer", f"{npr(amount)} is above the {npr(wc['cap'])} limit of the 20%-of-sales method; it needs a detailed assessment.",
                   f"{npr_ne(amount)} बिक्रीको २०% विधिको {npr_ne(wc['cap'])} सीमाभन्दा बढी छ; विस्तृत मूल्याङ्कन चाहिन्छ।", wc["cap_rule"])
        elif amount > wc["by_sales"]:
            ck.add("wc.sales_share", "decline", f"{npr(amount)} is more than 20% of annual sales ({npr(wc['by_sales'])} allowed).",
                   f"{npr_ne(amount)} वार्षिक बिक्रीको २०% भन्दा बढी छ ({npr_ne(wc['by_sales'])} सम्म मात्र)।", "nrb.working_capital.sales_share", wc["cap_rule"])
        else:
            ck.add("wc.sales_share", "pass", f"Within 20% of annual sales ({npr(wc['by_sales'])} allowed).",
                   f"वार्षिक बिक्रीको २०% भित्र ({npr_ne(wc['by_sales'])} सम्म)।", "nrb.working_capital.sales_share", wc["cap_rule"])

    # --- business: DSCR ---
    if p in BUSINESS:
        bz = business_analysis(inp)
        if bz["dscr"] is not None:
            mn = rules.v("policy.dscr_min")
            s = "decline" if bz["dscr"] < 1 else "refer" if bz["dscr"] < mn else "pass"
            ck.add("business.dscr", s, f"Debt service coverage {bz['dscr']:.2f} (cash available for debt / all debt payments; bank policy minimum {mn}).",
                   f"ऋण सेवा क्षमता अनुपात {bz['dscr']:.2f} (बैंक नीति न्यूनतम {mn})।", "policy.dscr_min")

    # --- loan end vs age, contract, visa, lease ---
    for t in term_end_checks(inp, rules, as_of):
        ck.add(t["id"], t["status"], t["en"], t["ne"], *t["rules"])

    statuses = [c["status"] for c in ck.items]
    outcome = "decline" if "decline" in statuses else "refer" if "refer" in statuses else "approve"
    ck.items.sort(key=lambda c: -ORDER[c["status"]])
    applied = {}
    for c in ck.items:
        for r in c["rules"]:
            applied[r["rule"]] = r
    return {"outcome": outcome, "rule_version": rules.version, "effective_from": rules.effective_from.isoformat(),
            "reasons": ck.items, "metrics": {**{k: (round(v, 6) if isinstance(v, float) else v) for k, v in m.items()},
                                             "excluded_rental": inc["excluded_rental"], "declared_share": inc["declared_share"],
                                             "dti_limit": rules.v(dp) if dp else None, "ltv_limit": rules.v(lp) if lp else None},
            "missing": missing, "conflicts": conflicts, "flags": hazard_flags(inp),
            "rules_applied": list(applied.values()), "as_of": as_of.isoformat()}


def missing_and_conflicts(inp: dict, rules: RuleSet, as_of: date) -> tuple[list[dict], list[dict]]:
    p, b = inp["product"], inp.get("borrower", {}) or {}
    miss, conf = [], []

    def need(cond: bool, en: str, ne: str, field: str) -> None:
        if cond:
            miss.append({"field": field, "en": en, "ne": ne})
    need(not inp.get("incomes"), "any income", "कुनै आम्दानी", "incomes")
    need(b.get("date_of_birth") is None, "date of birth (for the age at loan end)", "जन्म मिति (कर्जा अन्त्यमा उमेर)", "date_of_birth")
    if p in HOME:
        need(inp.get("property_value") is None, "property value", "सम्पत्तिको मूल्य", "property_value")
        if p == "home_first":
            need(inp.get("floor_area_sqft") is None, "floor area (sq ft)", "भुइँ क्षेत्रफल (वर्ग फिट)", "floor_area_sqft")
        need(not inp.get("collateral"), "collateral record with valuation", "मूल्याङ्कनसहित धितो विवरण", "collateral")
    if p == "vehicle":
        need(inp.get("vehicle_kind") is None, "vehicle type", "सवारीको प्रकार", "vehicle_kind")
        need(inp.get("vehicle_value") is None, "vehicle price", "सवारीको मूल्य", "vehicle_value")
    if p == "working_capital":
        need(inp.get("annual_sales") is None, "annual sales", "वार्षिक बिक्री", "annual_sales")
    if p in BUSINESS:
        need((inp.get("business") or {}).get("annual_cash_for_debt") is None, "annual cash available for debt service (EBITDA)",
             "ऋण तिर्न उपलब्ध वार्षिक नगद (EBITDA)", "business.annual_cash_for_debt")
    kinds = {i["kind"] for i in inp.get("incomes", [])}
    need("remittance" in kinds and b.get("visa_end") is None, "visa or work-permit end date (remittance income)",
         "भिसा वा श्रम स्वीकृति समाप्ति मिति (विप्रेषण आम्दानी)", "visa_end")

    # conflicts
    cib_debt = sum(float(o["monthly_installment"]) for o in inp.get("obligations", []) if o["source"] == "cib")
    decl_debt = sum(float(o["monthly_installment"]) for o in inp.get("obligations", []) if o["source"] == "declared")
    if cib_debt > 0 and cib_debt > decl_debt * 1.05 + 1:          # CIB shows more debt than was declared
        conf.append({"en": f"CIB shows {npr(cib_debt, False)} of monthly instalments but {npr(decl_debt, False)} was declared",
                     "ne": f"CIB मा मासिक {npr_ne(cib_debt)} किस्ता देखिन्छ तर {npr_ne(decl_debt)} मात्र घोषणा गरिएको छ"})
    st = inp.get("statement")
    if st and st.get("avg_monthly_credits") is not None:
        declared_total = sum(float(i["monthly_amount"]) for i in inp.get("incomes", []))
        gap = 1 - st["avg_monthly_credits"] / declared_total if declared_total else None
        if gap is not None and gap > rules.v("policy.early_warning")["statement_income_gap"]:
            conf.append({"en": f"bank statement credits average {npr(st['avg_monthly_credits'], False)} a month, {pct(gap, 0)} below the income given",
                         "ne": f"बैंक विवरणमा मासिक औसत जम्मा {npr_ne(st['avg_monthly_credits'])}, दिइएको आम्दानीभन्दा {pct(gap, 0)} कम"})
    val = _f(inp.get("property_value"))
    coll = sum(float(c["market_value"]) for c in inp.get("collateral", []) if c["kind"] in ("land", "house_land", "apartment"))
    if p in HOME and val and coll and abs(coll - val) / val > 0.10:
        conf.append({"en": f"property value {npr(val, False)} differs by more than 10% from the collateral valuation {npr(coll, False)}",
                     "ne": f"सम्पत्ति मूल्य {npr_ne(val)} धितो मूल्याङ्कन {npr_ne(coll)} भन्दा १०% भन्दा बढी फरक छ"})
    for fld, en, ne in (("employment_end", "employment contract", "रोजगारी सम्झौता"), ("visa_end", "visa", "भिसा"), ("lease_end", "lease", "भाडा सम्झौता")):
        d = b.get(fld)
        if d is not None and d < as_of:
            conf.append({"en": f"the {en} end date is already past", "ne": f"{ne} को समाप्ति मिति बितिसकेको छ"})
    dob = b.get("date_of_birth")
    if dob is not None and years_between(dob, as_of) < 18:
        conf.append({"en": "date of birth gives an age under 18", "ne": "जन्म मितिअनुसार उमेर १८ भन्दा कम"})
    return miss, conf


def term_end_checks(inp: dict, rules: RuleSet, as_of: date) -> list[dict]:
    b = inp.get("borrower", {}) or {}
    end = L.add_months(as_of, int(inp["term_months"]))
    out = []
    dob = b.get("date_of_birth")
    if dob is not None:
        age = years_between(dob, end)
        mx = rules.v("policy.max_age_at_maturity")
        ok = age <= mx
        out.append({"id": "term.age", "status": "pass" if ok else "refer",
                    "en": f"Borrower will be {age:.0f} at the loan end ({end.isoformat()}); bank policy limit {mx}.",
                    "ne": f"कर्जा अन्त्यमा ({end.isoformat()}) ऋणीको उमेर {age:.0f} हुनेछ; बैंक नीति सीमा {mx}।", "rules": ["policy.max_age_at_maturity"]})
    kinds = {i["kind"] for i in inp.get("incomes", [])}
    for fld, kind, en, ne in (("visa_end", "remittance", "visa / work permit", "भिसा / श्रम स्वीकृति"),
                              ("employment_end", "salary", "employment contract", "रोजगारी सम्झौता"),
                              ("lease_end", None, "lease", "भाडा सम्झौता")):
        d = b.get(fld)
        if d is None or (kind and kind not in kinds) or d < as_of:
            continue
        if end > d:
            months = round(years_between(d, end) * 12)
            out.append({"id": f"term.{fld}", "status": "refer",
                        "en": f"The loan runs about {months} months past the {en} end ({d.isoformat()}); income after that date is not assured.",
                        "ne": f"कर्जा {en} को समाप्ति ({d.isoformat()}) भन्दा करिब {months} महिना पछिसम्म चल्छ; त्यसपछिको आम्दानी निश्चित छैन।", "rules": []})
    return out


def working_capital_limit(inp: dict, rules: RuleSet) -> dict:
    cap_rule = "nrb.working_capital.simple_cap_manufacturing_npr" if inp.get("is_manufacturing") else "nrb.working_capital.simple_cap_npr"
    cap = rules.v(cap_rule)
    by_sales = rules.v("nrb.working_capital.sales_share") * float(inp.get("annual_sales") or 0)
    return {"cap": cap, "cap_rule": cap_rule, "by_sales": by_sales, "limit": min(cap, by_sales)}


def business_analysis(inp: dict) -> dict:
    """DSCR and simple ratios from figures the officer enters (annual NPR)."""
    bz = inp.get("business") or {}
    g = lambda k: _f(bz.get(k))
    new_annual = 12 * L.emi(float(inp["amount"]), float(inp["annual_rate_pct"]), int(inp["term_months"]))
    if inp["product"] == "working_capital":                     # revolving: interest only is serviced
        new_annual = float(inp["amount"]) * float(inp["annual_rate_pct"]) / 100
    existing = g("existing_annual_debt_service") or 0.0
    cash = g("annual_cash_for_debt")
    dscr = cash / (new_annual + existing) if cash is not None and (new_annual + existing) > 0 else None
    ca, cl, debt, eq, sales, profit = g("current_assets"), g("current_liabilities"), g("total_debt"), g("equity"), _f(inp.get("annual_sales")), g("net_profit")
    return {"dscr": dscr, "annual_debt_service_new": new_annual, "annual_debt_service_existing": existing,
            "current_ratio": ca / cl if ca is not None and cl else None,
            "debt_to_equity": (debt + float(inp["amount"])) / eq if debt is not None and eq else None,
            "net_margin": profit / sales if profit is not None and sales else None,
            "monthly_cash_flow_after_debt": (cash - new_annual - existing) / 12 if cash is not None else None}


def hazard_flags(inp: dict) -> list[dict]:
    """Flags only (never change the outcome): manual hazard entries for the borrower's district that
    overlap the months when seasonal income arrives."""
    out = []
    season = {m for i in inp.get("incomes", []) for m in (i.get("seasonal_months") or [])}
    for h in inp.get("hazards", []):
        overlap = sorted(season & set(h["months"]))
        en = f"{h['level'].title()} {h['hazard']} risk entered for this district in months {', '.join(map(str, h['months']))}"
        ne = f"यो जिल्लामा महिना {', '.join(map(str, h['months']))} मा {h['hazard']} जोखिम ({h['level']}) प्रविष्टि गरिएको छ"
        if overlap:
            en += f"; seasonal income arrives in months {', '.join(map(str, overlap))}"
            ne += f"; मौसमी आम्दानी महिना {', '.join(map(str, overlap))} मा आउँछ"
        out.append({"id": "hazard", "level": h["level"], "en": en + ".", "ne": ne + "।", "decides": False})
    if season and len(season) < 12:
        out.append({"id": "seasonal_income", "level": "medium", "decides": False,
                    "en": f"Some income is seasonal (months {', '.join(map(str, sorted(season)))}); check that instalments can be paid in the other months.",
                    "ne": f"केही आम्दानी मौसमी छ (महिना {', '.join(map(str, sorted(season)))}); अन्य महिनामा किस्ता तिर्न सकिन्छ कि जाँच्नुहोस्।"})
    return out
