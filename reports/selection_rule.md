# Model selection rule

**Written and dated 2026-12-18, at the start of Phase 7.** At this date no calibrated
result, cut-off result, business-value result or Phase 8 backtest exists for any model.
Changes after this date are made only by a dated addendum at the end of this file, with the
reason.

**What was already known when this was written (disclosed, not hidden):** the uncalibrated
validation metrics from Phases 5 and 6. These are `reports/baseline_metrics.csv`,
`reports/xgb_metrics.csv` and `reports/tables/xgb_paired_comparisons.csv`, including the
constraint cost of −0.0042 AUC [−0.0055, −0.0031] for monotone against unconstrained XGBoost.
To limit tailoring, the deciding evidence below is evidence that does not exist yet: the
Phase 8 backtests, the calibrated validation results and the business value at the cut-off.

## Candidates
Every model from Phases 5 and 6, each calibrated by the Phase 7 rule:
* `scorecard` (the benchmark)
* `decision_tree`
* `random_forest`
* `hist_gradient_boosting`
* `lightgbm`
* `catboost`
* `xgb_monotone`
* `xgb_unconstrained`

## Step 1: gates (a model failing any gate cannot be champion)
| Gate | Measure | Threshold |
|---|---|---|
| G1 Calibration | Calibration slope of the calibrated PD on validation | 0.90–1.10 |
| G2 Calibration level | Calibrated mean PD against the observed default rate on validation | Observed rate inside the 95% bootstrap interval of the mean PD, or absolute gap ≤ 0.25 percentage points |
| G3 Stability | PSI of the calibrated score, train → calibration set | < 0.25 |
| G4 Backtest consistency | AUC in every Phase 8 backtest window | ≥ scorecard AUC in that window − 0.01 |
| G5 Fairness screen | Approval-rate ratio across the four US census regions at the cut-off, on validation. The data hold no protected attributes (`reports/datasheet.md`); region is the only group variable available and is a geographic screen, not a fairness measure | Lowest ÷ highest ≥ 0.80 |

If no model passes every gate, the rule ranks all models and the decision memo names each
failed gate. A model is not called fit for use in that case.

## Step 2: ranking (primary criterion)
The **mean AUC across the Phase 8 rolling-origin backtest windows**. The leader has the
highest mean.

## Step 3: materiality and simplicity
Simplicity order, fixed now:
1. `scorecard`
2. `decision_tree`
3. `xgb_monotone`
4. `xgb_unconstrained`, `lightgbm`, `catboost`, `hist_gradient_boosting`, `random_forest`

A simpler gate-passing model replaces the leader when **both** hold:
* the leader's mean backtest AUC exceeds it by **less than 0.005** (half a Gini point), **or**
  the 95% interval of their paired calibrated-validation ΔAUC includes 0; and
* the simpler model's expected profit at the cut-off on validation is not lower beyond its 95%
  interval.

The 0.005 materiality threshold sits just above the known −0.0042 constraint cost. This is
disclosed above; the user may change the threshold before Phase 7 results exist.

## Step 4: ties
Models of the same simplicity whose mean backtest AUCs are within 0.005 are compared on:
1. higher expected profit per unit of exposure at the cut-off (validation)
2. lower calibrated log loss (validation)
3. the simpler hyperparameter count (fewer trees)

## Champion and challenger
* **Champion:** the winner of Steps 1–4.
* **Challenger:** the best-ranked remaining gate-passing model from a different family. If
  the scorecard wins, the best XGBoost variant is the challenger.
* **The scorecard stays the standing benchmark** whatever wins.

## What this rule does not decide
* The approval cut-off. It comes from the loss economics in `configs/default.yaml` (Phase 7)
  and is the same PD for every model.
* Phase 8A challengers (Tier B, survival, LGD). These are adopted only by a dated addendum.

---
## Addendum 1 — clarifications, 2026-12-18, written before any Phase 8 result existed
These fix how the rule's terms are measured. They do not change any threshold.
1. **Backtest windows** are fixed in `configs/default.yaml` → `backtest`: five
   rolling-origin windows (W1–W5). Each refits the preprocessing pipeline and every model's
   fixed settings on all non-test months up to its origin, skips one month, and scores the
   next six months (W3 has five scored months plus the gap month 2016-07). No window touches
   2017-09 or later.
   * XGBoost uses its Phase 6 parameters with a fixed tree count (1,607 monotone, 1,980
     unconstrained), so there is no early stopping on the scored window.
   * Ranking (AUC) does not depend on the monotone Platt calibrator, so backtests measure raw
     scores. Calibration evidence for G1–G2 comes from Phase 7 (`reports/calibration_metrics.csv`).
2. **Known bias, disclosed:** the scored months of W1–W3 overlap the validation blocks of the
   Phase 6 tuning folds (2015-05 → 2016-06). That gives the two XGBoost models a small
   home-field advantage there. The scored months of W4 (2016-08 → 2017-01) lie inside the
   validation split, where XGBoost's tree count was chosen by early stopping. W5 (2017-03 →
   2017-08) overlaps that only in 2017-03. Its other months are the calibration split, which
   was used only to fit monotone calibrators that do not change AUC. Step 2 uses all five
   windows as the rule says; the decision memo also reports W5 alone as the cleanest check.
3. **"Expected profit at the cut-off"** (Steps 3–4) is measured as **realised** 12-month profit
   per unit of exposure on validation: observed defaults × the configured margin and LGD, at
   the break-even cut-off. "Not lower beyond its 95% interval" means the 95% paired-bootstrap
   interval of (simpler − leader) has an upper end ≥ 0.
4. **G2**: the calibrated mean PD's 95% interval, or the ≤ 0.25 percentage-point gap, from
   `calibration_metrics.csv`.
5. **G3**: PSI with ten bins at train deciles of the calibrated PD. Train scores come from the
   W4 refit, which uses exactly the train split's rows and settings. W4 must reproduce the
   Phase 5 and 6 validation predictions; the code asserts this.
6. **G5**: at the break-even cut-off, on validation, using calibrated PDs.
7. **"Different family"** (challenger) means a different algorithm implementation:
   * logistic scorecard
   * single decision tree
   * random forest
   * scikit-learn histogram GB
   * LightGBM
   * CatBoost
   * XGBoost (both variants form one family)

   Read literally, the rule's own example ("if the scorecard wins, the best XGBoost variant is
   the challenger") implies a boosting library counts as a family. This reading was fixed
   before Phase 8 results.
8. **Step 3 order:** simpler models are tried from the simplest upward. The first one meeting
   both conditions replaces the leader.

---
## Addendum 2 — results record, 2026-12-18, written AFTER Phase 8 results (not a rule change)
**Cost of monotone constraints (brief: state it here).** Monotone minus unconstrained XGBoost:
* mean backtest AUC −0.0039 (0.7110 against 0.7149, `reports/model_comparison.csv`)
* calibrated validation AUC −0.0042 [−0.0055, −0.0031]
* realised profit at the cut-off −0.00015 per unit [−0.00037, +0.00008]
  (`reports/tables/selection_trace.json`)

Under the 0.005 materiality threshold, this cost is not material, so the rule selects the
constrained model.
