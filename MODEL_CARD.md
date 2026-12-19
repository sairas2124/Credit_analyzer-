# Model card: xgb_monotone, bundle v1.0.0

**Status: champion_pending_validation.** No named human has validated it
(`reports/validation_signoff.md`). `compliance_claim: none`. It was written in the style of an
independent validator's checklist (SR 26-2 was used only as a list of what reviewers look for). No
compliance is claimed.

## Purpose and use
* **Intended use:** research and education. It estimates a 12-month PD for unsecured personal-loan
  applications from application-time information, and supports a policy that approves, refers or
  declines.
* **Out of scope:**
  * real lending decisions without legal and regulatory review
  * any population other than LendingClub-style US personal loans, including Nepal, where no local
    data was used
  * provisioning (IFRS 9 / NFRS 9 / CECL) and regulatory capital

## Data
* **Source:** LendingClub accepted loans, 2007–2018 (HF mirror, CC0 tag; LendingClub's terms
  unread: open legal risk).
* **Training:** the train split (2007-06 to 2016-06), application-time inputs only
  (`reports/feature_availability.csv`). Protected attributes and geographic proxies (state,
  zip code) are excluded.
* **Selection bias:** only approved and funded loans are observed.

| Split | Issue months | Loans | Defaults | Default rate [95%] |
|---|---|---|---|---|
| train | 2007-06 to 2016-06 | 1,116,432 | 36,754 | 3.29% [3.26, 3.33] |
| validation | 2016-08 to 2017-03 | 264,749 | 10,129 | 3.83% [3.75, 3.90] |
| calibration | 2017-05 to 2017-08 | 158,756 | 6,024 | 3.79% [3.70, 3.89] |
| test | 2017-10 to 2018-03 | 226,512 | 8,479 | 3.74% [3.67, 3.82] |
| gap | 2016-07 to 2017-09 | 104,092 | 4,261 | 4.09% [3.98, 4.22] |

## Model
* **Algorithm:** XGBoost binary:logistic, hist, with monotone constraints from the expected-
  direction table. Tuned with Optuna on expanding time folds.
* **Calibration:** Platt (pooled), fitted on the calibration split.
* **Selection:** chosen by a rule dated before results (`reports/selection_rule.md`), on
  out-of-time ranking, calibration, stability, fairness and business value. **Never by accuracy.**

## Performance (test set, opened once)
| Metric | Value [95% bootstrap] |
|---|---|
| AUC | 0.702 [0.696, 0.707] |
| KS | 0.295 [0.286, 0.306] |
| ECE | 0.0028 [0.0024, 0.0036] |
| Calibration slope | 0.887 [0.858, 0.912]: **below the 0.9 target** |
| Mean PD vs observed | 3.92% vs 3.74% |
| Test loans / defaults | 226,512 / 8,479 |

All models, with intervals: `reports/final_test_metrics.csv`. By vintage, term and region:
`reports/final_test_segments.csv`.

## Stability
* **Backtests:** AUC across 5 rolling windows (`reports/backtest_metrics.csv`).
* **Feature drift:** PSI in `reports/tables/psi_features.csv`.
* **Calibration slope over time:** falls across the test months (`reports/monitoring_demo.csv`).

## Explanations and reason codes
* **SHAP:** TreeSHAP on a stratified test sample (`reports/shap_importance.csv`, `reports/figures/shap_*.png`).
* **Reason codes:** every input has wording (`configs/reason_codes.yaml`). Each decision returns
  four raising and two lowering factors.
* **Known issue:** some reasons point against the expected direction. Their share among declined
  or referred applicants is
  23.4%;
  they are flagged for analyst review.
* **Under US rules** (ECOA / Regulation B, CFPB Circular 2022-03), adverse-action reasons must be
  specific and accurate. Any real deployment needs legal review.

## Fairness
**No protected attributes exist in the data, so fairness cannot be measured and no claim is made.**
* **Audit groups:** region and income (`reports/fairness_audit.csv`, `reports/policy_fairness.csv`).
* **Income gap under the policy:** the lowest income fifth's approval ratio is
  0.45,
  against the 0.80 heuristic. Accepted by the user as risk- and affordability-based, and
  flagged for legal review.
* **Proxy test:** model inputs predict region with macro AUC
  0.646.

## Economics and policy
* **Assumptions:** margin 4%, break-even PD
  4.23%, margin of safety
  0.1.
* **LGD:** flat 0.905, estimated from recoveries.
  The EAD-share model is from Phase 8A.
* **Severe scenario:** hypothetical (PD × 2).
* **Expected loss** is a portfolio statistic, not a provision.

## Monitoring triggers
See `docs/monitoring.md`: drift, calibration slope, band default rates, AUC and KS drop,
approval rate, OOD rate, and referral overrides. **No automatic retraining.**

## Known weaknesses
1. Test calibration slope below target, worsening in the latest months.
2. A missing key input lowers the PD (imputation), so the API refers such applicants.
3. One lender and one period, approved loans only, no reject inference.
4. LGD is flat (recovery is not predictable at application), and realised loss on test was not
   measured.
5. The PD interval was withdrawn: test coverage was below nominal.
6. There are no protected attributes, so fairness cannot be measured.
7. `loan_amnt` may reflect reductions by LendingClub's credit department (data dictionary). It is kept as an application input by user decision (2026-12-17).

## Version
Bundle `models/bundles/v1.0.0` (hashes in `models/model_registry.json`), config hash in its
`metadata.json`, and the git commit at build time.
