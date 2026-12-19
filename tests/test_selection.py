"""Phase 8: backtests reproduce earlier phases, never reach test, and the rule is applied as written."""
from __future__ import annotations

import pytest

import inspect
import json

import numpy as np
import pandas as pd

from src import backtest, select_model
from src.select_model import FAMILY, psi
from src.target import ym_index
from src.utils import REPORTS, ROOT, load_config

CFG = load_config()
T = REPORTS / "tables"


def test_w4_reproduces_phase5_and_phase6() -> None:
    diffs = json.loads((T / "backtest_reproduction_check.json").read_text())
    assert len(diffs) == 14 and max(diffs.values()) < 1e-6


@pytest.mark.needs_data
def test_backtests_never_reach_test_months() -> None:
    for w in CFG["backtest"]["windows"]:
        assert ym_index(w["train_to"]) < ym_index(w["score_from"]) <= ym_index(w["score_to"])
        assert ym_index(w["score_to"]) <= ym_index(CFG["backtest"]["max_score_month"]) < ym_index(CFG["splits"]["split_dates"]["test"]["first"])
    sp = pd.read_parquet(ROOT / "data" / "processed" / "splits.parquet", columns=["id", "split_oot"])
    test_ids = set(sp[sp.split_oot == "test"].id)
    scored = pd.read_parquet(ROOT / "data" / "processed" / "backtest_predictions.parquet", columns=["id"])
    assert not test_ids & set(scored.id.unique())
    assert "test" not in backtest.NON_TEST                                   # the only splits backtests load
    for mod in (backtest, select_model):
        assert "allow_test" not in inspect.getsource(mod)


def test_psi_basic() -> None:
    rng = np.random.default_rng(0)
    a = rng.beta(1, 25, 100000)
    assert psi(a, rng.permutation(a), 10, 1e-4) < 1e-9
    assert psi(a, a * 2, 10, 1e-4) > 0.25


def test_selection_follows_rule() -> None:
    c = pd.read_csv(REPORTS / "model_comparison.csv")
    tr = json.loads((T / "selection_trace.json").read_text())
    pool = c[c.passes_all_gates] if c.passes_all_gates.any() else c
    assert tr["step2_leader"]["model"] == pool.loc[pool.mean_backtest_auc.idxmax(), "model"]
    champ, chall = tr["champion"], tr["challenger"]
    assert (c.role == "champion").sum() == 1 and c.loc[c.role == "champion", "model"].item() == champ
    assert c.set_index("model").loc[champ, "passes_all_gates"]
    assert FAMILY[chall] != FAMILY[champ]
    replaced = [s for s in tr["step3"] if s["replaces_leader"]]
    if replaced:
        assert replaced[0]["simpler"] == champ or tr["step4"] is not None
        assert replaced[0]["auc_not_material"] and replaced[0]["profit_not_lower"]


def test_rule_dated_before_results_and_margin_recorded() -> None:
    rule = (REPORTS / "selection_rule.md").read_text()
    assert "Written and dated 2026-12-18" in rule and "Addendum 1" in rule
    tr = json.loads((T / "selection_trace.json").read_text())
    mos = pd.read_csv(T / "margin_of_safety.csv")
    v = mos[(mos.model == tr["champion"]) & mos.is_configured_multiplier].margin_of_safety.item()
    assert CFG["economics"]["margin_of_safety"]["value"] == v
