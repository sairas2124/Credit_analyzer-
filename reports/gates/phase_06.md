# Gate report — Phase 6: XGBoost (2026-12-18)

**Status: GATE PASSED by user on 2026-12-18.** Open questions unanswered; defaults applied: selection rule written at the start of Phase 7, both constraint settings carried forward.

## What was done
* **Tuning rule fixed in `configs/default.yaml` before any trial ran** (`src/tune_xgb.py`):
  * Optuna with the TPE sampler and a median pruner.
  * Objective: mean AUC over **3 expanding-window time folds inside the train split**
    (`tables/xgb_cv_folds.csv`):

    | Fold | Trains on | Validates on | Validation loans | Defaults |
    |---|---|---|---|---|
    | 1 | 2007-06 → 2015-03 | 2015-05 → 2015-09 | 170,887 | 5,652 |
    | 2 | 2007-06 → 2015-08 | 2015-10 → 2016-01 | 162,870 | 5,833 |
    | 3 | 2007-06 → 2015-12 | 2016-02 → 2016-06 | 199,375 | 7,997 |

  * One gap month between each fold's training and validation months. The pipeline is
    refitted on each fold's training rows.
  * Early stopping on log loss (50 rounds, at most 2,000 trees). Ties (mean AUC within 0.0005)
    go to the lower log loss.
  * The brief's search ranges, including `scale_pos_weight` ∈ {1, √(neg/pos)}.
  * Monotone constraints from the Phase 4 sign table. The constrained and unconstrained
    settings were tuned separately, with the same budget each.
* **Run 1: 100 trials per setting** (monotone 83 complete / 17 pruned; unconstrained 82 / 18;
  about 2.3 h). Several best parameters sat at a range edge, which fails the gate, so the run
  is archived in `tables/phase6_run1/`.
* **Run 2: bounds widened, 100 trials per setting**, starting from each setting's 5 best run-1
  trials. Changes: `max_depth` ≤ 12, `learning_rate` ≥ 0.005, `reg_alpha` ≤ 100,
  `reg_lambda` ≤ 500, `max_bin` adds 16 and 32. The 2,000-tree cap was kept because the brief
  fixes it. About 1.1 h.
* **Final fits:** each setting's best parameters were refitted on the whole train split
  (1,116,432 loans), early-stopping on validation, with **three seeds** (42, 7, 2024).
  XGBoost's default settings were fitted the same way.
* **Paired bootstrap comparisons on validation** (264,749 loans, 10,129 defaults; 1,000
  resamples; the same resamples as Phase 5).
* **Calibration and test were not loaded.** A test checks this; `test_access_log.csv` has no
  rows after Phase 2.
* 6 new tests (`tests/test_tune_xgb.py`); **51/51 pass**. `make tune` rebuilds the phase.

## Evidence
**Best parameters** (`tables/xgb_best_params.json`; bounds in `tables/xgb_bound_check.csv`).
Run 2 kept the run-1 winners:

| | Monotone (trial 1) | Unconstrained (trial 0) |
|---|---|---|
| max_depth | 8 | 7 |
| learning_rate | 0.0134 | 0.0103 |
| subsample / colsample_bytree | 0.594 / 0.931 | 0.641 / 0.832 |
| min_child_weight | 46.7 | 77.8 |
| gamma | 2.00 | 1.94 |
| reg_alpha / reg_lambda | 9.70 / 48.7 | 5.99 / 0.031 |
| scale_pos_weight | 1 (no weighting) | 1 (no weighting) |
| max_bin | 64 | 64 |
| Mean CV AUC / log loss | 0.7216 / 0.1453 | 0.7247 / 0.1449 |
| Trees in final fit (seed 42) | 1,607 | 1,980 |

**No best parameter is at a bound in run 2.** Range positions run from 0.10 to 0.95.

**Do the widened ranges help?** Fold-1 AUC by region, compared with the chosen trial
(`tables/xgb_widened_region_check.txt`):
* Monotone: no widened region does better, by −0.0004 to −0.0018.
* Unconstrained: the best is `reg_alpha` > 10 at +0.0005, inside the 0.0005 tie margin.
* 16–32 bins were tried only 2–3 times and lost by 0.002–0.003.

**Validation metrics** (`reports/xgb_metrics.csv`, 95% intervals):

| Model | AUC | KS | Log loss | Brier | ECE | Mean PD (observed 3.83%) |
|---|---|---|---|---|---|---|
| XGBoost default settings | 0.687 [0.682, 0.692] | 0.268 | 0.1551 | 0.0362 | 0.0075 | 3.07% |
| **XGBoost monotone** | **0.698 [0.693, 0.703]** | 0.283 | 0.1540 | 0.0361 | 0.0081 | 3.01% |
| **XGBoost unconstrained** | **0.703 [0.698, 0.708]** | 0.293 | 0.1534 | 0.0360 | 0.0077 | 3.05% |
| Phase 5 LightGBM | 0.700 [0.694, 0.705] | 0.284 | 0.1536 | 0.0361 | 0.0073 | 3.10% |
| Phase 5 scorecard | 0.657 [0.652, 0.663] | 0.223 | 0.1574 | 0.0364 | 0.0070 | 3.13% |

