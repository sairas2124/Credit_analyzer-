PYTHON ?= python3.12

.PHONY: setup smoke reproduce

setup:
	$(PYTHON) -m venv .venv
	.venv/bin/pip install --upgrade pip
	.venv/bin/pip install -r requirements.txt

smoke:
	.venv/bin/python -c "import xgboost, lightgbm, catboost, shap, optuna; print('imports ok')"

# Placeholder: filled in as phases land. Must rebuild every report from raw data.
reproduce:
	@echo "reproduce: no pipeline steps yet (Phase 0 not started)"
