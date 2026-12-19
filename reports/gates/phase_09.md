# Gate report — Phase 9: Final test and explanation (2026-12-19)

**Status: GATE PASSED by user on 2026-12-19** ("Get passed", read as "Gate passed"). Defaults kept: no supplementary read of test loss columns (loss on test stays not run); calibration slope 0.887 accepted as a known weakness, recalibration to be triggered by Phase 10 monitoring.

## The single test opening
* Settings were fixed in `configs/default.yaml` → `phase9` first. A dry run on the calibration
  split then checked the code; the frozen models reproduce Phase 7 exactly (max |diff|
  5.6e-17).
* **Opened once on 2026-12-18** (`reports/test_open_log.json`, `reports/test_access_log.csv`):
  * 226,512 loans, 8,479 defaults (3.74%), issued 2017-10 to 2018-03.
  * All 8 models were saved with labels to `data/processed/test_predictions.parquet`. Every later
    step reads labels only from that file: `audit.py` masks the raw label on load and `explain.py`
    drops it. A test enforces this.
* A second opening is refused (tested). `make reproduce` runs `--reproduce`, which reproduced the
  saved predictions to 2.2e-16 and appended a log entry; it runs no new analysis.

## Test performance (`final_test.json`, `final_test_metrics.csv`, `final_test_comparisons.csv`)
| Model | Role | AUC [95%] | KS | Mean PD vs observed | Calibration slope [95%] | Approval at break-even |
|---|---|---|---|---|---|---|
| xgb_monotone | **champion** | **0.702 [0.696, 0.707]** | 0.295 | 3.92% vs 3.74% | **0.887 [0.858, 0.912]** | 67.9% |
| lightgbm | challenger | 0.703 [0.697, 0.708] | 0.294 | 3.95% | 0.879 [0.853, 0.904] | 68.2% |
| xgb_unconstrained | candidate | 0.706 [0.700, 0.712] | 0.300 | 3.95% | 0.889 | 67.8% |
| hist GB / CatBoost / RF | candidates | 0.703 / 0.700 / 0.688 | | | 0.89 / 0.87 / 0.96 | |
| scorecard | benchmark | 0.663 [0.657, 0.669] | 0.239 | 3.66% | 0.942 [0.906, 0.975] | 69.5% |
| decision tree | candidate | 0.643 | 0.208 | | 0.928 | |

* **The champion beats the scorecard** by +0.039 AUC [+0.035, +0.043], and in log loss too.
* **Against LightGBM and hist GB it is a tie** (both intervals span 0). As Phase 8 predicted,
  the unconstrained setting beats it by 0.004 [0.003, 0.005]: the cost of the monotone
  constraints.
* **Test AUC sits inside the backtest range** (Phase 8: 0.697–0.726 across W1–W5, mean 0.711; W5 0.705) and close to validation
  (0.698). No sign of overfitting to the development data.
* **Calibration miss.** The champion's slope is 0.887, below the 0.9–1.1 target, and its
  interval only just reaches 0.91. Predictions are slightly too spread out, and mean PD is
  0.18 pp above observed.
  * By vintage the slope falls from 0.94 (2017-10) to 0.83 (2018-03), and it is 0.82 for 60-month
    loans.
  * **It is not fixed on test data.** The recommended remedy is Phase 10 monitoring: recalibrate
    on the newest matured cohort when the slope alarm fires.
* **Champion policy (m = 0.1):**

  | Decision | Share | Default rate | Mean PD |
  |---|---|---|---|
  | Approve | 52.3% | 1.97% | 1.95% |
  | Refer | 10.9% | 3.19% | |
  | Decline | 36.8% | 6.42% | 7.00% |

  Bands: Low 1.35%, Medium 3.23%, High 6.96% observed default, rising as designed.

## Explanations (`src/explain.py`)
* **SHAP:** exact TreeSHAP on a stratified sample of 10,000 test loans (374 defaults). Outputs
  are `shap_importance.csv`, `figures/shap_summary.png`, `shap_importance.png` and
  `shap_dependence_top6.png`.
  * Top inputs: credit score, accounts opened in 24 months, DTI, loan-to-income, accounts opened
    in 12 months, purpose.
  * The leading groups are recent credit seeking and income/debt burden.
  * Gain and validation permutation importance agree on the top four. The largest disagreement is
    term: rank 7 by SHAP, 13 by gain.
