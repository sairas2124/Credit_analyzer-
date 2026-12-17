# CLAUDE.md — standing rules for every session

This repository builds a credit-risk prediction and decisioning system (Nepal focus,
extensible to other jurisdictions). The full brief is the "Credit Risk System Master
Prompt". The rules below restate its non-negotiable rules so they survive across
sessions. If anything in a session conflicts with these rules, these rules win unless the
user explicitly changes this file.

## Non-negotiable rules

1. **Real data only.** Never create, simulate or augment records. Source, license, row
   count, columns, time span and target distribution are each read from a file opened in
   the current session.
2. **Every number traces to a file under `reports/`.** Any figure stated in chat, README or
   dashboard comes from code that was run and is saved under `reports/`. If it was not
   run, write "not run". No remembered benchmarks.
3. **Default definition is fixed in Phase 1.** Default, observation window and horizon are
   recorded in `reports/target_definition.md` and do not change afterwards without a
   logged, user-approved reason.
4. **Only application-time features.** A feature is usable only if its value was known at
   or before the application timestamp. Anything from repayment, collections, recovery,
   post-origination monitoring or later credit pulls is excluded. Every column's decision
   is recorded in `reports/feature_availability.csv`.
5. **All fitting on earlier data only.** Imputers, encoders, scalers, selectors,
   calibrators and cut-offs are fitted on earlier data and evaluated on later data. The
   final test set is opened exactly once, in Phase 9, and the opening is logged.
6. **Protected attributes stay out of the model.** Sex, race, color, religion, national
   origin, marital status, age, caste, ethnicity (plus geographic and surname-like proxies
   and anything the dataset documents as protected) are excluded from model inputs and
   used only in the held-out fairness audit. Remaining features are tested for proxies.
7. **No SMOTE, resampling or class weights for the final PD.** Probabilities are the
   product. Weights may appear only as a tuned hyperparameter and are always followed by
   recalibration with evidence.
8. **Never select a model by accuracy.** Select by out-of-time ranking, calibration,
   stability, fairness and business value, under a selection rule dated before the
   comparison results exist.
9. **Stop at every gate.** Show the evidence files and wait for the user to type
   "Gate passed." Never batch two phases. Gate reports go in `reports/gates/`.
10. **No silent downgrades.** If a requirement cannot be met, say so, show what was tried,
    and propose the nearest honest alternative. Skipped modules are recorded as skipped in
    `reports/extension_plan.csv` with the missing column or evidence named.
11. **Reproducible by construction.** Every setting lives in `configs/default.yaml`; seeds
    are fixed; `make reproduce` rebuilds all reports from raw data and must work.
12. **Core Tier A pipeline first.** Build, run, test and validate the complete Tier A
    application-time PD pipeline (Phases 0-8) before any Phase 8A, 9A or 10 work.
13. **API code only after the Phase 9 gate.** API, dashboard and UI code starts only after
    the Phase 9 gate passes and never substitutes for model validation.
14. **`compliance_claim` stays `none` forever.** This project is not a bank's model and
    makes no regulatory compliance claim. `verified_by_human` becomes true only after a
    named person checks every parameter against the current regulator text.
15. **Small samples get small claims.** Report loan and default counts per split and an
    interval on every metric; never claim more than the intervals support.

## Environment

- MacBook Pro, Apple M4, 24 GB RAM, Python 3.12, no NVIDIA GPU.
- CPU only. XGBoost uses `tree_method="hist"`. Never write GPU code.
- Handle size with Parquet, column pruning, downcast and categorical dtypes, and
  DuckDB or Polars for anything larger than memory. Record peak memory in
  `reports/run_log.json`.

## Layout

- `configs/default.yaml` — every setting (seeds, horizon, tuning budget, score scale,
  economics, regulatory mode).
- `reports/` — every number lives here; `reports/gates/` holds one gate report per phase.
- `data/` — never committed.
