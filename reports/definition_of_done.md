# Definition of Done (2026-12-19, end of Phase 10B)

The brief says the project is done only when every row is met, **or its miss is explained here
and accepted by the user**. Row 8 is not met and row 9 had one unknown field; **the user accepted both at the
Phase 10B gate on 2026-12-19, so the project is done** under the brief's rule, with those misses on record.

| # | Requirement | Evidence | Status | Detail |
|---|---|---|---|---|
| 1 | Every column decided | `reports/feature_availability.csv` | **Met** | 151 columns, each with an availability and a use decision; no model input fails availability (leakage tests, `reports/leakage_scan.csv`) |
| 2 | Every split counted | `reports/split_summary.csv`, `reports/final_test.json` | **Met** | Loans, defaults and a Wilson interval per split; 95% bootstrap intervals on every headline test metric. Every split holds over 500 defaults, so the pilot rules were not needed |
| 3 | Calibration | `reports/figures/calibration_*`, `reports/calibration_by_stratum.csv`, `reports/dashboard/reliability_test.json` | **Met, miss explained** | Test slope 0.887 [0.858, 0.912] is outside 0.9–1.1. Accepted by you at the Phase 9 gate as a known weakness; monitoring triggers recalibration. Evidence by product (term), region and vintage. The champion uses one pooled Platt calibrator; no stratum's calibrator is reused on another |
| 4 | Reason-code coverage | `reports/tables/reason_code_coverage.json` (row-level `reason_codes.csv` is git-ignored) | **Met** | 100% of declined or referred test applicants have 4 principal raising reasons. Known issue: 23.4% carry at least one contrary-direction reason, flagged for analyst review |
| 5 | Fairness | `reports/fairness_audit.csv`, `reports/policy_fairness.csv` | **Met** | No protected attributes, so fairness is stated as not measurable. Every audit-group gap is reported against the 0.80 heuristic; the income Q1–Q3 gaps are flagged, disclosed and sent for legal review (your Phase 9A decision) |
| 6 | One test opening | `reports/test_access_log.csv`, `reports/test_open_log.json` | **Met** | Exactly one `test_open` entry (also checked by the validator). Later reads use the frozen predictions file and are logged as analyses, not openings |
| 7 | Honest module status | `reports/extension_plan.csv` | **Met** | Every row has a status backed by executed output; skipped and partial rows name the missing column or evidence |
| 8 | Reproducible | `make reproduce` log | **NOT MET; miss accepted by user 2026-12-19 (Phase 10B gate)** | `make reproduce` has **not been run end to end from a fresh clone.** Every stage was run individually: Phases 0–9A each at its gate; bundle, monitor, dashboard, report and validate in Phases 10/10B. The final-test stage re-ran with max \|diff\| 2.2e-16. A full run takes hours (Phase 6 tuning) and needs `make data` first. **Options:** run it (overnight; the Mac will be busy and warm), or accept this miss |
| 9 | Governed data | `reports/data_governance.json` | **Met** (extraction date accepted as unknown by user 2026-12-19) | Every field is filled, or unknown with your decision recorded, except `extraction_date.lendingclub_extract`: no source documents it (the snapshot is inferred at about 2019-03). Accepted as "unknown" by the user at the Phase 10B gate. Bureau staleness: `not_assessed`, your Phase 10 decision, now recorded |
| 10 | Governed model | `docs/model_inventory.md`, `reports/validation_signoff.md`, `docs/change_control_log.csv`, `docs/rollback_plan.md`, `reports/rollback_drill.md` | **Met** | All present; sign-off is `validation_pending` (no self-signing); the rollback drill passed |
| 11 | Governed decisions | `tests/test_api.py`, `frontend/e2e/workflows.spec.ts`, append-only `decision_log` | **Met** | Referral reason, routing and override logging pass in the API tests and end to end through the web app. The canary test finds no raw value in any log or error body; the container log after the e2e run holds only the allowed keys |
| 12 | Application | `docker-compose.yml`, `frontend/`, `reports/e2e_log.txt`, `reports/frontend_test_log.txt`, `reports/fresh_clone_check_10b.md` | **Met** | The stack starts with `make up` (simulated clone); the screen equals the API on all 20 golden records. React computes nothing official (static guard test). Numbers on screen come from API responses or `/reports/*` |
| 13 | Regulatory mode | `configs/default.yaml`, `MODEL_CARD.md`, `/predict` output | **Met** | nepal_nfrs9 outputs are present and labelled partial; `compliance_claim: none` |

## Brief items outside the table that are not done
* **CI on the German Credit fixture: not done.** There is no CI workflow, the fixture's schema
  does not match this model, and downloading it would need your approval. The tests that need no
  data run in a clone; data-dependent tests skip with a reason.
* **Per-applicant counterfactual panel for referred cases: not built in the React app.** The
  single-variable what-if is built (POST /what-if); the counterfactual module's saved summary is
  served as a report, but the API has no per-applicant counterfactual endpoint.
* **Slim serving image: not done.** The API image is 3.93 GB because shared `src/` modules
  import the training libraries.
* **Real (not simulated) `git clone` check:** to repeat after you commit.
