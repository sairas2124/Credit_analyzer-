"""Step 2: calculations. Inputs are labelled example values (test fixtures), not records."""
from __future__ import annotations

from datetime import date

import pytest

from kista.calc import loan as L
from kista.calc import tools as T
from kista.calc.assess import assess, business_analysis, eligible_income
from kista.calc.fmt import bs_quarter_ends, group_in, npr, to_bs
from kista.rules import Rulebook

RB = Rulebook.load()
R = RB.for_date(date(2026, 12, 23))
AS_OF = date(2026, 12, 23)


def example_home(**kw) -> dict:
    """EXAMPLE first-home application: Rs 50 lakh over 20 years at 10%, house worth Rs 80 lakh."""
    base = {"product": "home_first", "amount": 5_000_000, "annual_rate_pct": 10.0, "term_months": 240,
            "property_value": 8_000_000, "floor_area_sqft": 1800, "application_date": AS_OF,
            "incomes": [{"kind": "salary", "monthly_amount": 120_000, "basis": "verified"}],
            "obligations": [], "collateral": [{"kind": "house_land", "market_value": 8_000_000}],
            "cib": {"cib_status": "clear", "blacklist_status": "not_listed"},
            "borrower": {"date_of_birth": date(1990, 5, 1), "district": "Kaski"}, "hazards": []}
    base.update(kw)
    return base


def status(res: dict, cid: str) -> str:
    return next(r["status"] for r in res["reasons"] if r["id"] == cid)


# ---------- instalment arithmetic ----------
def test_emi_known_values():
    assert round(L.emi(1_000_000, 12, 12), 2) == 88848.79          # standard textbook value
    assert round(L.emi(5_000_000, 10, 240), 2) == 48251.08
    assert L.emi(120_000, 0, 12) == 10_000


def test_schedule_closes_exactly():
    s = L.schedule(5_000_000, 10, 240, date(2027, 1, 15))
    assert s["n_instalments"] == 240 and s["closed"] and not s["negative_amortization"]
    assert abs(sum(r["principal"] for r in s["rows"]) - 5_000_000) < 0.01
    assert s["rows"][-1]["closing"] == 0
    assert s["rows"][1]["due_date"] == "2027-02-15"


def test_inverse_solvers():
    e = L.emi(3_000_000, 11, 180)
    assert L.principal_for_emi(e, 11, 180) == pytest.approx(3_000_000, rel=1e-9)
    assert L.term_for_emi(3_000_000, 11, e) == 180
    assert L.rate_for_emi(3_000_000, e, 180) == pytest.approx(11, abs=1e-6)
    assert L.term_for_emi(1_000_000, 12, 10_000) is None            # instalment = interest: never repays


def test_rate_rise_absorbed_extends_term():
    e = L.emi(5_000_000, 10, 240)
    s = L.schedule(5_000_000, 10, 240, date(2027, 1, 15), [L.RateChange(date(2029, 1, 1), 11.0, e)])
    assert s["closed"] and s["n_instalments"] > 240 and s["extra_months"] > 0
    t = L.schedule(5_000_000, 10, 240, date(2027, 1, 15), [L.RateChange(date(2027, 6, 1), 13.0, e)])
    assert t["negative_amortization"]                                # 13% interest > instalment


def test_prepayment_savings():
    p = L.prepayment(5_000_000, 10, 240, 24, 500_000)
    assert p["keep_instalment"]["months_saved"] > 0 and p["keep_instalment"]["interest_saved"] > 0
    assert p["keep_term"]["new_instalment"] < L.emi(5_000_000, 10, 240)
    assert p["keep_instalment"]["interest_saved"] > p["keep_term"]["interest_saved"]
    assert L.prepayment(1_000_000, 10, 12, 11, 10_000_000)["closes_loan"]


def test_add_months_end_of_month():
    assert L.add_months(date(2027, 1, 31), 1) == date(2027, 2, 28)


