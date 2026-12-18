# Gate report — Phase 8: Selection (2026-12-18)

**Status: GATE PASSED by user on 2026-12-18.** No 8A module list given; default applied: run every module the data supports (loss and exposure, time to default, uncertainty and OOD, subgroup reliability); macro and Tier B skipped.

## What was done
* **Selection rule:** `reports/selection_rule.md`, dated 2026-12-18 at the start of Phase 7,
  before any calibrated or backtest result.
  * **Addendum 1** was written before any Phase 8 result. It fixes the backtest windows,
    discloses the tuning overlap, defines "profit" and "family", and sets the order of Step 3.
  * **Addendum 2** is a results record (the constraint cost the brief asks for). It is not a
    rule change.
* **Rolling-origin backtests** (`src/backtest.py`):
  * Five windows (W1–W5). Each refits the preprocessing pipeline and all 8 models' fixed
    settings on every non-test month up to its origin, skips a month, and scores the next six.
  * Scored months run from 2015-02 to 2017-08. **No window reaches the test months**; a test
    checks this on the scored IDs.
  * **The reference window W4 reproduces the Phase 5 and 6 predictions exactly** (largest
    difference 5.6 × 10⁻¹⁷, `tables/backtest_reproduction_check.json`). The backtests
    therefore fit the very models evaluated earlier.
* **The rule applied mechanically** (`src/select_model.py`), with every step written to
  `tables/selection_trace.json`.
* The champion's margin of safety (m = 0.1) is copied into `configs/default.yaml` before the
  test set opens.
* 5 new tests; **66/66 pass**. `make select` rebuilds the phase in about 25 minutes of CPU;
  peak memory 9.9 GB (`resource_log.csv`).

## Evidence
* `reports/model_comparison.csv`: one row per model, with every criterion and gate.
* `reports/backtest_metrics.csv`: window × model, with 95% bootstrap intervals and paired
  ΔAUC against the scorecard.
* `reports/backtest_by_vintage.csv`: 30 issue months × model, with Hanley–McNeil 95%
  intervals.
* `tables/backtest_by_segment.csv`: term and census region.
* `reports/decision_memo.md`: the decision and how the rule reached it.
* `figures/backtest_auc.png`.

| Model | Mean backtest AUC | W5 AUC | Gates | Role |
|---|---|---|---|---|
| xgb_unconstrained | 0.7149 | 0.7086 | pass | Step 2 leader |
| **xgb_monotone** | 0.7110 | 0.7051 | pass | **champion** (Step 3) |
| lightgbm | 0.7104 | 0.7067 | pass | **challenger** |
| hist_gradient_boosting | 0.7093 | 0.7049 | pass | — |
| catboost | 0.7092 | 0.7041 | pass | — |
| random_forest | 0.6960 | 0.6892 | pass | — |
| scorecard | 0.6744 | 0.6664 | pass | **benchmark** |
| decision_tree | 0.6407 | 0.6428 | fails G4 (−0.045 against the scorecard) | — |

**Segments.** The champion's mean AUC by census region is 0.704–0.717 and by term 0.701
(60-month) to 0.711 (36-month). It is above the scorecard in every segment and every one of
the 30 vintages.

## Pass conditions
| Condition | Result |
|---|---|
| Selection rule dated before results | **Met**, with the disclosed exceptions: Phase 5–6 uncalibrated validation numbers were known (stated in the rule) |
| All models compared, including rolling-origin backtests by vintage and segment | **Met** |
| model_comparison.csv, backtest_by_vintage.csv, decision memo | **Met** |
| The decision follows the rule | **Met**: `selection_trace.json` gives each step, and a test re-derives the leader and checks the champion and challenger roles |
| If the scorecard wins, say so | The scorecard did not win; it is 0.041 AUC behind and stays the benchmark |

## Decisions made / alternatives rejected
* **Champion `xgb_monotone` over the higher-ranked `xgb_unconstrained`**, as the rule
  requires: the 0.0039 backtest AUC gap is under the 0.005 materiality threshold, and the
  profit difference is not significant.
* **LightGBM as challenger**, not the unconstrained XGBoost: the rule wants a different
  family.
* **Decision tree excluded by G4.**

## What would make this result wrong?
1. **The 0.005 threshold was set knowing the −0.0042 constraint cost.** This is disclosed in
   the rule and you kept it at the Phase 7 gate. A threshold of 0.003 would crown the
   unconstrained model.
2. **XGBoost's home-field advantage.** The scored months of W1–W3 overlap the tuning folds,
   and W4's overlap the early-stopping set. On the cleanest window (W5), LightGBM is ahead
   of the champion by 0.0016, inside the noise. The top five boosted models are a statistical
   tie; the rule picks among near-equals.
3. **Backtest AUCs are raw scores.** Platt calibration cannot change them, but each window's
   calibration was not re-fitted, so the backtests say nothing about calibration drift. That
   evidence is Phase 7's (one period) and Phase 9's.
4. **G5 is a regional screen, not a fairness audit.** The data hold no protected attributes.
5. **Business value uses the assumed 4% margin.**

## Next (your choice at this gate)
The brief's order is **Phase 8A** (loss, timing and reliability modules), then **Phase 9**
(the single test opening). From `reports/extension_plan.csv`, these could run in 8A:
* loan-level LGD and EAD (partial: recoveries exist)
* survival / time-to-default
* out-of-distribution flags (needed by the margin-of-safety rule)
* subgroup reliability

Tier B alternative data is skipped (none in the dataset). Macro context is partial: it
needs an external series (for example, US unemployment by month) that you would choose and
approve downloading. You can trim the 8A list to save run time.
