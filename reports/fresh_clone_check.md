# Fresh-clone check (Phase 10, 2026-12-19)

**Simulated clone:** this run was done before the Phase 10 files were committed. The folder was
built by copying exactly the files git would hold (tracked files plus untracked files that are not
ignored) into an empty directory. So it has no `data/`, no `.venv` and no locally trained
`models/*.joblib`; it does have the serving bundles in `models/bundles/` (23 MB in total).

| Step | Command | Result |
|---|---|---|
| Environment | `uv venv --python 3.12 && uv pip sync requirements.txt` | 50 s |
| Credentials | `cp .env.example .env` | — |
| Start API | `make api` | `/health` answered about 37 s after launch (first-import compilation in a new environment) |
| Score | `POST /predict` with a real calibration-split row (read from the original working copy; not part of the clone) | v1.0.0, PD equal to the Phase 7 value (golden check), decision `refer`, `near_cutoff` |
| Referral queue | `GET /referrals` with the analyst key | 1 open referral |
| Log | `logs/api.log` | only request_id, endpoint, status, latency, model version, decision and band |
| Tests | `pytest -q` | **79 passed, 23 skipped** (skips: `needs_data` tests and golden-record API tests, each with a stated reason), 7 s |

**Total: well under ten minutes from an empty folder to a scoring API.**

**Limit:** in a clone without data, the golden-record API tests (contract details, canary with real
rows, referral workflow) skip. They pass in the full environment (102/102). Making them run in a
clone needs a small committed fixture of real rows, which is a user decision.
