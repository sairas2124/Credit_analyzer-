# DECISIONS.md

| Date | Decision | Reason |
|---|---|---|
| 2026-12-17 | Swapped config split shares to validation 0.15 / calibration 0.10 | Brief specifies train/validation/calibration-and-threshold/test = 60/15/10/15; scaffold had them reversed |
| 2026-12-17 | Reset `calibration_min_defaults_per_stratum` to null | Brief sets it in Phase 7 with a reason |
| 2026-12-17 | Removed stray tracked file `-` | Accidental `uv pip compile -o -` output without platform pin (it included `nvidia-nccl-cu13`) |
| 2026-12-17 | Added `openpyxl` to requirements | Needed to read LendingClub's data dictionary for the schema table; only `openpyxl` and `et-xmlfile` were added to the pins |
| 2026-12-17 | CSV → Parquet with DuckDB, `sample_size=-1` | Streams the 1.7 GB file (peak 6.2 GB RSS) and infers types from all rows, so late-filled columns are not mistyped |
| 2026-12-17 | **User decision:** HF full LendingClub file as primary, Zenodo as reference | Only the full file supports a 12-month outcome, cohort trimming, and the LGD/EAD/survival modules; Zenodo has the clearer license |
| 2026-12-17 | **User decision:** accept non-commercial research/education use with LendingClub's terms unverified | Recorded in `reports/data_governance.json` as an open legal risk |
| 2026-12-17 | Provenance uses an order-independent Parquet `content_hash` | DuckDB's parallel writer produced different file bytes for identical rows across runs |
| 2026-12-17 | Target: 90+ DPD or charge-off within 12 months of issue; default month = last payment + 4 months | No delinquency/charge-off date in the file; 90-DPD convention; sensitivity at lag 1/4/6 reported, not used to choose |
| 2026-12-17 | Observation window 2007-06 to 2018-03; snapshot 2019-03 | Every loan has a full 12-month horizon before the snapshot; snapshot read from servicing dates |
| 2026-12-17 | Keep `Current` loans observed ≥12 months as non-defaults; drop immature loans | Dropping them would recreate the Phase 0 resolved-only vintage bias |
| 2026-12-17 | Exclude "Does not meet the credit policy" loans (2,749) | Different underwriting policy, 2007–2010 only |
| 2026-12-17 | Lifetime PD = 1.85 × constant-hazard extension (assumption_based) | Plain constant hazard under-states lifetime default on matured cohorts by up to 1.84× |
| 2026-12-17 | Lender grade, sub-grade, rate, installment, verification, list status → separate comparison set only | They carry LendingClub's own risk model; installment is a function of the rate |
| 2026-12-17 | addr_state for audit and calibration strata only; zip, emp_title, title, desc excluded | Geographic and free-text proxy rule |
| 2026-12-17 | Leakage scan only on loans issued ≤ 2015-12 | Keeps validation and test rows unread before Phase 2 fixes the splits |
| 2026-12-17 | Split boundaries = month with cumulative share nearest 0.60/0.75/0.85; one gap month after each | Rule stated before dates; whole months avoid overlap |
| 2026-12-17 | Accept test share 12.1% instead of 15% | Gap months take 5.6%; no month is split |
| 2026-12-17 | PSI reported both with and without the missing bin | Floored-epsilon PSI makes a vanishing missing bin look like a large shift |
| 2026-12-17 | Log every pre-Phase-9 test-set aggregate access in reports/test_access_log.csv | Transparency about counts and feature PSI the brief requires before Phase 9 |
| 2026-12-17 | Exclude 30 era-limited fields (16 joint/secondary, 14 Dec-2015 bureau) from Tier A core | Observed for <50% of train; missingness encodes the date |
| 2026-12-17 | 2012/2013 bureau block: impute, no missing indicator; 8 structural months-since fields: impute + indicator | Brief: late-filled columns are a process change; structural missing means "no event" |
| 2026-12-17 | Recode mths_since_last_record/delinq == 0 to missing for issue year ≤ 2008 | "No event" sentinel changed from 0 to missing in 2009 |
| 2026-12-17 | Income ≤ 0, DTI < 0 or > 100 → missing; caps at train p0.5/p99.5 | Impossible/sentinel values; brief caps at training percentiles |
| 2026-12-17 | Drop fico_range_high, num_sats, num_rev_tl_bal_gt_0, tot_hi_cred_lim, avg_cur_bal | |Spearman| ≥ 0.928 with a kept partner (eda_redundant_pairs.csv) |
| 2026-12-17 | Tier A PD uses rate-free affordability ratios; affordability output may use installment | installment embeds LendingClub's rate |
| 2026-12-17 | Expected signs written from credit logic, then checked on train; monotone constraint only if both agree with |ρ| ≥ 0.5 | Avoids both invented and data-fitted constraints; 30 core constraints |
| 2026-12-17 | One-hot with min_frequency merging, no target encoding | No high-cardinality categoricals remain |
| 2026-12-17 | Custom transformers live in src/transformers.py | Pickles saved from `python -m` referenced __main__ and failed to load |
| 2026-12-17 | Affordability thresholds 36/43/15 flagged as assumptions | Common conventions, not verified against a rulebook |
| 2026-12-17 | **User decision:** keep `loan_amnt` as an application-time input | No requested-amount column exists; univariate AUC 0.523; model card notes it may reflect credit-department reductions |
| 2026-12-17 | Baselines use fixed settings (no tuning, weights, resampling, early stopping) | Fair, cheap benchmark; tuning is Phase 6 |
| 2026-12-17 | Random-split comparison excludes test months | A plain random split would read test-period labels |
| 2026-12-17 | Keep full train window | Train-from-2013 sensitivity is a tie: ΔAUC +0.0008 [−0.0006, +0.0022] |
| 2026-12-17 | Scorecard LR uses alpha = 1/C | scikit-learn 1.10 deprecates C; identical fit |
| 2026-12-18 | Phase 5 gate passed by user | — |
| 2026-12-18 | Phase 6 tuning rule fixed in config before any trial: 3 expanding-window folds inside train (last 45% of rows, 1-month gap), pipeline refitted per fold, mean fold AUC with ties (≤0.0005) broken by log loss | Brief Phase 6; folds never see validation, calibration or test |
| 2026-12-18 | 100 Optuna trials per constraint setting (monotone, unconstrained) | User gave no number; brief prefers ≥100 if time allows; probe measured ~33–48 s per trial (~2 h total) |
| 2026-12-18 | XGBoost feature names sanitised ('<', '[', ']' replaced) | XGBoost rejects them; column order unchanged |
| 2026-12-18 | Phase 6 run 1 (brief's ranges, 100 trials/setting) archived in reports/tables/phase6_run1/ | Best parameters at bounds: max_bin 64 (both), max_depth 8, reg_alpha and reg_lambda near max (monotone), learning_rate near min (unconstrained) |
| 2026-12-18 | Run 2: widen max_depth→12, learning_rate→0.005, reg_alpha→100, reg_lambda→500, max_bin adds 16 and 32; 100 trials/setting, warm-started from run 1's top 5; tree cap stays 2,000 | Brief gate: "best parameters not at a search bound (or the bound widened)". Widening decided after seeing run-1 results, as the brief allows |
| 2026-12-18 | Run 2 best parameters equal run-1 winners and sit inside every widened range | tables/xgb_bound_check.csv; widened regions no better on fold 1 (tables/xgb_widened_region_check.txt) |
| 2026-12-18 | Search chart redrawn on fold-1 AUC, chosen trial marked by the selection rule | Pruned trials have no 3-fold mean; the first chart mixed the two measures |
| 2026-12-18 | Both monotone and unconstrained XGBoost carried to Phase 7 | Phase 6 does not select; constraint cost −0.0042 [−0.0055, −0.0031] AUC goes to selection_rule.md |
| 2026-12-18 | Phase 6 gate passed by user (open questions unanswered; recommended defaults applied) | — |
| 2026-12-18 | reports/selection_rule.md written and dated before any Phase 7/8 result; known Phase 5–6 validation numbers disclosed in it | Brief: rule dated before results; deciding evidence is backtests, calibration and business value, not yet seen |
| 2026-12-18 | No per-region calibrators; region assessed only | A per-state calibrator makes geography a PD input (CLAUDE.md rule 6); only 3 of 49 states have ≥500 calibration-set defaults |
| 2026-12-18 | Product stratum = loan term (36/60 months) | LendingClub offers one product (unsecured personal loan); term is the only product dimension; both terms hold >1,900 calibration-set defaults |
| 2026-12-18 | calibration_min_defaults_per_stratum = 500 | Same evidence bar as the Phase 2 per-split minimum |
| 2026-12-18 | Calibration: Platt pooled for 7 models, Platt per-term for the decision tree (lowest validation log loss, ties → simpler) | tables/calibration_comparison.csv |
| 2026-12-18 | LGD 0.905 estimated from train-default recoveries (net of collection fees, excl. unpaid interest), replacing the 45% fallback | Brief: estimate LGD where recovery data exist |
| 2026-12-18 | Break-even PD 4.23% with margin 0.04 kept as a flagged ASSUMPTION; sensitivity table saved | Margin cannot be estimated from the data |
| 2026-12-18 | Low/Medium split at the median PD of approved calibration-split applicants; checks on validation | Boundary not fitted on the rows that judge it |
| 2026-12-18 | Margin of safety: severe = PD × 2 (hypothetical), budget = severe expected profit ≥ 0, smallest m on the calibration split | Brief margin-of-safety module; data hold no recession |
| 2026-12-18 | Saved XGBoost models trimmed to their best iteration on load; future saves store only used trees | Phase 6 saved best + 50 rounds; Phase 6 metrics were unaffected |
| 2026-12-18 | Phase 7 gate passed; margin 0.04, severe PD × 2, materiality 0.005 kept | User gave no changes |
| 2026-12-18 | Phase 8 backtest windows W1–W5 fixed in config; selection_rule.md Addendum 1 clarifies measurement, before any Phase 8 result | Rule terms must be pinned down before results can bias them |
| 2026-12-18 | selection_rule.md Addendum 1 items 7–8 (family = algorithm implementation; Step 3 tries simplest first), before results | Rule wording was ambiguous |
| 2026-12-18 | **Champion xgb_monotone, challenger lightgbm, benchmark scorecard**, by the dated rule | Leader xgb_unconstrained replaced in Step 3: backtest gap 0.0039 < 0.005; profit diff not significant (selection_trace.json) |
| 2026-12-18 | Champion margin of safety m = 0.1 copied into config before the test opens | Phase 7 policy definition |
| 2026-12-18 | Phase 8 gate passed; no 8A list given → run every module the data supports; macro and Tier B skipped | Default recorded in phase_08.md |
| 2026-12-18 | statsmodels added to requirements; lifelines and scikit-survival rejected | Both would downgrade pandas 3.1→2.3 (scikit-survival also scikit-learn 1.10→1.9.1), changing earlier results |
| 2026-12-18 | Random survival forest not run | Only Python implementation needs scikit-survival (above); recorded as not run |
| 2026-12-18 | Flat LGD 0.905 kept; EAD model adopted for expected loss | LGD model fails flat baseline on validation; EAD model beats its baseline |
| 2026-12-18 | Classifier stays the 12-month PD; XGBoost-Cox noted as better term structure at 24 months | Selection rule covers the PD only; survival models are not adopted without a dated addendum |
| 2026-12-18 | OOD flag kept as a referral trigger although only weakly informative | Governance use (brief); evidence reported as weak |
| 2026-12-18 | Phase 8A gate passed; no macro series; lifetime PD stays assumption_based | User gave no changes |
| 2026-12-18 | Phase 9 settings fixed in config before the test opening | Every analysis choice is made before test results exist |
| 2026-12-18 | Test set opened once (all 8 frozen models); dry run on calibration split first | CLAUDE.md rule 5; test_open_log.json |
| 2026-12-18 | Counter-intuitive reasons flagged for analyst review, not suppressed | Reasons must be accurate to the model; 23.4% of declined/referred affected |
| 2026-12-19 | No supplementary read of test loss columns; loss on test = not run | User did not approve the read |
| 2026-12-19 | PD interval withdrawn (not published) | Test coverage 0.65 vs nominal 0.95; publish rule requires measured coverage near nominal |
| 2026-12-19 | Missing key inputs must route to refer in the API | Stress: setting income, dti or inquiries missing LOWERS mean PD |
| 2026-12-19 | reason_codes.csv kept out of git | Row-level applicant data |
| 2026-12-19 | Phase 9 gate passed; slope 0.887 accepted as known weakness; no supplementary test read | User defaults |
| 2026-12-19 | Phase 9A settings and scenario_definitions.yaml fixed before 9A results | Scenarios hypothetical, unanchored |
| 2026-12-19 | OOD flag applied as policy rule line 4 (refer) in 9A evaluation | Rule defined in Phase 7; flag available since 8A; m unchanged |
| 2026-12-19 | Default correlation estimated on development data only; assumed grid shown alongside | Estimate from a benign 34-month window is very low (~0.002) |
| 2026-12-19 | validation/validate.py added; imports nothing from src | Brief: development and validation kept apart |
| 2026-12-19 | Phase 9A gate passed; income policy gap accepted (option a), disclosed, legal review flagged | User default |
| 2026-12-19 | fastapi/uvicorn/httpx added (no existing package changed version) | Phase 10 API |
| 2026-12-19 | Serving bundles v1.0.0 (champion) and v0.9.0 (drill only) in models/bundles/, intended to be committed (~23 MB) | API must start from a fresh clone without data/ |
| 2026-12-19 | Missing key inputs route to refer (policy_rule); PD interval not published; OOD -> refer | Phase 9 findings |
| 2026-12-19 | Override = final decision differs from score-only recommendation (approve if PD <= break-even) | Referral rule needs a defined baseline |
| 2026-12-19 | bureau_max_age_days left null: staleness returned as not_assessed | Open governance decision for the user |
| 2026-12-19 | Data-dependent tests skip in a fresh clone (needs_data marker) | data/ is never committed |
| 2026-12-19 | Phase 10 gate passed. Defaults: commit models/bundles; no real-row test fixture (golden-record API tests skip in a clone); bureau staleness stays not_assessed | User gate decision |
| 2026-12-19 | Charts: Recharts (not ECharts) | React-native components, typed props and small API surface; enough for line/bar/scatter/error bars; interactive tooltips, legends, model toggles. ECharts would add a canvas wrapper for no needed feature |
| 2026-12-19 | Dashboard curves pre-computed in Python (src/dashboard_data.py -> reports/dashboard/) | React only plots; ROC/PR points, confusion matrices, reliability bins and the cut-off grid come from the frozen test predictions (logged in test_access_log.csv, no re-scoring) |
| 2026-12-19 | /policy/simulate also serves the saved PD cut-off grid (cutoff_pd) | The slider must call the API; the grid is fixed in configs/default.yaml phase10b before the file was built |
| 2026-12-19 | Golden records: 20 real calibration-split rows, stratified 8/6/6 by Phase 7 PD region (config api.golden_records_strata) | Brief asks 20; random 20 held no referral, which left the referral workflow untested |
| 2026-12-19 | API returns 503 when the bundle cannot load (was a startup crash) | Brief: 503 when the model is not loaded; needed for health checks and UI banners |
| 2026-12-19 | Response models for every route; frontend types generated from api/openapi.json | Brief: the frontend generates its types from openapi.json |
| 2026-12-19 | Frontend component tests use labelled UI stubs (PD 0.5, score 500, "UI stub" text) | Not data records and never in reports; real-data agreement is tested end to end on golden records. Avoids committing real rows (Phase 10 decision) |
| 2026-12-19 | API key entered in the page header, memory only | No browser storage of keys or applicant data (tested) |
| 2026-12-19 | API image installs the full pinned requirements.txt (3.93 GB image) | Shared src/ modules import lightgbm/catboost/optuna; one pinned set matches the pickled bundles. A slimmer serving image needs import refactoring (not done) |
| 2026-12-19 | Base images pinned by tag and digest: python 3.12.13-slim-bookworm, node 24.15.0-alpine3.22, nginx-unprivileged 1.30.6-alpine3.24 | Reproducible builds; the 1.29 nginx tag named first does not exist |
| 2026-12-19 | Containers: non-root (uid 10001 / 101), read-only root filesystem, no-new-privileges, bundle mounted read-only by version, web port bound to 127.0.0.1 | Least privilege on a laptop |
| 2026-12-19 | Phase 10B gate passed with defaults: `make reproduce` accepted as not run end to end | Every stage ran individually at its gate; a full run takes hours of CPU. Run later if the evidence is needed |
| 2026-12-19 | LendingClub extraction date accepted as unknown | No source documents it; snapshot inferred approx. 2019-03 |
| 2026-12-19 | UI stubs accepted as test fixtures, not data records | Labelled, never in reports; real-data agreement tested end to end |
| 2026-12-19 | Out of scope: German Credit CI, per-applicant counterfactual panel, slim serving image | User accepted at the final gate |
