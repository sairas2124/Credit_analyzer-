"""Independent validation pass (Phase 9A; rerun in Phase 10).

Kept apart from development: this script imports NOTHING from src/. It reads only saved artifacts
(frozen test predictions, the Phase 9A derived file, configs, development report files),
recomputes the headline numbers with its own implementations, compares them with the development
numbers, and writes reports/validation_findings.csv and reports/validation_report.md.
Findings are listed by severity; each carries a development reply.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import yaml
from scipy.optimize import minimize
from scipy.stats import rankdata

ROOT = Path(__file__).resolve().parents[1]
R, T = ROOT / "reports", ROOT / "reports" / "tables"
TOL = 1e-6


# ---- independent metric implementations ------------------------------------------------------
def auc(y, p):                       # Mann-Whitney with midranks
    r = rankdata(p)
    n1 = y.sum(); n0 = len(y) - n1
    return (r[y == 1].sum() - n1 * (n1 + 1) / 2) / (n1 * n0)


def ks(y, p):
    o = np.argsort(-p, kind="stable")
    ps, ys = p[o], y[o]
    last = np.r_[np.diff(ps) != 0, True]            # evaluate only at the end of tied blocks
    tpr = np.cumsum(ys)[last] / ys.sum(); fpr = np.cumsum(1 - ys)[last] / (1 - ys).sum()
    return float(np.max(np.abs(tpr - fpr)))


def ece(y, p, bins):
    edges = np.quantile(p, np.linspace(0, 1, bins + 1))
    b = np.clip(np.searchsorted(edges[1:-1], p, side="right"), 0, bins - 1)
    return float(sum(abs(y[b == k].sum() - p[b == k].sum()) for k in range(bins)) / len(y))


def slope(y, p):
    x = np.log(p / (1 - p))
    def nll(t):
        z = t[0] + t[1] * x
        return np.sum(np.logaddexp(0, z) - y * z)
    return float(minimize(nll, [0.0, 1.0], method="BFGS", options={"gtol": 1e-10}).x[1])


def decide(p, aff, be, m, ood=None):
    d = np.full(len(p), "approve", dtype=object)
    d[(p > be / (1 + m)) & (p <= be)] = "refer"
    d[(d == "approve") & np.isin(aff, ["stretched", "not_assessable"])] = "refer"
    d[(p > be) | (aff == "unaffordable")] = "decline"
    if ood is not None:
        d[(d == "approve") & ood] = "refer"
    return d


def main() -> None:
    cfg = yaml.safe_load((ROOT / "configs" / "default.yaml").read_text())
    pred = pd.read_parquet(ROOT / "data" / "processed" / "test_predictions.parquet")
    log = json.loads((R / "test_open_log.json").read_text())
    checks = []

    def check(name, dev, val, tol=TOL, source=""):
        ok = bool(abs(float(dev) - float(val)) <= tol)
        checks.append({"check": name, "development": float(dev), "validator": float(val), "abs_diff": abs(float(dev) - float(val)),
                       "tolerance": tol, "match": ok, "source": source})

    # artifact integrity
    full = pred.sort_values(["model", "id"]).reset_index(drop=True)
    digest = hashlib.sha256(pd.util.hash_pandas_object(full[["id", "model", "pd_cal", "default_12m"]], index=False).values.tobytes()).hexdigest()
    checks.append({"check": "test_predictions sha256 equals the opening log", "match": digest == log["predictions_sha256"], "source": "test_open_log.json"})
    acc = pd.read_csv(R / "test_access_log.csv")
    checks.append({"check": "exactly one test_open entry in the access log", "development": 1,
                   "validator": int((acc.action == "test_open").sum()), "match": int((acc.action == "test_open").sum()) == 1, "source": "test_access_log.csv"})
    check("test loans", log["loans"], pred.id.nunique(), 0, "test_open_log.json")
    check("test defaults", log["defaults"], int(pred[pred.model == "xgb_monotone"].default_12m.sum()), 0, "test_open_log.json")

    # headline metrics, every model
    met = pd.read_csv(R / "final_test_metrics.csv").set_index("model")
    bins = cfg["evaluation"]["ece_bins"]
    for m, g in pred.groupby("model"):
        y, p = g.default_12m.values.astype(float), np.clip(g.pd_cal.values, 1e-15, 1 - 1e-15)
        check(f"{m} AUC", met.loc[m, "auc"], auc(y, p), source="final_test_metrics.csv")
        check(f"{m} KS", met.loc[m, "ks"], ks(y, p), source="final_test_metrics.csv")
        check(f"{m} Brier", met.loc[m, "brier"], np.mean((p - y) ** 2), source="final_test_metrics.csv")
        check(f"{m} log loss", met.loc[m, "log_loss"], -np.mean(y * np.log(p) + (1 - y) * np.log(1 - p)), source="final_test_metrics.csv")
        check(f"{m} ECE", met.loc[m, "ece"], ece(y, p, bins), source="final_test_metrics.csv")
        check(f"{m} calibration slope", met.loc[m, "cal_slope"], slope(y, p), 1e-4, "final_test_metrics.csv")

    # policy and economics
    econ = json.loads((T / "economics.json").read_text())
    be = econ["margin"] / (econ["margin"] + econ["lgd_estimated"])
    check("break-even PD", econ["break_even_pd"], be, source="economics.json")
    c = pred[pred.model == "xgb_monotone"].sort_values("id").reset_index(drop=True)
    der = pd.read_parquet(ROOT / "data" / "processed" / "test_derived_phase9a.parquet").set_index("id").reindex(c.id)
    m_s = cfg["economics"]["margin_of_safety"]["value"]
    d9 = decide(c.pd_cal.values, c.affordability_status.values, be, m_s)
    pol = pd.read_csv(R / "final_test_policy.csv").set_index("decision")
    for k in ("approve", "refer", "decline"):
        check(f"Phase 9 policy share {k}", pol.loc[k, "share"], np.mean(d9 == k), source="final_test_policy.csv")
    d9a = decide(c.pd_cal.values, c.affordability_status.values, be, m_s, der.ood_flag.values)
    tr = pd.read_csv(R / "policy_tradeoff.csv").set_index("margin_of_safety").loc[m_s]
    check("Phase 9A policy approval (with OOD refer)", tr.approval_rate, np.mean(d9a == "approve"), source="policy_tradeoff.csv")
    yb = c.default_12m.values
    check("Phase 9A bad rate among approved", tr.bad_rate_approved, yb[d9a == "approve"].mean(), source="policy_tradeoff.csv")
    ps = pd.read_csv(R / "portfolio_summary.csv").set_index("book")
    el = c.pd_cal.values * econ["lgd_estimated"] * c.loan_amnt.values * der.ead_share.values
    check("portfolio expected-loss rate (all test loans)", ps.loc["all_test_loans", "expected_loss_rate"], el.sum() / c.loan_amnt.sum(), source="portfolio_summary.csv")
    a = d9a == "approve"
    check("portfolio expected-loss rate (approved book)", ps.loc["policy_approved", "expected_loss_rate"], el[a].sum() / c.loan_amnt.values[a].sum(), source="portfolio_summary.csv")
    # bands
    bands = pd.read_csv(R / "bands.csv"); bb = bands[bands.model == "xgb_monotone"].set_index("band")
    band = np.where(c.pd_cal > bb.loc["High", "pd_from"], "High", np.where(c.pd_cal > bb.loc["Medium", "pd_from"], "Medium", "Low"))
    fb = pd.read_csv(R / "final_test_bands.csv").set_index("band")
    for k in ("Low", "Medium", "High"):
        check(f"band {k} observed default rate", fb.loc[k, "default_rate"], yb[band == k].mean(), source="final_test_bands.csv")
    # serving bundles (Phase 10): read hashes and metadata only, never unpickle development objects
    reg = json.loads((ROOT / "models" / "model_registry.json").read_text())
    active = (ROOT / "models" / "bundles" / "ACTIVE").read_text().strip()
    checks.append({"check": "active bundle is the champion v1.0.0", "match": active == "v1.0.0", "source": "models/bundles/ACTIVE"})
    for m in reg["models"]:
        bpath = ROOT / "models" / "bundles" / m["version"] / "bundle.joblib"
        h = hashlib.sha256(bpath.read_bytes()).hexdigest()
        checks.append({"check": f"bundle {m['version']} sha256 equals registry", "match": h == m["bundle_sha256"], "source": "model_registry.json"})
        checks.append({"check": f"bundle {m['version']} not marked approved or validated", "match": m["approver"] is None and "validated" not in m["status"].replace("pending_validation", ""),
                       "source": "model_registry.json"})
        meta = json.loads((bpath.parent / "metadata.json").read_text())
        check(f"bundle {m['version']} AUC metadata equals test metrics", met.loc[m["model_name"], "auc"], meta["metrics_test"]["auc"], source="metadata.json")
        checks.append({"check": f"bundle {m['version']} stores no applicant rows", "match": meta.get("stores_applicant_rows") is False, "source": "metadata.json"})
    # Phase 10B dashboard files: recomputed here from the frozen predictions, independently of src/dashboard_data.py
    dash = R / "dashboard"
    if (dash / "cutoff_grid.csv").exists():
        cg = pd.read_csv(dash / "cutoff_grid.csv")
        ch = pred[pred.model == "xgb_monotone"]
        be_row = cg[cg.is_break_even].iloc[0]
        check("dashboard: approval at break-even (PD <= break-even)", be_row.approval_rate, float((ch.pd_cal <= be_row.cutoff_pd).mean()), source="dashboard/cutoff_grid.csv")
        check("dashboard: approval at break-even equals final_test_metrics", be_row.approval_rate, met.loc["xgb_monotone", "cutoff_approval_rate"], tol=1e-3, source="final_test_metrics.csv")
        a = ch.pd_cal <= be_row.cutoff_pd
        check("dashboard: bad rate among approved at break-even", be_row.bad_rate_approved, float(ch.default_12m[a].mean()), source="dashboard/cutoff_grid.csv")
        cv = json.loads((dash / "curves_test.json").read_text())
        cm = cv["models"]["xgb_monotone"]["confusion_at_break_even"]
        pdef = ch.pd_cal > cv["meta"]["break_even_pd"]
        check("dashboard: confusion true positives at break-even", cm["tp"], int((pdef & (ch.default_12m == 1)).sum()), tol=0, source="dashboard/curves_test.json")
        check("dashboard: confusion cells add up to test loans", sum(cm[k] for k in ("tn", "fp", "fn", "tp")), len(ch), tol=0, source="dashboard/curves_test.json")
    drill = (R / "rollback_drill.md").read_text() if (R / "rollback_drill.md").exists() else ""
    checks.append({"check": "rollback drill passed", "match": "**PASSED**" in drill, "source": "rollback_drill.md"})
    signoff = (R / "validation_signoff.md").read_text()
    checks.append({"check": "sign-off still validation_pending (no self-signing)", "match": "validation_pending" in signoff, "source": "validation_signoff.md"})
    ck = pd.DataFrame(checks)
    mism = ck[~ck.match]

    # ---- reviewer findings (judgement), figures read from development files -----------------------
    sl = met.loc["xgb_monotone"]
    seg = pd.read_csv(R / "final_test_segments.csv")
    last = seg[(seg.model == "xgb_monotone") & (seg.dimension == "vintage")].sort_values("group").iloc[-1]
    st = pd.read_csv(R / "stress_tests.csv").set_index("scenario")
    pf = pd.read_csv(R / "policy_fairness.csv")
    q1 = pf[(pf.dimension == "income_band") & (pf.group == "Q1")].iloc[0]
    rc = json.loads((T / "reason_code_coverage.json").read_text())
    pit = pd.read_csv(T / "pd_interval_test.csv")
    F = []
    def f(sev, area, finding, reply, status):
        F.append({"severity": sev, "area": area, "finding": finding, "development_reply": reply, "status": status})
    for _, r in mism.iterrows():
        f("high", "reproducibility", f"Recomputed value differs: {r.check} (dev {r.get('development')}, validator {r.get('validator')})", "To investigate", "open")
    f("high", "calibration", f"Champion test calibration slope {sl.cal_slope:.3f} [{sl.cal_slope_lo:.3f}, {sl.cal_slope_hi:.3f}] is below the 0.9-1.1 target; last vintage {last.group} slope {last.cal_slope:.3f}.",
      "Accepted by the user at the Phase 9 gate as a known weakness. Not fixed on test. Phase 10 monitoring sets a slope alarm that triggers recalibration on the newest matured cohort.", "accepted")
    f("high", "missing inputs", f"Setting annual income missing lowers mean PD by {-st.loc['missing_annual_inc','mean_change_pp']:.2f} pp, and inquiries missing by {-st.loc['missing_inq_last_6mths','mean_change_pp']:.2f} pp (median imputation).",
      "Phase 10 API sends any applicant with a missing key input to refer; never auto-approve on imputed values.", "mitigation planned (Phase 10)")
    f("medium", "fairness / policy", f"Under the policy, income Q1 approval ratio is {q1.policy_approval_ratio_to_highest:.2f} vs Q5 (tolerance 0.80); the policy widens the score-level gap ({q1.score_cutoff_approval_ratio:.2f}). Income is a model and affordability input, not a protected attribute; no protected attributes exist, so no fairness claim is possible.",
      "Reported, not hidden. Bad rates among approved stay close across fifths. Needs legal review before any lending use; the user decides whether a group gap on income is acceptable.", "open (user decision)")
    f("medium", "reason codes", f"{100 * rc['declined_or_referred_with_contrary_reason']:.1f}% of declined/referred applicants carry a reason whose direction contradicts the expected-direction table.",
      "Flagged for analyst review (not suppressed, to stay accurate). A future challenger could constrain these features; that needs a new development cycle.", "accepted with flag")
    f("medium", "uncertainty", f"PD interval coverage on test {pit.test_covered.mean():.2f} vs nominal 0.95.", "Interval withdrawn; the API will not publish a PD interval.", "closed")
    f("medium", "loss", "Realised loss and LGD/EAD on test were not measured (columns not saved at the single opening).",
      "User did not approve a supplementary read; reported as not run everywhere.", "accepted")
    f("medium", "generalisation", "One lender, one period (2017-10 to 2018-03 test), approved loans only; no independent second dataset.",
      "Stated in every report; no claim for Nepal or any other lender. Selection bias in selection_bias.md.", "accepted")
    f("medium", "economics", "Margin 0.04 is a placeholder assumption; severe scenario (PD x 2) is hypothetical; default correlation estimated from a benign 34-month window (rho about 0.002).",
      "All flagged as assumptions; loss distribution also shown over an assumed rho grid up to 0.20.", "accepted")
    f("low", "governance", "No named human has reviewed any parameter; compliance_claim is none.", "validation_signoff.md stays validation_pending until a named validator signs.", "open")
    f("medium", "governance", "bureau_max_age_days and stale_share_limit are unset, so stale-bureau checks and the stale_bureau referral are inactive.",
      "Open user decision recorded in data_governance.json; the API returns data_staleness_warning 'not_assessed'.", "open (user decision)")
    f("low", "testing", "In a fresh clone without data/, the API tests that need real applicant rows (golden records) skip; the brief's German Credit CI fixture does not match this schema.",
      "Contract, role and error tests that need no applicant row still run; committing a small real-row fixture needs a user decision.", "open (user decision)")
    fd = pd.DataFrame(F)
    order = {"high": 0, "medium": 1, "low": 2}
    fd = fd.sort_values("severity", key=lambda s: s.map(order), kind="stable")
    ck.to_csv(R / "validation_checks.csv", index=False)
    fd.to_csv(R / "validation_findings.csv", index=False)

    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    lines = [f"# Validation report (independent pass, {now})", "",
             "Generated by `validation/validate.py`, which imports nothing from `src/` and reads only saved artifacts. "
             "**This is an automated validator pass, not a human validation.** `validation_signoff.md` stays `validation_pending` until a named person signs. "
             "No compliance claim (`compliance_claim: none`).", "",
             "## Recomputed numbers", "",
             f"{int(ck.match.sum())} of {len(ck)} checks match the development numbers (tolerance 1e-6; 1e-4 for the slope, which is refitted by a different optimiser). "
             f"Mismatches: {len(mism)}. Full list: `reports/validation_checks.csv`.", "",
             "| Check | Development | Validator | Match |", "|---|---|---|---|"]
    for _, r in ck.iterrows():
        dv = "" if pd.isna(r.get("development")) else f"{r.development:.6g}"
        vv = "" if pd.isna(r.get("validator")) else f"{r.validator:.6g}"
        lines.append(f"| {r.check} | {dv} | {vv} | {'yes' if r.match else '**NO**'} |")
    lines += ["", "## Findings by severity (`reports/validation_findings.csv`)", "", "| Severity | Area | Finding | Development reply | Status |", "|---|---|---|---|---|"]
    for _, r in fd.iterrows():
        lines.append(f"| {r.severity} | {r.area} | {r.finding} | {r.development_reply} | {r.status} |")
    (R / "validation_report.md").write_text("\n".join(lines) + "\n")
    print(f"checks: {int(ck.match.sum())}/{len(ck)} match; findings: {fd.severity.value_counts().to_dict()}")
    if len(mism):
        print(mism.to_string(index=False))


if __name__ == "__main__":
    main()