# ---------- display ----------
def test_lakh_crore_and_bs():
    assert group_in(12345678) == "1,23,45,678" and group_in(999) == "999" and group_in(100000) == "1,00,000"
    assert npr(30_000_000) == "Rs 3,00,00,000 (3.00 crore)"
    assert npr(250_000) == "Rs 2,50,000 (2.50 lakh)"
    assert to_bs(date(2024, 4, 13)) == "2081-01-01"                   # Nepali new year 2081
    assert to_bs(date(2023, 4, 14)) == "2080-01-01"
    q = bs_quarter_ends(2082)
    assert q == sorted(q) and [to_bs(d)[5:7] for d in q] == ["06", "09", "12", "03"]


# ---------- rules ----------
def test_rulebook_values_unverified():
    rows = R.all_entries()
    assert rows and all(r["verified"] is False and r["source"] and r["source_date"] for r in rows)
    assert RB.compliance_claim == "none"
    assert R.v("nrb.limits.blacklist_rule") is None and R.v("nrb.limits.single_obligor_limit") is None


def test_first_home_approve_with_reasons():
    res = assess(example_home(), R)
    assert res["outcome"] == "approve", [r for r in res["reasons"] if r["status"] != "pass"]
    assert all(r["en"] and r["ne"] for r in res["reasons"])
    assert {"nrb.home_first.ltv_max", "nrb.dti.home_property_max"} <= {r["rule"] for r in res["rules_applied"]}
    assert res["rule_version"] == "2026-12-brief"


@pytest.mark.parametrize("kw,cid,expected", [
    ({"amount": 31_000_000, "property_value": 50_000_000, "incomes": [{"kind": "salary", "monthly_amount": 900_000, "basis": "verified"}],
      "collateral": [{"kind": "house_land", "market_value": 50_000_000}]}, "home_first.max_amount", "decline"),
    ({"term_months": 492}, "home_first.max_term", "decline"),
    ({"floor_area_sqft": 3200}, "home_first.floor_area", "decline"),
    ({"property_value": 5_800_000, "collateral": [{"kind": "house_land", "market_value": 5_800_000}]}, "ltv", "decline"),   # 86%
    ({"property_value": 6_400_000, "collateral": [{"kind": "house_land", "market_value": 6_400_000}]}, "ltv", "refer"),    # 78%: near limit
    ({"incomes": [{"kind": "salary", "monthly_amount": 66_000, "basis": "verified"}]}, "dti", "decline"),                 # 73%
])
def test_first_home_limits(kw, cid, expected):
    res = assess(example_home(**kw), R)
    assert status(res, cid) == expected
    assert res["outcome"] == expected


def test_rental_income_not_counted_for_first_home():
    inc = [{"kind": "salary", "monthly_amount": 60_000, "basis": "verified"}, {"kind": "rental", "monthly_amount": 60_000, "basis": "verified"}]
    first = assess(example_home(incomes=inc), R)
    other = assess(example_home(product="home_other", incomes=inc, property_value=9_000_000,
                                collateral=[{"kind": "house_land", "market_value": 9_000_000}]), R)
    assert first["metrics"]["eligible_income"] == 60_000 and first["metrics"]["excluded_rental"] == 60_000
    assert other["metrics"]["eligible_income"] == 120_000
    assert status(first, "dti") == "decline" and status(other, "dti") == "pass"


def test_other_home_ltv_70():
    res = assess(example_home(product="home_other", property_value=6_700_000, collateral=[{"kind": "house_land", "market_value": 6_700_000}]), R)
    assert status(res, "ltv") == "decline"                                # 74.6% > 70%


@pytest.mark.parametrize("kind,ltv,expected", [("private", 0.65, "decline"), ("private_ev", 0.50, "pass"),
                                               ("large_public_ev", 0.70, "pass"), ("large_public_ev", 0.82, "decline")])
def test_vehicle_ltv(kind, ltv, expected):
    inp = example_home(product="vehicle", vehicle_kind=kind, vehicle_value=4_000_000, amount=4_000_000 * ltv, term_months=60,
                       property_value=None, floor_area_sqft=None, collateral=[])
    assert status(assess(inp, R), "ltv") == expected


def test_vehicle_rule_not_set_refers():
    inp = example_home(product="vehicle", vehicle_kind="other_public", vehicle_value=4_000_000, amount=2_000_000, term_months=60,
                       property_value=None, collateral=[])
    res = assess(inp, R)
    assert status(res, "ltv.not_set") == "refer"


