# Gate report — Phase 9A: Portfolio, scenarios and policy (2026-12-19)

**Status: GATE PASSED by user on 2026-12-19** ("Get passed", read as "Gate passed"). Income gap decision: (a) accepted as risk- and affordability-based, disclosed, flagged for legal review.

All settings were fixed before any 9A result: `configs/default.yaml` → `phase9a` and
`configs/scenario_definitions.yaml`.
* **Test labels** are read only from `data/processed/test_predictions.parquet`.
* **Test features** are re-read with the label masked, for the scenarios and the OOD flags. A test
  enforces both.
* **Expected loss (EL)** = calibrated champion PD × flat LGD 0.905 × EAD, where EAD is loan amount
  × the Phase 8A EAD-share model.
* **These are portfolio statistics,** not a regulatory capital figure and not a provision.
* **Realised loss on test is not run** (your Phase 9 decision).

`make phase9a` takes about 40 seconds. 6 new tests; **84/84 pass**.

## Portfolio (`portfolio_summary.csv`, `concentration.csv`)
| | All test loans (as originated) | Policy-approved book (m = 0.1, with OOD refer) |
|---|---|---|
| Loans / exposure | 226,512 / $3.56 bn | 116,309 / $1.60 bn |
| Expected loss rate | **3.54%** of exposure | **1.59%** |
| Mean PD vs observed 12-month default | 3.92% vs 3.74% | 1.95% vs 1.97% |
| Band mix (Low / Medium / High) | 37% / 31% / 32% | 61% / 39% / 0% |
| Median loan (p10 to p90) | $13,000 ($4,800 to $31,000) | $11,000 ($4,000 to $27,900) |

**Concentration** (HHI on exposure; the even-split value in brackets):
* **Region:** 0.27 [0.25]. The top-3 regions hold 82% of exposure.
* **Purpose:** 0.37 [0.07]. Debt consolidation alone is 56% of exposure but 54% of EL; "other"
  carries 1.46× its exposure share in EL.
* **Term:** 60-month loans are 42% of exposure but **52% of EL**.
* **Vintage:** spread evenly.

## Correlated losses (`tables/default_correlation.csv`, `loss_distribution.csv`)
* **Estimated correlation.** Estimated on development data only (the last 34 months,
  1.16 million loans): asset correlation **ρ = 0.0021** across monthly cohorts and 0.0026 across
  month × region cells.
  * **That is very low, because the window is benign.** It contains no downturn, so it understates
    real correlation. The results are therefore also shown over an **assumed** ρ grid.

| Approved book, loss rate | ρ 0.002 (estimated) | ρ 0.03 (assumed) | ρ 0.10 (assumed) | ρ 0.20 (assumed) |
|---|---|---|---|---|
| Expected | 1.59% | 1.59% | 1.59% | 1.60% |
| 99th percentile | 2.04% | 3.69% | 6.44% | 10.00% |
| 99.9th percentile | 2.21% | 4.85% | 10.05% | 17.68% |

All test loans at ρ 0.10: EL 3.54%, 99th percentile 11.5%.

## Hypothetical stress scenarios (`scenario_results.csv`): sensitivity, not a forecast
Severity is **not** anchored to any supervisory scenario.

| Scenario | Shocks | Mean PD | EL rate | Approve / refer / decline | EL rate, approved book | Unaffordable |
|---|---|---|---|---|---|---|
| Baseline | — | 3.92% | 3.54% | 51.4 / 11.9 / 36.8% | 1.59% | 10.2% |
| Moderate | income −10%, rate +2 pp, employment −2 years, DTI +3, loan +10% | 4.86% | 4.40% | 34.7 / 13.0 / 52.2% | 1.67% | 24.0% |
| Severe | income −20%, rate +4 pp, employment −5 years, DTI +6, loan +20% | 5.80% | 5.21% | 20.8 / 11.4 / 67.8% | 1.71% | 43.6% |

* **The rule protects the approved book.** Approvals fall by 31 points in the severe case, while the
  approved book's EL rises only from 1.59% to 1.71%. Most of the drop comes from affordability:
  unaffordable rises from 10% to 44%. The rate shock acts only through affordability, since rate
  is not a PD input.
* **By segment (severe):** 60-month loans fall to 12% approved, against 25% for 36-month loans.
  Regions fall by 30–32 points each.
* **LGD is not shocked** (no application-time driver, Phase 8A). The EAD share barely moves
  (0.899 to 0.901).

## Margin-of-safety policy on test (`policy_tradeoff.csv`)
The rule is defined in `policy_rule.md`. m = 0.1 was chosen on the calibration split
**before the test opened**, and is enforced by a test. Out-of-distribution applicants now go to
refer (rule line 4).

