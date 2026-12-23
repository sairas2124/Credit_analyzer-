PYTHON ?= python3.12

.PHONY: setup smoke data target splits eda features baselines tune calibrate select phase8a phase9 phase9a bundle api openapi monitor rollback report validate test frontend-setup types up down e2e dashboard reproduce kista-setup kista-migrate kista-auth kista-api kista-grant kista-example kista-test

PY := .venv/bin/python

# Phase 0: fetch (skipped if present), verify, hash, convert, profile, document
data:
	$(PY) -m src.data_loader download zenodo_lc_granting
	$(PY) -m src.data_loader download hf_lc_accepted
	$(PY) -m src.data_loader convert zenodo_lc_granting
	$(PY) -m src.data_loader convert hf_lc_accepted
	$(PY) -m src.source_pages
	$(PY) -m src.profile_sources
	$(PY) -m src.schema_table
	$(PY) -m src.provenance

setup:
	$(PYTHON) -m venv .venv
	.venv/bin/pip install --upgrade pip
	.venv/bin/pip install -r requirements.txt

smoke:
	.venv/bin/python -c "import xgboost, lightgbm, catboost, shap, optuna; print('imports ok')"

# Placeholder: filled in as phases land. Must rebuild every report from raw data.
# Phase 1: target, leakage scan, availability decisions (order matters)
target:
	$(PY) -m src.target
	$(PY) -m src.leakage
	$(PY) -m src.availability

# Phase 2: chronological + random splits, feature stability
splits:
	$(PY) -m src.splits
	$(PY) -m src.stability

# Phase 3: exploratory analysis, training rows only
eda:
	$(PY) -m src.eda

# Phase 4: preprocessing pipelines (train-fitted), sign check, catalog, affordability evidence
features:
	$(PY) -m src.preprocessing
	$(PY) -m src.feature_catalog
	$(PY) -m src.affordability

# Phase 5: baseline models, metrics with bootstrap intervals, comparisons
baselines:
	$(PY) -m src.baselines

# Phase 6: XGBoost tuning on time folds, three seeds, paired comparisons
tune:
	$(PY) -m src.tune_xgb

# Phase 7: calibration (fit on calibration split), bands, cut-off, margin of safety
calibrate:
	$(PY) -m src.calibrate
	$(PY) -m src.cutoff

# Phase 8: rolling-origin backtests, then the dated selection rule
select:
	$(PY) -m src.backtest
	$(PY) -m src.select_model

# Phase 8A: loss and exposure, reliability and OOD flags, time to default
phase8a:
	$(PY) -m src.loss
	$(PY) -m src.reliability
	$(PY) -m src.survival

# Phase 9: the test set was opened once; --reproduce only re-checks the saved predictions
phase9:
	$(PY) -m src.final_test --reproduce
	$(PY) -m src.explain
	$(PY) -m src.audit

# Phase 9A: portfolio, scenarios, policy on test (saved predictions), then the independent validator
phase9a:
	$(PY) -m src.portfolio
	$(PY) -m validation.validate

# Phase 10: serving bundle, API, monitoring, rollback, documents
bundle:
	$(PY) -m src.bundle

api:
	set -a; [ -f .env ] && . ./.env; set +a; $(PY) -m uvicorn api.main:app --host 127.0.0.1 --port 8000 --no-access-log

openapi:
	CREDIT_API_NO_AUTOLOAD=1 $(PY) -c "import json; from api.main import create_app; json.dump(create_app().openapi(), open('api/openapi.json','w'), indent=1)"

monitor:
	$(PY) -m src.monitor

rollback:
	@test -n "$(VERSION)" || (echo "usage: make rollback VERSION=v1.0.0" && exit 1)
	$(PY) -m src.rollback --version $(VERSION)

dashboard:
	$(PY) -m src.dashboard_data

report:
	$(PY) -m src.render_docs

validate:
	$(PY) -m validation.validate

test:
	$(PY) -m pytest -q | tee reports/test_log.txt
	@if [ -d frontend/node_modules ]; then cd frontend && npx vitest run | tee ../reports/frontend_test_log.txt; else echo "frontend tests skipped: run make frontend-setup"; fi

# Phase 10B: the React app and the Docker Compose stack
frontend-setup:
	cd frontend && npm ci --no-audit --no-fund

types:
	cd frontend && npm run gen:types

up:
	docker compose up -d --build --wait
	@echo "app: http://127.0.0.1:$${WEB_PORT:-8080}  (API behind /api)"

down:
	docker compose down

e2e:
	cd frontend && npx playwright install chromium && npx playwright test 2>&1 | tee ../reports/e2e_log.txt

reproduce: data target splits eda features baselines tune calibrate select phase8a phase9 phase9a bundle monitor dashboard report validate test
	@echo "reproduce: Phases 0-10 rebuilt (API: make api)"

# ---- KistaSathi (Nepal rules-based analyzer; docs/nepal/PLAN.md). Separate from the US model. ----
KISTA_ENV = . kista/env.sh;

kista-setup:
	.venv/bin/uv pip install --python $(PY) -r requirements-nepal.txt
	cd auth-server && npm ci --no-audit --no-fund

kista-migrate:
	$(KISTA_ENV) $(PY) -m kista.db && cd auth-server && node migrate.js

kista-auth:
	$(KISTA_ENV) cd auth-server && node server.js

kista-api:
	$(KISTA_ENV) $(PY) -m uvicorn kista.app:app --host 127.0.0.1 --port 8100 --no-access-log

kista-grant:
	@test -n "$(USER_ID)" -a -n "$(ROLE)" || (echo 'usage: make kista-grant USER_ID=... ROLE=manager NAME="..."' && exit 1)
	$(KISTA_ENV) $(PY) -m kista.admin grant "$(USER_ID)" "$(ROLE)" "$(NAME)"

kista-example:
	$(KISTA_ENV) $(PY) -m kista.example_data

kista-test:
	mkdir -p reports/nepal
	KISTA_NO_AUTOLOAD=1 $(PY) -m pytest -q tests/nepal | tee reports/nepal/test_log.txt