def test_dti_50_for_other_instalment_loans():
    inp = example_home(product="personal", amount=1_000_000, term_months=36, property_value=None, collateral=[],
                       incomes=[{"kind": "salary", "monthly_amount": 60_000, "basis": "verified"}])
    res = assess(inp, R)                                                  # EMI ~32,267 -> 53.8%
    assert res["metrics"]["dti_limit"] == 0.5 and status(res, "dti") == "decline"


def test_working_capital_simple_method():
    def wc(business={"annual_cash_for_debt": 5_000_000}, **kw):
        return example_home(product="working_capital", term_months=12, property_value=None, collateral=[], business=business, **kw)
    assert status(assess(wc(amount=2_500_000, annual_sales=10_000_000), R), "wc.sales_share") == "decline"     # 25% of sales
    assert status(assess(wc(amount=1_500_000, annual_sales=10_000_000), R), "wc.sales_share") == "pass"
    assert status(assess(wc(amount=25_000_000, annual_sales=200_000_000), R), "wc.above_cap") == "refer"       # > Rs 2 crore
    m = assess(wc(amount=30_000_000, annual_sales=200_000_000, is_manufacturing=True, business={"annual_cash_for_debt": 50_000_000}), R)
    assert status(m, "wc.sales_share") == "pass"                                                              # manufacturing: 4 crore


def test_cib_and_blacklist():
    assert status(assess(example_home(cib=None), R), "cib.not_checked") == "refer"
    res = assess(example_home(cib={"cib_status": "clear", "blacklist_status": "listed"}), R)
    assert status(res, "blacklist.listed") == "refer" and "not set" in next(r["en"] for r in res["reasons"] if r["id"] == "blacklist.listed")
    assert status(res, "limits.single_obligor") == "not_set"


def test_missing_and_conflicting():
    res = assess(example_home(property_value=None, floor_area_sqft=None), R)
    assert {"property_value", "floor_area_sqft"} <= {m["field"] for m in res["missing"]} and res["outcome"] == "refer"
    c = assess(example_home(obligations=[{"kind": "other_installment", "monthly_installment": 15_000, "source": "cib"}]), R)
    assert any("CIB shows" in x["en"] for x in c["conflicts"])
    v = assess(example_home(collateral=[{"kind": "house_land", "market_value": 6_000_000}]), R)
    assert any("differs" in x["en"] for x in v["conflicts"])


def test_term_vs_age_visa_contract():
    old = assess(example_home(borrower={"date_of_birth": date(1966, 1, 1)}), R)
    assert status(old, "term.age") == "refer"
    rem = example_home(incomes=[{"kind": "remittance", "monthly_amount": 150_000, "basis": "verified"}],
                       borrower={"date_of_birth": date(1990, 1, 1), "visa_end": date(2029, 6, 30)})
    assert status(assess(rem, R), "term.visa_end") == "refer"
    sal = example_home(borrower={"date_of_birth": date(1990, 1, 1), "employment_end": date(2028, 1, 1)})
    assert status(assess(sal, R), "term.employment_end") == "refer"


def test_declared_income_share():
    res = assess(example_home(incomes=[{"kind": "business", "monthly_amount": 120_000, "basis": "declared"}]), R)
    assert status(res, "income.declared_share") == "refer"


def test_protected_and_district_do_not_change_outcome():
    a = assess(example_home(), R)
    b = assess({**example_home(borrower={"date_of_birth": date(1990, 5, 1), "district": "Jhapa"}),
                "caste": "x", "religion": "y", "gender": "z", "surname": "w"}, R)
    strip = lambda r: [(x["id"], x["status"]) for x in r["reasons"]]
    assert a["outcome"] == b["outcome"] and strip(a) == strip(b)


def test_hazard_flags_never_decide():
    hz = [{"hazard": "flood", "level": "high", "months": [6, 7, 8]}]
    inc = [{"kind": "salary", "monthly_amount": 120_000, "basis": "verified"},
           {"kind": "agriculture", "monthly_amount": 10_000, "basis": "verified", "seasonal_months": [7, 8]}]
    a, b = assess(example_home(incomes=inc), R), assess(example_home(incomes=inc, hazards=hz), R)
    assert a["outcome"] == b["outcome"] and any(f["id"] == "hazard" and "7, 8" in f["en"] for f in b["flags"])
    assert all(f["decides"] is False for f in b["flags"])