**Paired differences** (`tables/xgb_paired_comparisons.csv`, same rows and resamples):

| Comparison | ΔAUC [95%] | ΔLog loss [95%] |
|---|---|---|
| Monotone − default | **+0.0114 [+0.0091, +0.0137]** | −0.0011 [−0.0014, −0.0008] |
| Unconstrained − default | **+0.0157 [+0.0135, +0.0179]** | −0.0017 [−0.0019, −0.0014] |
| Monotone − unconstrained (**cost of constraints**) | **−0.0042 [−0.0055, −0.0031]** | +0.0006 [+0.0005, +0.0007] |
| Monotone − LightGBM | −0.0012 [−0.0028, +0.0004] (tie) | +0.0004 |
| Unconstrained − LightGBM | +0.0031 [+0.0019, +0.0044] | −0.0002 |
| Monotone − scorecard | +0.0413 [+0.0376, +0.0446] | −0.0034 |
| Unconstrained − scorecard | +0.0455 [+0.0416, +0.0492] | −0.0040 |

**Seed variance** (`tables/xgb_seed_variance.csv`, `_summary.csv`): validation AUC across the
three seeds is 0.6984–0.6992 (monotone, SD 0.0004) and 0.7023–0.7027 (unconstrained, SD
0.0002). The seed effect is roughly 10× smaller than the constraint cost.

**Search history:** `figures/xgb_optuna_history.png`; all 400 trials across both runs are in
`optuna_trials.csv` and `tables/phase6_run1/optuna_trials.csv`.

## Pass conditions
| Condition | Result |
|---|---|
| Best parameters not at a search bound (or the bound widened) | **Met in run 2**, after widening every bound that bound in run 1. Caveat below (pruning) |
| Gain over default shown with a bootstrap interval | **Met**: +0.011 [0.009, 0.014] monotone; +0.016 [0.014, 0.018] unconstrained |
| Calibration and test sets untouched | **Met**: neither split is loaded (enforced by a test); no new test-access rows |
| optuna_trials.csv, best parameters, seed-variance table | **Met** |

## Decisions made / alternatives rejected
* **Both constraint settings go forward to Phase 7.** Phase 6 does not select. The
  constraint cost (−0.004 AUC) goes into `selection_rule.md` as the brief requires.
* **Class weighting was offered to the search and rejected.** Both best trials use
  `scale_pos_weight = 1`, so the PDs are not distorted by weights. They are still too low
  (3.0% against 3.83%) because of the drift found in Phase 2, which Phase 7 calibrates.
* **Folds sit inside train, not on validation**, so the validation split judges the tuned
  model without having steered the search.

## What would make this result wrong?
1. **Run 2 explored the widened ranges mostly on one fold.** The 5 warm-start trials set a
   high median, so the pruner stopped 92–94 of 100 new trials after fold 1. The conclusion
   "widening does not help" rests on fold-1 AUC (2015-05 → 2015-09), and 16–32 bins were
   sampled only 2–3 times. A run without warm start, or with fewer pruned trials, could find
   a slightly better region. The size of the effect seen so far (≤ 0.0005) suggests little
   is left.
2. **Validation AUCs are slightly optimistic for every XGBoost fit**, default included:
   early stopping chose the tree count on validation, as the brief specifies. Paired
   differences between XGBoost fits are fair. Comparisons with Phase 5 models (which used no
   early stopping) favour XGBoost a little. The Phase 8 backtests and the Phase 9 test set
   are the clean measures.
3. **The 2,000-tree cap nearly binds for the unconstrained model:** 1,980 and 1,991 trees for
   two seeds. More trees could add a small gain; the brief fixes the cap.
4. **A flat optimum.** The top 10 trials per setting are within 0.0004 CV AUC of each other,
   about the size of the seed spread. The exact parameter values are not meaningful; only the
   region is.
5. **Validation is one window** (2016-08 → 2017-03). The constraint cost and the gap to
   LightGBM may differ in other periods (Phase 8 backtests).

## Open questions for you
1. **When to write `selection_rule.md`.** The brief wants it dated before comparison results
   exist. Phases 5–6 already produced uncalibrated validation results; you have seen them, so
   the rule cannot be fully blind. **Recommendation:**
   * Write and date the rule at the **start of Phase 7**, before any calibration, backtest or
     business-value result exists.
   * State openly that the Phase 5–6 validation numbers were known.
   * Weight it toward evidence not yet seen: backtests by vintage, calibration and stability.
2. **Constraints.** Both settings are carried forward, and the rule decides. If you already
   prefer the constrained model for explainability (it guarantees, for example, that a
   higher DTI never lowers the PD), the rule can say so up front; that would accept the
   0.004 AUC cost.
