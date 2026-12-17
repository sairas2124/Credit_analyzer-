"""Phase 2 tests: split rule logic (toy counts) and properties of the saved splits."""
from __future__ import annotations

import json

import pandas as pd
import pytest

from src.splits import SPLITS, SPLITS_PARQUET, assign, boundaries
from src.target import ym_index
from src.utils import REPORTS, load_config

SHARES = {"train": 0.6, "validation": 0.15, "calibration": 0.10, "test": 0.15}


def test_boundaries_on_uniform_months() -> None:
    """20 equal months: cut at cumulative 0.60/0.75/0.85, with one gap month after each cut."""
    monthly = pd.Series(100, index=range(ym_index("2010-01"), ym_index("2010-01") + 20))
    d = boundaries(monthly, SHARES, gap=1)
    assert d["train"] == {"first": "2010-01", "last": "2010-12"}
    assert d["validation"] == {"first": "2011-02", "last": "2011-03"}
    assert d["calibration"] == {"first": "2011-05", "last": "2011-05"}
    assert d["test"] == {"first": "2011-07", "last": "2011-08"}


def test_gap_months_assigned_to_no_split() -> None:
    d = {"train": {"first": "2010-01", "last": "2010-02"}, "validation": {"first": "2010-04", "last": "2010-04"},
         "calibration": {"first": "2010-06", "last": "2010-06"}, "test": {"first": "2010-08", "last": "2010-08"}}
    m = pd.Series([ym_index(f"2010-{i:02d}") for i in range(1, 9)])
    assert list(assign(m, d)) == ["train", "train", "gap", "validation", "gap", "calibration", "gap", "test"]


@pytest.fixture(scope="module")
def saved() -> pd.DataFrame:
    if not SPLITS_PARQUET.exists():
        pytest.skip("splits not built")
    return pd.read_parquet(SPLITS_PARQUET)


def test_no_month_in_two_splits_and_order(saved: pd.DataFrame) -> None:
    s = saved[saved.split_oot != "gap"]
    assert (s.groupby("issue_month_idx").split_oot.nunique() == 1).all()
    rng = s.groupby("split_oot").issue_month_idx.agg(["min", "max"]).loc[SPLITS]
    for a, b in zip(SPLITS, SPLITS[1:]):
        assert rng.loc[a, "max"] < rng.loc[b, "min"] - 1, f"{a} and {b} need a gap month between them"


def test_split_dates_match_config_and_report(saved: pd.DataFrame) -> None:
    cfg = load_config()["splits"]["split_dates"]
    rep = json.loads((REPORTS / "tables" / "split_dates.json").read_text())["dates"]
    assert {k: dict(v) for k, v in cfg.items()} == rep


def test_every_population_loan_is_split_once(saved: pd.DataFrame) -> None:
    assert saved.id.is_unique
    assert set(saved.split_oot) == set(SPLITS) | {"gap"}
    assert saved.default_12m.notna().all()


def test_min_defaults_per_eval_set() -> None:
    s = pd.read_csv(REPORTS / "split_summary.csv")
    ev = s[(s.scheme == "out_of_time") & s.split.isin(["validation", "calibration", "test"])]
    assert (ev.defaults >= load_config()["splits"]["min_defaults_per_eval_set"]).all()


def test_random_split_is_reproducible(saved: pd.DataFrame) -> None:
    import numpy as np

    cfg = load_config()
    rng = np.random.default_rng(cfg["seeds"]["global"])
    again = rng.choice(SPLITS, size=len(saved), p=[cfg["splits"][s] for s in SPLITS])
    assert (again == saved.sort_values("id").split_random.values).all()