* **Direction check** (`tables/shap_direction_check.csv`). Every constrained feature agrees.
  **Five unconstrained features disagree**; each was investigated on train:
  * `mths_since_last_record`, `tot_coll_amt` and `pct_tl_nvr_dlq`: train data itself contradicts
    the prior (Phase 4 already marked them "disagrees"). The model follows the data.
  * `revol_bal_to_income`: positive on its own, but negative within every DTI fifth. This is a
    conditional effect shared with DTI.
  * `pub_rec`: tiny effect (mean |SHAP| 0.004), collinear with bankruptcies and record recency.
* **Reason codes** (`configs/reason_codes.yaml`; one row per sampled applicant in
  `reports/reason_codes.csv`, kept out of git; all applicants in
  `data/processed/reason_codes_test.parquet`). Each applicant gets PD, score, band, decision, 4
  raising and 2 lowering factors, and a one-sentence summary. Example: "Loan term of 60 months
  raised the estimated risk."
  * **All 53 features that reach the output have wording.** Every declined or referred applicant
    has 4 raising reasons, which carry a median 56% of the raising SHAP.
  * **Weakness:** 23.4% of declined or referred applicants carry a counter-intuitive reason,
    mostly revolving balance to income. These are flagged `analyst_review_reason_direction`, not
    hidden.

## Fairness audit (`fairness_audit.csv`, `tables/proxy_test.csv`)
* **The data holds no protected attributes, so fairness cannot be measured and no fairness
  claim is made.**
* What follows are audit groups, not protected classes: census region (a geographic proxy, kept
  out of the model) and income fifth (income is itself a model input).
* **Tolerances:** approval ratio below 0.80 is a screening heuristic, not a legal test. The
  calibration gap tolerance is ±0.5 pp, flagged only when the whole interval lies outside it.

| Group gaps (champion, break-even cut-off) | Result | Against the tolerance |
|---|---|---|
| Region: lowest approval ratio | 0.958 (South) | within |
| Region: calibration gap | Midwest −0.48 pp [−0.65, −0.30] (over-predicted), others within ±0.16 | within; interval not wholly outside |
| Income Q1 vs Q5: approval ratio | **0.68** | **flagged** |
| Income: approval ratio under the full policy | 0.44 | flagged |
| Income Q1: calibration gap | −0.44 pp | within |

* **The income flag is expected,** since low income raises PD through the debt-burden ratios.
  LightGBM (0.66) and the scorecard (0.72, plus Q2 0.78) show it too. The defaults among those
  approved stay close across fifths (Q1 2.6% vs Q5 1.9%).
* **Proxy test.** Model inputs predict census region with macro AUC 0.646, a moderate geographic
  signal. The main drivers are total current balance, home ownership, mortgage accounts and
  income, reflecting regional housing costs.
  * **Decision: keep these inputs.** No geographic field enters the model, and coarsening the
    drivers would remove real credit information. Disclosed for legal review, since a lawyer is
    needed for any lending use.

## Stress tests on 1,000 test applicants (`stress_tests.csv`): sensitivity, not a forecast
| Shock | Mean PD change | Rows up / down | Sensible |
|---|---|---|---|
| Income −10% (DTI linked) | +0.30 pp | 92% / 7% | yes |
| Income −20% (DTI linked) | +0.67 pp | 95% / 4% | yes |
| DTI +5 points | +0.37 pp | 91% / 0% | yes |
| Loan amount +20% | +0.36 pp | 81% / 16% | yes |
| Income missing | **−0.48 pp** | 44% / 56% | no prior |
| DTI missing | **−0.29 pp** | 50% / 47% | no prior |
| Inquiries missing | **−0.30 pp** | 0% / 37% | no prior |
| Employment length missing | +0.62 pp | 88% / 3% | no prior |

* **Finding: a missing income, DTI or inquiry count LOWERS the PD.** Imputation uses train
  medians.
