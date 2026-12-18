# Gate report — Phase 9: Final test and explanation (IN PROGRESS, 2026-12-18)

**Status: not complete; no gate requested yet.**

## Done
- Phase 9 settings fixed in `configs/default.yaml` → `phase9` before the opening.
- Dry run on the calibration split (`src/final_test.py --dry-run`). The frozen models reproduce
  Phase 7 exactly (max |diff| 5.6e-17).
- **Test set opened once** and logged (`reports/test_open_log.json`, `reports/test_access_log.csv`):
  226,512 loans and 8,479 defaults (3.74%), with all 8 models saved to
  `data/processed/test_predictions.parquet`.
  - Champion `xgb_monotone`: AUC 0.702 [0.696, 0.707], KS 0.295, mean PD 3.92% against 3.74%
    observed. **Calibration slope 0.887 [0.858, 0.912]: below the 0.9 target**, with no
    recalibration on test.
  - Against LightGBM and hist GB: a tie (intervals span 0). Beats the scorecard by +0.039
    [0.035, 0.043]. The unconstrained setting is +0.004 above the champion (constraint cost,
    as in Phase 6).
  - Champion policy (m = 0.1): approve 52.3%, refer 10.9%, decline 36.8%. Approved loans
    default at 1.97%.
  - Evidence: `reports/final_test.json`, `reports/final_test_metrics.csv` and
    `reports/final_test_{comparisons,policy,bands,segments}.csv`.
- SHAP and reason codes (`src/explain.py`, `configs/reason_codes.yaml`):
  - SHAP: `reports/shap_importance.csv`, figures `shap_*.png`, direction check in
    `tables/shap_direction_check.csv`.
  - Five unconstrained features go against the expected direction; investigated on train
    (conditional effects or data disagreeing with the prior). Because of them, **23.4% of
    declined/referred applicants carry a counter-intuitive reason**. These are flagged
    `analyst_review_reason_direction`, not hidden.
  - Every feature that reaches the output has wording; reason codes are in
    `reports/reason_codes.csv`.

## Still to do
- Fairness audit: no protected attributes; region and income groups against the stated
  tolerance; proxy test for region.
- Stress tests on 1,000 applicants.
- Counterfactuals and `counterfactual_constraints.md`.
- On test: OOD flags, PD interval coverage, survival comparison at 12 months.
- Transfer and target comparison against the Zenodo target (description only).
- Gate report, tests and a Makefile target.
- **Open question for the user:** LGD, EAD and realised-loss targets for test loans were not
  saved at the opening. Allow one logged supplementary read of those outcome columns? (No model
  or setting can change.) Otherwise loss on test is reported as not run.
