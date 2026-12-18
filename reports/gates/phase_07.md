# Gate report — Phase 7: Calibration and cut-off (2026-12-18)

**Status: GATE PASSED by user on 2026-12-18.** No changes: margin 0.04, severe PD × 2, materiality 0.005 AUC kept.

## What was done
* **`reports/selection_rule.md` written and dated first**, before any calibrated or cut-off
  result existed. It discloses the Phase 5–6 numbers already known.
* **Calibration** (`src/calibrate.py`):
  * For all 8 models, four calibrators were fitted on the **calibration split only**
    (2017-05 → 2017-08; 158,756 loans; 6,024 defaults): Platt and isotonic, each pooled and per
    loan term.
  * They were compared on **validation** (2016-08 → 2017-03; 264,749 loans; 10,129 defaults).
    The lowest log loss wins; within 0.00005 the simpler one wins.
  * A per-term calibrator is fitted only where a term has ≥ 500 defaults (the new config
    value `calibration_min_defaults_per_stratum`, the same bar as Phase 2). Both terms qualify
    (36m: 4,113; 60m: 1,911).
  * **No per-region calibrator** is fitted, because that would make geography a PD input
    (CLAUDE.md rule 6).
  * Region and vintage are **assessed only**.
* **Cut-off, bands and policy** (`src/cutoff.py`):
  * LGD estimated from recoveries on train defaults.
  * Break-even cut-off and score.
  * Low / Medium / High bands.
  * Cut-off curves for every model.
  * Metrics at the cut-off, with 95% bootstrap intervals.
  * The margin-of-safety policy (`reports/policy_rule.md`).
* **Bug found and fixed:** Phase 6 had saved each XGBoost model with 50 trees beyond its
  early-stopping point. Phase 6's metrics used the right tree count and stand. A loader now
  trims saved models, and future saves store only the trees used. A check that rescored
  validation against the Phase 6 file caught this.
* **The pickle path bug recurred** (calibrators saved under `__main__`) and is fixed the same
  way as in Phase 4. A test loads the saved calibrators.
* 10 new tests; **61/61 pass**. `make calibrate` rebuilds the phase. Test split never loaded.

## Evidence
**Calibration comparison** (`tables/calibration_comparison.csv`; choice in
`tables/calibration_choice.json`): Platt pooled wins for 7 models and Platt per-term for the
decision tree. Isotonic never wins under the rule. At best it comes within 0.00001 of the
chosen calibrator (inside the 0.00005 tie margin, so the simpler Platt wins); otherwise it is
worse by up to 0.00045.

**Calibrated, on validation** (`reports/calibration_metrics.csv`, 95% bootstrap intervals,
1,000 resamples):

| Model | Calibration slope | ECE | Mean PD (observed 3.83%) | Brier | AUC (unchanged by Platt) |
|---|---|---|---|---|---|
| scorecard | 0.953 [0.920, 0.987] | 0.0013 | 3.85% | 0.0363 | 0.657 |
| decision_tree | 0.952 [0.913, 0.993] | 0.0013 | 3.85% | 0.0365 | 0.635 |
| random_forest | 0.990 [0.960, 1.022] | 0.0007 | 3.85% | 0.0362 | 0.682 |
| hist_gradient_boosting | 0.966 [0.939, 0.993] | 0.0016 | 3.92% | 0.0360 | 0.697 |
| lightgbm | 0.969 [0.943, 0.997] | 0.0016 | 3.93% | 0.0360 | 0.700 |
| catboost | 0.966 [0.937, 0.993] | 0.0014 | 3.91% | 0.0360 | 0.697 |
| xgb_monotone | 0.970 [0.941, 0.998] | 0.0016 | 3.92% | 0.0360 | 0.698 |
| xgb_unconstrained | 0.963 [0.936, 0.990] | 0.0015 | 3.93% | 0.0360 | 0.703 |

Before calibration, the mean PD was 3.0–3.1% and ECE 0.007–0.008
(`figures/calibration_reliability_overall.png`).

**Calibration by stratum, validation** (`reports/calibration_by_stratum.csv`,
`tables/calibration_by_band.csv`, `figures/calibration_by_stratum_*.png`). The table counts
the strata where the mean PD falls inside the observed 95% interval:

| Dimension | xgb_monotone | Largest miss (observed − PD) |
|---|---|---|
| Term (product) | 1 of 2 | 36m: −0.10 pp (over-predicts); 60m inside |
| Census region | 2 of 4 | **Midwest −0.41 pp** (over-predicts); West +0.18 pp (under-predicts) |
| Vintage (8 issue months) | 7 of 8 | 2016-10: −0.34 pp |
| Band | 2 of 3 | High: −0.27 pp (over-predicts, the cautious side) |
| State (49) | 34 of 49 | per-state detail in the file |

Calibration slopes by stratum (xgb_monotone, strata with ≥ 100 defaults):

| Dimension | Slope range |
|---|---|
| Term | 0.94–0.98 |
| Census region | 0.95–0.99 |
| Vintage | 0.89–1.05 |
| 27 states | 0.73–1.23 (small samples) |

**Economics** (`tables/economics.json`, `tables/lgd_estimate.csv`):
* LGD **0.905**, estimated: 36,754 train defaults, 9.5% net recovery, 0.87–0.95 by issue year.
* Margin **0.04 (ASSUMPTION)**.
* **Break-even PD 4.23%, score 577.**

**Bands** (`reports/bands.csv`): every model passes both brief rules on validation.
* Low and Medium each hold 23–44% of applicants (rule: ≥ 10%).
* Default rates rise from band to band with non-overlapping bootstrap intervals.

