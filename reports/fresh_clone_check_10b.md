# Fresh-clone check: Phase 10B stack (2026-12-19)

**Simulated clone.** Nothing is committed yet, so the folder was built by copying exactly the
files git would hold (tracked files, plus untracked files that are not ignored) into an empty
directory: no `data/`, no `.env`, no `node_modules`, no `.venv`. The commands are the ones in the
README.

| Step | Command | Result | Time |
|---|---|---|---|
| Python environment | `uv venv --python 3.12 && uv pip sync requirements.txt` | done | 1 s (warm cache; 50 s cold in Phase 10) |
| Keys | `cp .env.example .env` | placeholder keys | — |
| Start | `make up` | both containers healthy; app on http://127.0.0.1:8080 | 12 s (Docker build cache warm; the first, cold build of both images took 324 s) |
| Frontend packages | `make frontend-setup` | `npm ci`, 174 packages | 1 s (npm cache warm) |
| Tests | `make test` | **pytest 80 passed, 23 skipped** (they need `data/`); **Vitest 50 passed** | 48 s |
| End to end | `make e2e` | **3 passed, 3 skipped** (the golden-record workflows need `data/processed/golden_records.json`, never committed) | 3 s |
| Stop | `make down` | containers and network removed | — |

**A cold start in a real clone** is the image build (324 s measured), plus the Python install
(about 50 s), plus `npm ci`: within ten minutes on this machine, but measured only with warm caches
here.

**In the full working copy** (with `data/`), all 6 end-to-end tests pass against the stack
(`reports/e2e_log.txt`). They include the screen-versus-API consistency test on all 20 golden
records, which covers approve, refer and decline.
