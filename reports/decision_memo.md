# Decision memo — Phase 8 model selection (2026-12-18)

**Decision:**
* **Champion: `xgb_monotone`**, XGBoost with monotone constraints.
* **Challenger: `lightgbm`.**
* **Benchmark: `scorecard`.**

The decision applies `reports/selection_rule.md`, written and dated before any Phase 7 or 8
result, mechanically (`src/select_model.py`; each step is in
`reports/tables/selection_trace.json`). It was taken without the test set, which is still
unopened.

## The evidence
**Rolling-origin backtests** (`reports/backtest_metrics.csv`, `reports/backtest_by_vintage.csv`,
`reports/tables/backtest_by_segment.csv`, `reports/figures/backtest_auc.png`). Every model was
refitted in each of five windows, which score 2015-02 → 2017-08. Each window scores
191k–234k loans with 6,444–9,472 defaults, on training sets of 464k–1.35M loans; intervals are
in the files.

| Model | Mean AUC W1–W5 | W5 only (cleanest) | Lowest window AUC − scorecard | Gates |
|---|---|---|---|---|
| xgb_unconstrained | **0.7149** | 0.7086 | +0.035 | all pass |
| **xgb_monotone** | 0.7110 | 0.7051 | +0.032 | all pass |
| lightgbm | 0.7104 | 0.7067 | +0.028 | all pass |
| hist_gradient_boosting | 0.7093 | 0.7049 | +0.029 | all pass |
| catboost | 0.7092 | 0.7041 | +0.030 | all pass |
| random_forest | 0.6960 | 0.6892 | +0.016 | all pass |
| scorecard | 0.6744 | 0.6664 | 0 | all pass |
| decision_tree | 0.6407 | 0.6428 | **−0.045** | **fails G4** |

## Gates (`reports/model_comparison.csv`)

| Gate | Result for all models except the decision tree |
|---|---|
| G1, calibration slope 0.90–1.10 | 0.95–0.99 |
| G2, calibration level | mean PD 3.85–3.93% against 3.83% observed; gap ≤ 0.10 pp |
| G3, score PSI train → calibration < 0.25 | 0.010–0.019 |
| G4, no backtest window more than 0.01 AUC below the scorecard | pass. The decision tree falls 0.045 below it and is excluded |
| G5, regional approval-rate ratio ≥ 0.80 | 0.94–0.96. The South has the lowest approval rate and the Northeast the highest |

## How the rule decided
1. **Step 2:** the leader on mean backtest AUC is `xgb_unconstrained`, at 0.7149.
2. **Step 3:** simpler models were tried from the simplest upward.
   * **Scorecard: does not replace the leader.** It is 0.041 AUC behind, and its realised
     profit is lower by 0.24% of exposure [0.20, 0.28].
   * **`xgb_monotone`: replaces the leader.**
     * It is 0.0039 AUC behind on backtests, under the 0.005 materiality threshold.
     * Its validation ΔAUC is −0.0042 [−0.0055, −0.0031].
     * Its profit is not lower beyond the interval: −0.00015 [−0.00037, +0.00008].
3. **Step 4:** no other model shares its simplicity level, so there is no tie to break.
4. **Challenger:** `lightgbm`, the best-ranked gate-passing model of a different family.
   * It ties with the champion: validation ΔAUC (champion − LightGBM) −0.0012 [−0.0028, +0.0004].
   * Across 30 monthly vintages the champion beats LightGBM in 16 and the scorecard in all 30.

## What the champion buys over the benchmark (validation, calibrated, paired)
* **AUC +0.041 [+0.038, +0.045].**
* **Realised profit at the cut-off +0.22% of exposure [+0.18, +0.26]**, under the *assumed* 4%
  margin.
* **Recall of defaults at 80% approval:** 43.4% against 37.8% (Phase 7).

## Read this before trusting the decision
1. **The decision turns on a threshold set while one number was already known.** The 0.005
   materiality threshold was written knowing the Phase 6 constraint cost (−0.0042). The rule
   discloses this, and you kept 0.005 at the Phase 7 gate. With a threshold of 0.003, the
   unconstrained model would have been champion. Both are good models; the trade is 0.004 AUC
   for a guarantee that, for example, a higher DTI never lowers the PD.
2. **XGBoost had a home-field advantage in W1–W4.** Those scored months overlap its tuning
   folds or its early-stopping set. On the cleanest window (W5), LightGBM (0.7067) edges the
   champion (0.7051), inside the noise. The boosted models are effectively tied.
3. **G5 is a geographic screen, not a fairness audit.** The data hold no protected attributes.
   Phase 9 reports what can and cannot be measured.
4. **Profit uses an assumed margin and simplified one-period economics** (Phase 7 caveats).

## Next
* The champion's margin of safety (m = 0.1) is now in `configs/default.yaml`, before the test
  set opens.
* Phase 8A (loss, timing, reliability) or Phase 9 (the single test opening) follows the gate,
  in the order you choose.
