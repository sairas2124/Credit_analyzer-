# Gate report — Phase 10: Ship (API, governance, documents) (2026-12-19)

**Status: PASSED (user, 2026-12-19: "Get passed", read as "Gate passed"; defaults accepted: bundles committed, no real-row fixture, bureau staleness not_assessed).**

## What was built
| Item | Files | Evidence |
|---|---|---|
| Serving bundles | `src/bundle.py`, `models/bundles/v1.0.0` (champion), `v0.9.0` (drill only), `metadata.json`, `xgboost_model.joblib`, `preprocessing_pipeline.joblib`, `models/model_registry.json` | Self-contained (pipeline, booster, calibrator, schema, reason codes, OOD, EAD model, config snapshot, data hash, versions, metrics). **No applicant rows inside.** The golden check reproduces Phase 7 PDs (max \|diff\| 8.7e-9) |
| Predictor | `src/predict.py` | Policy lines 1–5 live: break-even, near-cutoff, affordability, **OOD → refer**, **missing key input → refer**. PD interval not published |
| FastAPI service | `api/main.py`, `api/routers/`, `api/services/`, `api/schemas.py`, `api/openapi.json` | 14 routes; routers handle HTTP only; Pydantic schema generated from the training schema with `extra="forbid"` and no protected or geographic field |
| Referral workflow | `api/services/referrals.py`, `docs/referral_policy.md` | `GET /referrals`, `GET /referrals/{id}`, `POST /referrals/{id}/resolve`, role-checked. **Append-only** `decision_log`: SQLite triggers abort UPDATE and DELETE; a correction is a new row. Each row records reviewer role, pseudonymous ID, rationale, the model's decision and the override flag |
| Regulatory modes | `src/predict.py` | nepal_nfrs9: pd_12m raw and floored, lifetime PD `assumption_based`, LGD estimated, EAD modelled, SICR `not_assessed`. basel_irb, ifrs9 and cecl are mapped and marked `partial` (no parameters supplied). `compliance_claim: none` everywhere |
| Monitoring | `src/monitor.py`, `docs/monitoring.md`, `reports/monitoring_demo.csv` | Signal table with warning and action levels. The demo on the test months flags a **calibration slope warning from 2018-01** and **High-band over-prediction (action)** → recalibrate (human decision) |
| Governance | `docs/governance.md`, `docs/model_inventory.md`, `docs/change_control_log.csv`, `docs/rollback_plan.md`, `reports/validation_signoff.md` | One-person project stated plainly. Sign-off stays **validation_pending** |
| Rollback | `src/rollback.py`, `make rollback VERSION=…`, `reports/rollback_drill.md` | **Drill PASSED:** v1.0.0 → v0.9.0 → v1.0.0, predictions restored exactly, both switches logged. The bundle hash is checked against the registry before any switch |
| Documents | `README.md`, `MODEL_CARD.md`, `docs/monitoring.md` rendered by `make report` from `docs/templates/`, plus `DATA.md`, `DATASHEET.md`, `.env.example` | Every number comes from `reports/` or the config. `tests/test_docs.py` fails on a hand-typed figure or a stale document |
| Validator pass | `validation/validate.py`, `reports/validation_report.md`, `validation_checks.csv`, `validation_findings.csv` | **74/74 checks match**, including bundle hashes, metadata, drill and sign-off status. 11 findings (2 high, 7 medium, 2 low), each with a reply |

## Gate evidence
| Required | Result |
|---|---|
| Green pytest | **102/102 pass** (`reports/test_log.txt`) |
| API contract tests | `tests/test_api.py`, 14 tests: every route; golden records; SHAP adds up to the model margin; batch per-row errors and the 1,000-row cap; what-if; regulatory modes; roles (401/403/503 when no keys are configured); referral workflow with override and correction |
| Log canary test | Sentinel strings go into every string field, an extra field name, malformed JSON, batch and what-if; sentinel numbers go into every numeric field; an internal error is forced with the sentinel as its message. **The sentinel appears in no log line and no error body.** The 500 response carries only a request ID |
| Rollback drill log | `reports/rollback_drill.md`: PASSED |
| MODEL_CARD.md | rendered from reports |
| Working `make reproduce` | Extended with `bundle monitor report validate`. **Not re-run end to end in this phase** (it takes hours: Phase 6 tuning); every stage was run individually |

## Pass conditions
| Condition | Result |
|---|---|
| API starts from a fresh clone in ten minutes | **Met (simulated clone):** install 50 s, API answering in about 37 s, a real row scored with the golden match (`reports/fresh_clone_check.md`) |
| Passes its contract, fallback and error tests | **Met in the full environment (102/102).** In a clone without `data/`, 79 pass and 23 skip with reasons; the golden-record API tests need real rows (see decision 2) |
| No raw applicant value reaches a log | **Met**: canary test. The log holds request ID, endpoint, status, latency, version, decision and band only; the decision log stores no input values |
| Every README number generated from reports/ | **Met**: render script plus `test_docs.py` |

## Not done in this phase (and why)
* **German Credit CI fixture:** the brief asks CI to run on the 1,000-row German Credit data. Its
  schema doesn't match this model, and downloading it would need your approval. Not done.
* **Docker and Compose:** Phase 10B.
* **docs/one_pager.md and docs/interview_notes.md:** to be written with the final README in 10B.
* **`/reassess`** returns 501: there is no re-scoring data, so SICR cannot be assessed.

## What would make this result wrong?
1. **The fresh-clone check was simulated** by copying the files git would hold. A real
   `git clone` after committing should be repeated.
2. **Bundles are pickles.** They load only with this repo's `src/` code and the pinned library
   versions; the versions are recorded in `metadata.json`.
3. **The API keys in `.env.example` are placeholders.** Any shared deployment must replace them.
   The protected routes refuse requests when no keys are set.
4. **Referral service levels and committee membership are assumptions.** No real committee exists.

## Decisions for you
1. **Commit the serving bundles** (`models/bundles/`, about 23 MB). They are needed for the API to
   start from a clone without data. *Recommended: yes.*
2. **Golden-record fixture:** commit 8 real calibration-split rows (public LendingClub data, CC0 tag)
   as `tests/fixtures/golden_records.json`, so the full API tests also run in a clone? This
   bends "data/ is never committed" (the rows would sit under tests/). *My default: no*, so those
   tests keep skipping in a clone.
3. **Bureau staleness:** set `bureau_max_age_days` (and `stale_share_limit`), or keep staleness
   `not_assessed` for this historical dataset? *Default: keep not_assessed.*