* **Decision for Phase 10:** the API sends any applicant with a missing key input to refer. It
  never scores them as approved. Missing income already makes affordability not assessable,
  which means refer.

## Counterfactuals (`counterfactuals.csv`, `tables/counterfactual_summary.csv`, `counterfactual_constraints.md`)
* **Who was searched:** 1,000 applicants declined or referred with PD above the approve
  threshold (0.0385). A further 25,240 were referred with PD already below it (affordability
  only), so they were outside the search.
* **Validity: 64.9%** have a feasible, plausible change of 3 features or fewer. The mean change
  touches 1.55 features. Only 0.2% met the target solely outside the training range.
* **Which levers appear in feasible changes:** loan cut 51%, switch to 36 months 38%, revolving
  paydown 32%, DTI cut 34%. All three sampled changes were re-scored independently and matched.
* **Failures:** 35.1% have no feasible change; their risk sits in immutable history fields.
  Refers: 98% valid; declines: 61% valid.
* **Actionability by group:** income Q1 53.6%, Q5 74.2%; regions 63–68%. Lower-income applicants
  have fewer feasible paths.

## Phase 8A modules on test
| Module | Test result | Outcome |
|---|---|---|
| OOD flag (`tables/ood_test.csv`) | 2.55% flagged; default rate 4.70% [4.19, 5.28] vs 3.72% [3.64, 3.80]; AUC 0.704 vs 0.702 | **On test the default-rate intervals no longer overlap**, so the flag is informative about level, not ranking |
| PD interval (`tables/pd_interval_test.csv`) | **13/20 bins covered = 0.65 vs nominal 0.95** | **Withdrawn, not published**: coverage does not hold out of time (same drift as the slope) |
| Survival at 12 months (`tables/survival_test.csv`) | XGBoost-Cox 0.696 (−0.006 [−0.008, −0.003]); Cox 0.660 (−0.043) | The classifier wins, as on validation. 24 months is not observable on test (12–17 months of follow-up) |
| Loss and exposure | **Not run** | LGD, EAD and recovery columns were not saved at the opening, and no extra read was approved |
| Transfer (`transfer_tests.csv`, `target_comparison.md`) | Same loans, lifetime target: AUC 0.688 [0.682, 0.694] vs 12-month 0.687 | **No independent second dataset.** This is target-definition shift only; it supports no generalisation claim (Nepal included) |
| Tier B / macro | skipped | as in 8A |

## Pass conditions
| Condition | Result |
|---|---|
| One test opening only | **Met**: log, refusal test and reproduce-only mode |
| Reason codes cover every principal factor | **Met**: 53/53 output features have wording; 100% of declined or referred applicants have 4 raising reasons. Counter-intuitive reasons are flagged, not hidden |
| Group gaps reported against a stated tolerance | **Met**: region within tolerance; income Q1 flagged at 0.68 against 0.80 and explained. No protected attributes, so no fairness claim |
| Evidence files | final_test.json, SHAP plots, reason_codes.csv, fairness_audit.csv, stress_tests.csv, test-open log, test_predictions.parquet: **all present** |

`make phase9` (reproduce check, explain, audit) takes about 6 minutes. **78/78 tests pass.**

## What would make this result wrong?
1. **The calibration slope is drifting.** Test slope 0.887, and 0.83 in the last month, so PD
   levels on newer applicants may be too extreme. Ranking held steady.
2. **One time period, one lender.** Every test loan was issued in 2017-10 to 2018-03 by
   LendingClub. Nothing transfers to Nepal without local data.
3. **Approved loans only (selection bias).** Performance on applicants LendingClub declined is
   unknown (`selection_bias.md`).
4. **Counterfactual links are approximate:** a revolving paydown doesn't lower DTI unless moved
   separately.
5. **The OOD threshold and PD interval bins came from validation.** On test, the interval failed
   and was withdrawn.

## Open questions for you
1. **Loss on test:** allow one logged extra read of the test loans' recovery and balance
   columns? Otherwise it stays "not run".
2. **Calibration drift:** accept the 0.887 slope as a known weakness, with recalibration triggered
   by monitoring in Phase 10?