# ---------- manager tools ----------
def test_max_safe_loan_and_offers():
    inp = example_home(incomes=[{"kind": "salary", "monthly_amount": 66_000, "basis": "verified"}])
    ms = T.max_safe_loan(inp, R)
    assert ms["binding"] == "dti" and ms["max_amount"] < 5_000_000
    assert L.emi(ms["max_amount"], 10, 240) <= 0.70 * 66_000 + 1
    o = T.offers(inp, R)
    kinds = {a["kind"] for a in o["alternatives"]}
    assert "lower_amount" in kinds and "longer_term" in kinds
    lt = next(a for a in o["alternatives"] if a["kind"] == "longer_term")
    assert lt["term_months"] <= o["term_cap_months"]
    big = T.offers(example_home(property_value=5_800_000, collateral=[{"kind": "house_land", "market_value": 5_800_000}]), R)
    mc = next(a for a in big["alternatives"] if a["kind"] == "more_collateral")
    assert mc["additional_value"] == pytest.approx(5_000_000 / 0.8 - 5_800_000)
    assert T.max_safe_loan(example_home(property_value=60_000_000, incomes=[{"kind": "salary", "monthly_amount": 2_000_000, "basis": "verified"}]), R)["binding"] == "product_cap"


def test_stress_and_trap_rate():
    st = T.stress(example_home(incomes=[{"kind": "salary", "monthly_amount": 70_000, "basis": "verified"},
                                        {"kind": "remittance", "monthly_amount": 30_000, "basis": "verified"}]), R)
    sc = {s["scenario"]: s for s in st["scenarios"]}
    assert sc["rate_up"]["emi"] > sc["base"]["emi"] and sc["combined"]["dti"] > sc["base"]["dti"]
    assert sc["remittance_down"]["dti"] > sc["base"]["dti"] and sc["property_value_down"]["ltv"] > sc["base"]["ltv"]
    assert st["decides"] is False
    tr = T.trap_rates(example_home(), R)
    cap = 0.70 * 120_000
    assert L.emi(5_000_000, tr["dti_breach_rate_pct"], 240) == pytest.approx(cap, rel=1e-4)
    assert tr["interest_only_rate_pct"] == pytest.approx(L.emi(5_000_000, 10, 240) / 5_000_000 * 1200, abs=1e-3)


def test_realisable_collateral():
    r = T.realisable([{"kind": "land", "market_value": 10_000_000}], R, 10.0, 5_000_000)
    assert r["total_realisable"] == pytest.approx(10_000_000 * 0.70 * 0.95 / 1.10 ** 1.5, rel=1e-6)
    assert r["coverage"] == pytest.approx(r["total_realisable"] / 5_000_000)


def test_next_documents_top3():
    inp = example_home(cib=None, incomes=[{"kind": "remittance", "monthly_amount": 90_000, "basis": "declared"},
                                          {"kind": "salary", "monthly_amount": 40_000, "basis": "declared"}],
                       borrower={"date_of_birth": date(1990, 1, 1), "visa_end": date(2050, 1, 1)})
    docs = T.next_documents(inp, assess(inp, R))
    assert 1 <= len(docs) <= 3 and docs[0]["doc"].startswith("CIB") and "remittance" in docs[1]["doc"]


@pytest.mark.parametrize("days,cls,rate", [(0, "pass", .01), (30, "pass", .01), (31, "watchlist", .05), (90, "watchlist", .05),
                                           (91, "substandard", .25), (180, "substandard", .25), (181, "doubtful", .5),
                                           (360, "doubtful", .5), (361, "loss", 1.0), (900, "loss", 1.0)])
def test_provision_buckets(days, cls, rate):
    p = T.provision(1_000_000, days, R)
    assert (p["class"], p["rate"], p["provision"]) == (cls, rate, 1_000_000 * rate)