| m | Approve | Refer | Decline | Bad rate among approved [95%] | Approved EL rate | Realised profit per unit [95%] | Expected profit, severe | Budget met |
|---|---|---|---|---|---|---|---|---|
| 0 | 54.4% | 8.8% | 36.8% | 2.10% | 1.69% | 0.97% [0.93, 1.02] | +0.04% | yes |
| **0.1 (chosen)** | **51.4%** | **11.9%** | **36.8%** | **1.97% [1.89, 2.05]** | **1.59%** | **0.98% [0.94, 1.02]** | **+0.14%** | **yes** |
| 0.3 | 45.6% | 17.6% | 36.8% | 1.79% | 1.43% | 0.95% | +0.28% | yes |
| 1.0 | 29.9% | 33.3% | 36.8% | 1.26% | 1.04% | 0.76% | +0.41% | yes |

* **The loss budget holds on test.** The approved book stays profitable in expectation under the
  hypothetical severe case (PD × 2).
* **Realised profit is flat from m = 0 to 0.2,** so the chosen m costs no measurable return.
  Profit uses the **assumed** 0.04 margin.

## Fairness of policy decisions (`policy_fairness.csv`)
* **No protected attributes exist,** so no fairness claim is made.
* **Audit groups and tolerance:** census region and income fifth, judged against an approval
  ratio of 0.80.

| Group | Approve | Ratio to highest under the policy | At the score cut-off | Flag |
|---|---|---|---|---|
| Region: lowest (South) | 49.7% | 0.92 | 0.96 | within |
| Income Q1 | 30.7% | **0.45** | 0.68 | **flagged** |
| Income Q2 | 45.4% | **0.67** | 0.82 | **flagged** |
| Income Q3 | 52.6% | **0.78** | 0.87 | **flagged** |
| Income Q4 / Q5 | 59.0% / 67.8% | 0.87 / 1.00 | | within |
| Income missing (465) | 0% (79% referred) | 0.00 | | flagged: by design, affordability not assessable |

* **The policy widens the income gaps** compared with the score cut-off, as the brief warned
  conservative cut-offs can. Affordability and the margin both act harder on low incomes.
* **The bad rate among approved stays close:** Q1 2.4% against Q5 1.8%.
* **Region gaps stay within tolerance.**

## Independent validator (`validation/validate.py`, `validation_report.md`)
* **It imports nothing from `src/`** (enforced by a test) and reads only saved artifacts.
* **All 63 recomputed checks match.** It recomputed:
  * the predictions file's hash against the opening log, and the single test_open entry
  * every model's AUC, KS, Brier, log loss, ECE and calibration slope
  * the break-even PD
  * the Phase 9 and 9A policy shares and the bad rate among approved
  * EL rates and band default rates
* **Findings** (2 high, 6 medium, 1 low), each with a development reply:
  * **High: calibration slope 0.887.** You accepted it; Phase 10 monitoring triggers recalibration.
  * **High: missing inputs lower PD.** The Phase 10 API will refer such applicants.
  * **Medium:** income policy gap; counter-intuitive reasons; PD interval withdrawn; loss on test
    not run; no generalisation; assumed economics.
  * **Low:** no human sign-off.
* `validation_signoff.md` stays **validation_pending**. **This is an automated pass, not a human
  validation.**

## Pass conditions
| Condition | Result |
|---|---|
| No raw test labels re-read | **Met**: labels only from the saved predictions; features re-read with the label masked; enforced by tests |
| Every scenario labelled hypothetical | **Met**: in the YAML, in every row and in the tables |
| Margin set before the test opened | **Met**: m = 0.1 from the calibration split (Phase 7/8), enforced by a test |
| Group gaps on policy decisions within the stated tolerance | **Met for region (min 0.92). NOT met for income: Q1 0.45, Q2 0.67, Q3 0.78 against 0.80.** Income is not a protected attribute; the gap comes from risk and affordability by design |
| Validator findings answered | **Met**: each of the 9 has a reply. Two remain open for you |

## What would make this result wrong?
1. **Correlation is estimated from a benign window.** The tail losses at the estimated ρ are far
   too optimistic for a downturn. Use the assumed-ρ rows for planning.
2. **Scenarios move features, not the economy.** For example, a 20% income cut doesn't raise
   unemployment-driven defaults the model never saw.
3. **EL uses a flat LGD and a slightly mis-calibrated PD** (slope 0.887). Realised loss on test
   was not measured.
4. **Profit figures rest on the assumed 0.04 margin.**

## Decision for you
**Income gap under the policy:**
* **(a)** Accept it as risk- and affordability-based, disclosed, and flagged for legal review
  before any use. *Recommended*, since the bad rates among approved are similar across fifths.
* **(b)** Ask for a challenger policy to be explored in Phase 10. That would need a dated
  addendum, and it could not be evaluated on this test set again.
