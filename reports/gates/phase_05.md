# Gate report — Phase 5: Baselines (2026-12-17)

**Status: GATE PASSED by user on 2026-12-18.**

## What was done
* Fitted six models on the same out-of-time train split (1,116,432 loans, 36,754 defaults),
  with fixed settings from `configs/default.yaml` → `baselines`: no tuning, no class weights,
  no resampling and no early stopping (`src/baselines.py`). The models:
  * WoE logistic **scorecard** (benchmark, `src/scorecard.py`)
  * decision tree
  * random forest
  * histogram gradient boosting
  * LightGBM
  * CatBoost
* Scored every model on train (point estimates), **validation** (264,749 loans, 10,129
  defaults) and **calibration** (158,756 loans, 6,024 defaults). Each metric has a 95%
  bootstrap interval from 1,000 resamples (`src/evaluate.py`). The resamples are identical
  across models, so differences can be paired.
* Three comparisons using LightGBM: random split, train from 2013, and adding LendingClub's
  grade and rate.
* **The test set was not loaded.** No new rows were added to `test_access_log.csv`.
* 6 new tests (3 metric checks against sklearn, 3 scorecard tests); **45/45 pass**.
  `make baselines` rebuilds the phase.

## Evidence (`reports/baseline_metrics.csv`)
Validation, 2016-08 → 2017-03 (95% bootstrap interval):

| Model | AUC | KS | Gini | PR-AUC | Log loss | Brier | ECE | Fit (s) |
|---|---|---|---|---|---|---|---|---|
| **scorecard** | **0.657** [0.652, 0.663] | **0.223** [0.215, 0.234] | **0.314** | 0.069 | 0.1574 | 0.0364 | 0.0070 | 33.7 |
| decision_tree | 0.632 [0.627, 0.638] | 0.193 [0.184, 0.202] | 0.264 | 0.062 | 0.1589 | 0.0365 | 0.0060 | 9.6 |
| random_forest | 0.682 [0.677, 0.687] | 0.261 [0.253, 0.271] | 0.364 | 0.077 | 0.1556 | 0.0363 | 0.0073 | 42.6 |
| hist_gradient_boosting | 0.697 [0.692, 0.702] | 0.285 [0.276, 0.294] | 0.395 | 0.086 | 0.1539 | 0.0361 | 0.0077 | 18.8 |
| lightgbm | 0.700 [0.694, 0.705] | 0.284 [0.277, 0.295] | 0.399 | 0.086 | 0.1536 | 0.0361 | 0.0073 | 12.6 |
| catboost | 0.697 [0.692, 0.702] | 0.284 [0.276, 0.294] | 0.393 | 0.085 | 0.1540 | 0.0361 | 0.0077 | 18.4 |

The calibration set, 2017-05 → 2017-08, ranks the models in the same order. Scorecard AUC
0.665 [0.658, 0.671], KS 0.237; LightGBM AUC 0.702 [0.696, 0.709], KS 0.297.

**Uncalibrated level.** Mean PD on validation is 3.06–3.22% against an observed 3.83%. Every
model under-predicts, most in the riskiest decile (`figures/baseline_roc_pr_calibration.png`),
which matches the Phase 2 drift.

**Overfitting check** (train AUC → validation AUC): random forest 0.785 → 0.682; LightGBM
0.781 → 0.700; CatBoost 0.734 → 0.697; scorecard 0.681 → 0.657.

**Scorecard** (`tables/scorecard_iv.csv`, `tables/scorecard_points.csv`,
`tables/baseline_scorecard_summary.json`):
* 18 features selected by information value. No feature has IV above 0.5, so none looks
  suspicious; the highest is `acc_open_past_24mths` at 0.111.
* 2 features were dropped for a wrong-sign coefficient: `mo_sin_rcnt_rev_tl_op` and
  `debt_ex_mort_to_income`.
* 156 attribute rows. Scores range from 458 to 665 points on the base 600 / 50:1 / PDO 20 scale.
* FICO points rise monotonically, 26.7 → 42.7 across its 10 bins.

**Lift** (`tables/lift_by_decile.csv`): one row per model and decile on validation.

**Importance** (`tables/baseline_permutation_importance.csv`,
`figures/baseline_feature_importance.png`): FICO, `acc_open_past_24mths`, `loan_to_income`
and DTI are the top four in every ML model.

**Comparisons** (`tables/baseline_comparisons.csv`, LightGBM, validation unless noted):

| Comparison | AUC [95%] | Paired ΔAUC vs out-of-time [95%] | Reading |
|---|---|---|---|
| out-of-time (reference) | 0.700 [0.694, 0.705] | — | headline |
| random split, test months excluded (different rows) | 0.715 [0.710, 0.720] | not paired | random split flatters AUC by about 0.015 |
| train from 2013-01 (1,023,279 rows) | 0.700 [0.695, 0.705] | +0.0008 [−0.0006, +0.0022] | **tie**: pre-2013 rows and their structural-missing indicators neither help nor hurt |
| + lender grade, rate, installment, verification, list status | 0.725 [0.720, 0.730] | **+0.025 [+0.022, +0.028]** | LendingClub's own pricing holds information our application features lack |

## Pass conditions
| Condition | Result |
|---|---|
| Same splits and metrics for every model | **Met**: same train rows, same validation and calibration rows, same bootstrap resamples, same metric code |
| Scorecard KS and Gini reported | **Met**: validation KS 0.223 [0.215, 0.234], Gini 0.314; calibration KS 0.237, Gini 0.330 |
| baseline_metrics.csv, IV table, scorecard points table | **Met** |

## Not in this phase
Precision, recall, F1, confusion matrices, approval rate and expected profit need a cut-off,
which Phase 7 sets from the loss economics. They are **not run** here. Accuracy is not
reported (brief: footnote only).

## Decisions made / alternatives rejected
* **Random-split comparison excludes the test months.** A plain random split over all 130
  months would have put test-period labels into the random validation set.
* **One comparison model (LightGBM)**, the best baseline here, to keep compute down. The other
  models were not run through the comparisons.
* **Lender set kept as comparison only.** Its +0.025 AUC is real, but it imports LendingClub's
  model into ours (Phase 1 decision). Phase 8 reports it beside the core.
* **Training window stays the full train split**, because the 2013 sensitivity is a tie.

## What would make this result wrong?
1. **Fixed baseline settings.** The LightGBM–scorecard gap (about 0.04 AUC) could shrink or
   grow with tuning. Phase 6 tunes XGBoost only. The scorecard's binning and IV threshold
   were not tuned either.
2. **Boosted models tie with each other.** Their intervals overlap almost entirely, so no
   ranking among hist GB, LightGBM and CatBoost is supported.
3. **`loan_to_income` is a top-3 feature everywhere,** and it is built from `loan_amnt`, which
   the dictionary says may reflect credit-department reductions (your Phase 4 decision
   kept it). If reductions are common, part of its strength is the lender's judgement. This
   goes in the model card.
4. **Validation is one 8-month window** (2016-08 → 2017-03). The Phase 8 rolling backtests show
   how much AUC moves across windows.

## Open questions
None blocking. **Before Phase 6, please confirm the tuning budget** in `configs/default.yaml`.
It is currently `optuna_trials: 30` with 3 time folds; the brief prefers ≥ 100 trials "if time
allows". On this machine a LightGBM-sized fit takes about 13 s, so 100 trials × 3 folds is
roughly 1–2 hours of CPU.