def test_business_ratios():
    inp = example_home(product="business_term", amount=2_000_000, term_months=60, property_value=None, collateral=[], annual_sales=20_000_000,
                       business={"annual_cash_for_debt": 700_000, "existing_annual_debt_service": 100_000, "current_assets": 3_000_000,
                                 "current_liabilities": 2_000_000, "total_debt": 1_000_000, "equity": 6_000_000, "net_profit": 1_200_000})
    b = business_analysis(inp)
    assert b["dscr"] == pytest.approx(700_000 / (12 * L.emi(2_000_000, 10, 60) + 100_000))
    assert b["current_ratio"] == 1.5 and b["net_margin"] == 0.06 and b["debt_to_equity"] == 0.5
    assert status(assess(inp, R), "business.dscr") == "refer"          # 1.15 < 1.25 policy minimum


def test_what_if_shape():
    w = T.what_if(example_home(), R, {"amount": 7_000_000})
    assert w["outcome_before"] == "approve" and w["outcome_after"] == "decline"
    assert any(r["id"] == "ltv" for r in w["reasons_changed"])
    with pytest.raises(ValueError):
        T.what_if(example_home(), R, {"district": "x"})


def test_draft_rule_change():
    draft = R.with_changes({"nrb.home_first.ltv_max": 0.6})
    assert assess(example_home(), R)["outcome"] == "approve" and assess(example_home(), draft)["outcome"] == "decline"
    with pytest.raises(KeyError):
        R.with_changes({"nrb.nothing": 1})


# ---------- servicing ----------
from kista.calc.servicing import loan_status, rate_rise_flags  # noqa: E402


def example_loan():
    return {"id": 1, "principal": 1_200_000, "annual_rate_pct": 12.0, "term_months": 12, "first_due_date": date(2027, 1, 15)}


def ev(seq, no, event, amount, paid_on=date(2027, 1, 15)):
    return {"seq": seq, "instalment_no": no, "event": event, "amount": amount, "paid_on": paid_on, "reference": None}


def test_servicing_overdue_and_provision():
    e = round(L.emi(1_200_000, 12, 12), 2)
    events = [ev(1, 1, "borrower_confirmed", e), ev(2, 1, "manager_verified", e), ev(3, 2, "borrower_confirmed", e)]
    st = loan_status(example_loan(), [], events, R, date(2027, 4, 20))
    assert st["schedule"]["rows"][0]["state"] == "paid"
    assert st["schedule"]["rows"][1]["state"] == "pending"           # borrower confirmed, not verified: not counted
    assert st["overdue_days"] == (date(2027, 4, 20) - date(2027, 2, 15)).days
    assert st["classification"]["class"] == "watchlist"
    assert any(a["kind"] == "red" for a in st["alerts"])
    assert st["outstanding"] == pytest.approx(1_200_000 - st["schedule"]["rows"][0]["principal"])


def test_rejected_confirmation_and_reminder():
    e = round(L.emi(1_200_000, 12, 12), 2)
    st = loan_status(example_loan(), [], [ev(1, 1, "borrower_confirmed", e), ev(2, 1, "manager_rejected", e)], R, date(2027, 1, 10))
    assert st["pending_confirmations"] == [] and st["overdue_days"] == 0
    assert any(a["kind"] == "reminder" for a in st["alerts"])          # due in 5 days


def test_rate_rise_absorbed_flag():
    e = round(L.emi(5_000_000, 10, 240), 2)
    flags = rate_rise_flags(5_000_000, 10, 240, date(2027, 1, 15), [L.RateChange(date(2029, 1, 1), 11.0, e)])
    assert len(flags) == 1 and flags[0]["extra_months"] > 0 and not flags[0]["negative_amortization"]
    raised = rate_rise_flags(5_000_000, 10, 240, date(2027, 1, 15), [L.RateChange(date(2029, 1, 1), 11.0, e + 3000)])
    assert raised == []
    neg = rate_rise_flags(5_000_000, 10, 240, date(2027, 1, 15), [L.RateChange(date(2027, 6, 1), 13.0, e)])
    assert neg[0]["negative_amortization"] and "debt grows" in neg[0]["en"]


def test_bs_out_of_table_is_none():
    assert to_bs(date(2050, 1, 1)) is None