For xgb_monotone, the 95% intervals are:

| Band | Default rate |
|---|---|
| Low | 1.35% [1.27, 1.42] |
| Medium | 3.18% [3.07, 3.29] |
| High | 6.87% [6.70, 7.04] |

**At the cut-off, validation** (`tables/cutoff_metrics.csv`, `reports/cutoff_analysis.csv`,
`figures/cutoff_approval_vs_badrate.png`):

| Model | Approval rate | Bad rate among approved | Recall of defaults | Precision | F1 | Realised profit per unit (assumed margin) |
|---|---|---|---|---|---|---|
| scorecard | 65.8% | 2.59% | 55.5% [54.6, 56.4] | 6.2% | 0.112 | 0.93% [0.87, 0.99] |
| xgb_monotone | 66.1% | 2.27% | 60.8% [59.8, 61.7] | 6.9% | 0.123 | 1.16% [1.11, 1.21] |
| xgb_unconstrained | 66.6% | 2.24% | 61.1% [60.1, 62.0] | 7.0% | 0.125 | 1.17% [1.12, 1.22] |
| lightgbm | 66.7% | 2.27% | 60.4% [59.5, 61.4] | 7.0% | 0.125 | 1.17% [1.11, 1.22] |

**Headline business number, recall of defaults at a fixed 80% approval rate:**

| Model | Recall of defaults |
|---|---|
| scorecard | 37.8% [36.8, 38.7] |
| xgb_monotone | 43.4% [42.4, 44.3] |
| xgb_unconstrained | 44.2% [43.2, 45.1] |

All 8 models are in the table files. Confusion-matrix counts are in `cutoff_metrics.csv`.

**Margin of safety** (`reports/policy_rule.md`, `tables/margin_of_safety*.csv`,
`figures/bands_and_margin_of_safety.png`; calibration split, hypothetical severe scenario of
PD × 2):

| Model | Margin m | Approve / refer / decline |
|---|---|---|
| XGBoost (both) | 0.1 | 54–55% / 10–11% / 35% |
| scorecard | 0.3 | 44% / 21% / 35% |

**Nepal NFRS 9 PD floor (2.5%):** 26–40% of validation applicants have a calibrated PD below
the floor. Raw and floored PDs will be reported side by side (Phase 10 outputs). The floor
sits below the cut-off, so it changes no decision.

## Pass conditions
| Condition | Result |
|---|---|
| Calibration slope 0.9–1.1 on validation, or the miss explained | **Met for all 8 models** (0.95–0.99; every interval's lower end ≥ 0.91) |
| Reliability plots overall and by band, product, region and vintage | **Met** |
| bands.csv, cutoff_analysis.csv | **Met** |
| Every economic input flagged as an assumption | **Met**: margin, severe scenario and loss budget are flagged ASSUMPTION or HYPOTHETICAL; LGD is flagged as estimated, with its method |
| No cross-stratum reuse; thin strata marked `uncalibrated_stratum` | **Met**, enforced by a test. No validation row was uncalibrated: both terms have their own calibrator |

## Decisions made / alternatives rejected
* **Isotonic rejected.** It is never better beyond the tie margin, and it reduces AUC slightly
  through ties.
* **Per-term calibration rejected for 7 of 8 models.** Its gain was within the tie margin, so
  the simpler pooled Platt wins.
* **LGD estimated, not the NRB 45% minimum.** Recovery data exist, and the brief says to
  estimate where possible. The 45% fallback would roughly double the break-even PD.
* **Bands are cut on the calibration split and checked on validation**, so the boundary is not
  fitted to the rows that judge it.

## What would make this result wrong?
1. **The calibrator is fitted on later data than it is judged on.** The brief prescribes
   fitting on the calibration split (2017-05 → 2017-08) and comparing on validation (2016-08 →
   2017-03), which is earlier. The near-perfect validation calibration partly reflects the two
   periods having similar default rates (3.79% against 3.83%). The honest out-of-time check
   is Phase 9's test set (2017-10 → 2018-03).
2. **The cut-off depends heavily on the assumed margin**
   (`tables/break_even_sensitivity.csv`):

   | Margin | Break-even PD | XGBoost approval rate |
   |---|---|---|
   | 2% | 2.16% | 32% |
   | 4% | 4.23% | 66% |
   | 6% | 6.22% | 83% |
   | 8% | 8.12% | 92% |

   The margin is a placeholder, not an estimate.
3. **The profit arithmetic is one-period and simplified.** It ignores interest timing,
   prepayment, funding cost, servicing cost and the 60-month loans' later years, and the LGD
   excludes unpaid interest. "Profit" ranks cut-offs; it is not an estimate of return.
4. **Regional miscalibration:** Midwest PDs run 0.41 percentage points high and West 0.18 low.
   Because region is kept out of the model by rule, this is not corrected, and it feeds the G5
   fairness screen in Phase 8.
5. **The severe scenario (PD × 2) is hypothetical.** The data contain no recession; the worst
   observed cohort window was 1.22×.

## Open questions for you
1. **The margin (12-month net margin per unit of exposure).** 4% is a placeholder and it moves
   the approval rate from 32% to 92% across 2–8%. Keep 4%, or give a value (for example,
   average interest rate minus your assumed funding and servicing cost)?
2. **Severe scenario and loss budget.** PD × 2 with "no expected loss in the severe case". Keep
   both, or change them?
3. **Selection-rule materiality.** 0.005 AUC (`reports/selection_rule.md`). This is the last
   chance to change it before Phase 8 results exist.
