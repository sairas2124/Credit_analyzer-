"""Tests marked needs_data read files under data/ (never committed). In a fresh clone they skip with
a reason instead of failing; run `make data` and `make reproduce` to enable them."""
from __future__ import annotations

import pytest

from src.utils import ROOT

DATA_READY = (ROOT / "data" / "processed" / "splits.parquet").exists()


def pytest_configure(config):
    config.addinivalue_line("markers", "needs_data: reads local data/ files (skipped in a fresh clone)")


def pytest_collection_modifyitems(config, items):
    if DATA_READY:
        return
    skip = pytest.mark.skip(reason="local data/ not present (fresh clone): run make data && make reproduce")
    for item in items:
        if "needs_data" in item.keywords:
            item.add_marker(skip)
