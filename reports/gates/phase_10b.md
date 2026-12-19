# Gate report — Phase 10B: React app and release (2026-12-19)

**Status: GATE PASSED by user on 2026-12-19** ("Get passed", read as "Gate passed"). Recommended defaults accepted: (1) `make reproduce` accepted as not run end to end (run later if the evidence is needed); (2) LendingClub extraction date accepted as "unknown"; (3) UI stubs accepted as test fixtures, not data records; (4) German Credit CI, per-applicant counterfactual panel and slim serving image accepted as out of scope. This was the last gate. Per the brief, the project is "done" only
after you accept the misses listed in `reports/definition_of_done.md`.

## What was built
| Item | Files | Evidence |
|---|---|---|
| React + TypeScript + Vite app | `frontend/` (Recharts, react-router; types generated from `api/openapi.json` by `npm run gen:types`) | `tsc --noEmit` clean; production build |
| Applicant assessment | `features/assess/` | Field validation mirrors the API (types, limits, categories, month format); the API's 422 errors map back onto fields. The result shows PD, score, band, decision, affordability, reasons, referral details, regulatory outputs, expected loss and every warning (Tier B, stale or unassessed bureau data, uncalibrated stratum, outside the training population) |
| Referral queue | `features/referrals/` | Open and resolved lists with reason, queue and due date; detail with the append-only log; the resolve form sends decision, rationale and reviewer ID; the override flag comes from the API |
| Analyst dashboard | `features/dashboard/` (13 pages) | Overview, Dataset, EDA, Performance (ROC, PR, confusion), Comparison (intervals, paired differences, backtests), Calibration (overall and by stratum), Feature importance and SHAP, Individual (waterfall, what-if), Batch, Policy simulator (slider calls `/policy/simulate`), Stability and fairness, Portfolio and scenarios (Hypothetical badge and style), Monitoring |
| Plot-ready reports | `src/dashboard_data.py` → `reports/dashboard/` | Built from the frozen test predictions, logged as an analysis in `test_access_log.csv`; the validator recomputes them independently (5 new checks, **79/79 match**) |
| API additions | `api/` | 503 when the model is not loaded; response models on every route; `cutoff_pd` grid for the simulator; whitelisted aggregate reports (path-traversal tested); model-info carries data as-of, Tier B availability and monitoring thresholds |
| Containers | `api/Dockerfile`, `frontend/Dockerfile`, `frontend/nginx.conf`, `docker-compose.yml`, `.dockerignore` | Multi-stage builds; base images pinned by tag and digest; non-root users (10001 / 101); read-only root filesystem; health checks; bundle mounted read-only by version; web port bound to 127.0.0.1 |
| Make targets | `make up / down / test / e2e / frontend-setup / types / dashboard` | `make reproduce` now also runs the dashboard step |
| Documents | `README.md` (stack section), `docs/one_pager.md`, `docs/interview_notes.md` (rendered from reports; `tests/test_docs.py` covers all six), `reports/definition_of_done.md` | Hand-typed figures fail the docs test |

## Gate evidence
| Required | Result |
|---|---|
| frontend app | `frontend/`; screenshots were checked during development (not committed: the assessment page shows a real row's inputs) |
| docker-compose.yml | `make up`: both containers healthy in 12 s (the cold image build took 324 s) |
| Vitest results | **50 passed** (`reports/frontend_test_log.txt`): validation messages, loading skeleton, 400/422/503/500 and unreachable-API banners, Tier B notice and warning, Hypothetical badge, unavailable-view explanation, resolve-form validation, no browser storage, and a static guard against official arithmetic (checked to catch 7 of 7 planted patterns) |
| Playwright results | **6 passed** against the Compose stack (`reports/e2e_log.txt`): golden consistency, referral workflow with 403 for an analyst and resolution by the committee, validation and 401 banner, all dashboard pages free of error banners, policy simulator, explain and what-if |
| API-versus-screen consistency | **Met:** on all 20 golden records, the PD, score, decision, band and affordability on screen equal the API's; the served PD equals the offline Phase 7 PD (< 1e-6); all three decisions occur |
| definition_of_done.md | Written: 11 rows met (2 with explained misses), 2 rows need your decision (8, 9) |
| pytest | **105 passed** (`reports/test_log.txt`) |

## Pass conditions
| Condition | Result |
|---|---|
| `docker compose up` works from a fresh clone | **Met (simulated clone, warm caches)**: `reports/fresh_clone_check_10b.md`. Repeat with a real `git clone` after committing |
| Every number on screen comes from an API response or a saved report | **Met by design and test:** pages read `/reports/*` (aggregate whitelist) or API responses. Recall, precision and threshold lines were moved into files or the API during the build. Exceptions are display choices only: chart axis ranges, and EDA hiding months with under 500 loans |
| React computes no PD, score, band or decision | **Met**: static guard test plus the end-to-end consistency test. The waterfall stacks the API's SHAP values for drawing only |
| Every Definition of Done row met or explained | **Explained**; rows 8 and 9 need your acceptance |

## Container facts (measured)
* **Images:** API 3.93 GB (the full pinned requirements), web 91 MB.
* **Memory after the e2e run:** API 217 MiB, web 11 MiB (`reports/stack_resources.txt`).
* **Container log after the e2e run:** 345 lines, keys limited to `request_id`, `endpoint`,
  `status`, `latency_ms`, `model_version`, `decision`, `band` and `event`; no input values or
  reviewer text.

## Corrections made during this phase
* **Golden records:** 8 → 20, as the brief asks, stratified so approve, refer and decline all
  occur. They are real calibration-split rows, never test rows.
* **API:** a missing bundle used to crash startup; now the API answers 503 (new test).
* **Config source:** `/model-info` read the bundle's frozen config for the monitoring
  thresholds; it now reads the live config. I caught this while running the app; the API tests
  were rerun.
* **Rounding:** earlier gate text said the policy approves 51.4%. The saved value is 0.51348,
  which renders as 51.3%. The rendered documents use the file value.

## What would make this result wrong?
1. **The fresh-clone runs used warm build and package caches.** The cold build was measured
   separately (324 s), but a real `git clone` on a clean machine has not been run.
2. **The component tests use UI stubs,** not real responses. Real-data agreement rests on the
   e2e test, which needs local `data/` and skips in a clone.
3. **The static guard catches common patterns,** not every possible computation. A reviewer
   should still read `frontend/src`.
4. **The API image carries the training libraries.** Any vulnerability in those packages is in
   the serving image too.

## Decisions for you
1. **`make reproduce` (DoD row 8):** run it end to end overnight (hours of CPU; the Mac will be warm),
   or accept it as not run? *My recommendation: accept now, and run it later if you need the
   evidence.*
2. **LendingClub extraction date (DoD row 9):** accept as "unknown"? *Recommended: yes* (no source
   documents it).
3. **UI stubs in the component tests:** accept them as test fixtures, not data records?
   *Recommended: yes.*
4. **Not done** (listed in `definition_of_done.md`): the German Credit CI, a per-applicant
   counterfactual panel, a slim serving image. Accept as out of scope, or ask for any of them.

The stack is still running at http://127.0.0.1:8080 (`make down` stops it).
