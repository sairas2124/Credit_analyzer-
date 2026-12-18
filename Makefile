PYTHON ?= python3.12

.PHONY: setup smoke data target splits eda features baselines tune calibrate select phase8a test reproduce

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

test:
	$(PY) -m pytest -q | tee reports/test_log.txt

reproduce: data target splits eda features baselines tune calibrate select phase8a test
	@echo "reproduce: Phases 0-8A rebuilt"
