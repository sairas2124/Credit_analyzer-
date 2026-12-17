# Gate report — Phase 1: Target and leakage (2026-12-17)

**Status: GATE PASSED by user on 2026-12-17.**

## What was done
* Fixed the default definition, horizon, snapshot and observation window in
  `configs/default.yaml` before computing any outcome. Built `default_12m` (`src/target.py`).
* Checked the timestamp of the bureau block empirically, classified all 151 columns by
  availability (`src/availability.py`), and ran a single-feature leakage scan on loans
  issued up to 2015-12 only (`src/leakage.py`).
* Tested the constant-hazard lifetime assumption on matured cohorts and set a conservative
  multiplier by a stated rule.
* Wrote `sicr_policy.md` and `selection_bias.md`. 19 unit tests (`tests/test_target.py`,
  log in `reports/test_log.txt`).
* Reproduced the phase end to end with `make target test`.

## Evidence
| File | Key numbers |
|---|---|
| `reports/target_definition.md`, `tables/target_counts.json` | 1,870,541 loans in population; 65,647 defaults (0.03510); dropped 387,378 immature + 2,749 credit-policy loans |
| `tables/snapshot_evidence.json` | last_pymnt_d max 2019-03 (853,003 loans); next_pymnt_d 2019-04 (912,221) |
| `tables/target_by_issue_month.csv` | no end-of-window fall-off (2018-03: 0.03964) |
| `tables/target_lag_sensitivity.csv` | default rate 0.05453 / **0.03510** / 0.02330 at lag 1 / **4** / 6 |
| `tables/target_vs_zenodo.csv` | 0 loans Zenodo calls fully paid labelled default |
| `tables/term_assumption_check.csv`, `term_assumption_multiplier.json` | observed / constant-hazard 1.16–1.84 (12 cohorts ≥ 1,000 loans) → multiplier 1.85 |
| `tables/bureau_timestamp_test.csv` | bureau age matches issue month (median diff −1 to +2 months); 0.0% within a month of snapshot age |
| `reports/feature_availability.csv` | 151/151 columns decided: 92 candidate inputs, 7 lender-pricing set, 44 excluded, 4 LGD/EAD-target-only, 1 each time key / target / target timing / audit-and-stratum |
| `reports/leakage_scan.csv` | 884,691 scan rows, 27,533 defaults; 8 columns above 0.80, all post-origination and dropped; **0 model-eligible columns above 0.80**; highest candidate input 0.590 (`acc_open_past_24mths`); lender `sub_grade` 0.692 |
| `tables/null_share_by_year.csv` | 66 candidate inputs are not mostly filled before 2012: 11 from 2012, 23 from 2013, 14 from 2016, 18 never mostly filled (joint, secondary-applicant and sparse delinquency fields) |
| `reports/sicr_policy.md`, `reports/selection_bias.md` | application PD only is built; SICR documented; approved and funded loans only |

## Pass conditions
| Condition | Result |
|---|---|
| Every column has a decision | **Met**: 151/151, enforced by code and a test |
| No model input fails availability | **Met**: all 92 candidate inputs are `at_application`; test passes |
| Any single feature with AUC > 0.80 explained or dropped | **Met**: 8 alarms, all post-origination, dropped with reasons in `leakage_scan.csv` |
| sicr_policy.md separates application PD, re-scoring and SICR | **Met** |
| Horizon and regulatory_mode set in the config | **Met**: horizon 12, `nepal_nfrs9`, term assumption filled |
| Unresolved loans dropped and counted | **Met**: 387,378 immature, 2,749 credit-policy |

## Extension modules (`extension_plan.csv` updated)
* term_horizon_lifetime_pd_sicr: **partial** (12-month target built; lifetime assumption-based; SICR documented).
* reject_inference_and_selection_bias: **partial** (documented; no rejected-file comparison).
* nfrs9_history_check: **implemented** (10.83 years).

## Decisions made / alternatives rejected
* **Kept matured `Current` loans as non-defaults** rather than dropping all non-terminal
  loans, the Zenodo-style "resolved-only" approach, which biases 2016–2018 vintages.
* **Lag 4 rather than lag 1.** Lag 1 would define default as the first missed payment, which
  is not 90 DPD and does not match the NFRS 9 default concept.
* **Lender grade and rate kept out of the core**, but retained as a comparison feature set,
  as the brief asks.
* **Rejected using Zenodo's `experience_c`** ("new to LendingClub"). It exists only for
  Zenodo's resolved-loan subset, so joining it would leak resolution status.
* **Leakage scan by binned bad-rate AUC** rather than raw-value AUC. It catches non-monotone
  and categorical leakage (for example date strings) at the cost of slight in-sample optimism.

## What would make this result wrong?
1. **Default timing.** The 12-month rate moves from 2.3% to 5.5% across plausible lags.
   Calibration level, the PD floor's bite and the lifetime multiplier all inherit this.
   Ranking is less exposed. This is the largest single risk to the target.
2. **A hidden refresh in a bureau field.** The timestamp test covers the block that holds
   `mo_sin_old_rev_tl_op`. A field refreshed separately would slip past it, but the leakage
   scan shows no candidate input above 0.59.
3. **Process changes posing as signal.** 66 candidate inputs are mostly filled only from 2012–2016 or never.
   Phase 3/4 must test missingness stability, or the model may learn "which era" instead of
   "which borrower".
4. **Univariate scan blind spot.** Leakage spread across several weak columns would not
   trip a single-feature alarm. The Phase 6 check (a gain much larger than the scorecard's)
   is the backstop.

## Open questions
* None blocking. Unchanged from Phase 0: `bureau_max_age_days` (for Phase 10), and whether
  you will supply the Kaggle rejected-application file for the selection-bias comparison.
