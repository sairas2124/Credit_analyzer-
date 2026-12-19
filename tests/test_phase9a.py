"""Phase 9A: labels only from saved predictions, hypothetical scenarios, margin fixed before test,
independent validator, correlation arithmetic."""
from __future__ import annotations

import ast
import inspect

import numpy as np
import pandas as pd
import pytest
import yaml
from scipy.stats import norm

from src import portfolio
from src.portfolio import estimate_rho
from src.utils import REPORTS, ROOT, load_config


def test_scenarios_hypothetical_everywhere() -> None:
    sd = yaml.safe_load((ROOT / "configs" / "scenario_definitions.yaml").read_text())
    assert sd["label"] == "hypothetical" and sd["anchored_to_supervisory_scenario"] == "none"
    s = pd.read_csv(REPORTS / "scenario_results.csv")
    assert (s.label == "hypothetical").all() and s.reading.str.contains("not a forecast").all()


def test_margin_set_before_test() -> None:
    cfg = load_config()
    mos = pd.read_csv(REPORTS / "tables" / "margin_of_safety.csv")
    pre = mos[(mos.model == "xgb_monotone") & mos.is_configured_multiplier].margin_of_safety.iat[0]
    assert pre == cfg["economics"]["margin_of_safety"]["value"]
    t = pd.read_csv(REPORTS / "policy_tradeoff.csv")
    assert t[t.chosen_before_test].margin_of_safety.tolist() == [pre]


def test_no_raw_test_labels_in_9a() -> None:
    src = inspect.getsource(portfolio)
    assert 'r["default_12m"] = -1' in src and src.count("allow_test=True") == 1


def test_validator_is_independent_and_matches() -> None:
    tree = ast.parse((ROOT / "validation" / "validate.py").read_text())
    mods = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)} | \
           {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    assert not any(m and m.startswith("src") for m in mods)
    ck = pd.read_csv(REPORTS / "validation_checks.csv")
    assert ck.match.all()


def test_rho_estimator_recovers_known_value() -> None:
    rng = np.random.default_rng(3)
    p, rho, n, cells = 0.04, 0.05, 200000, 400
    zz = rng.standard_normal(cells)
    pc = norm.cdf((norm.ppf(p) - np.sqrt(rho) * zz) / np.sqrt(1 - rho))
    d = rng.binomial(n, pc)
    est = estimate_rho(pd.DataFrame({"loans": n, "defaults": d}))
    assert est["asset_correlation_rho"] == pytest.approx(rho, rel=0.25)


def test_loss_distribution_consistent() -> None:
    ld = pd.read_csv(REPORTS / "loss_distribution.csv").dropna(subset=["expected_loss_rate_sim"])
    assert np.allclose(ld.expected_loss_rate_sim, ld.expected_loss_rate_analytic, rtol=0.02)
    assert (ld["loss_rate_p99"] >= ld["loss_rate_p95"]).all()
