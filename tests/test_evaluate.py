"""The fast metric code must equal sklearn on unweighted data, and weights must act as repeats."""
from __future__ import annotations

import numpy as np
import pytest
from sklearn.metrics import average_precision_score, brier_score_loss, log_loss, roc_auc_score, roc_curve

from src.evaluate import Scored, bootstrap_counts


@pytest.fixture(scope="module")
def yp() -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(1)
    n = 20000
    p = rng.beta(1, 25, n)
    p = np.round(p, 3)  # create ties on purpose
    y = (rng.random(n) < p).astype(int)
    return y, p


def test_matches_sklearn(yp: tuple) -> None:
    y, p = yp
    m = Scored(y, p, 10).metrics()
    fpr, tpr, _ = roc_curve(y, p)
    assert m["auc"] == pytest.approx(roc_auc_score(y, p), abs=1e-12)
    assert m["ks"] == pytest.approx(np.max(tpr - fpr), abs=1e-12)
    assert m["pr_auc"] == pytest.approx(average_precision_score(y, p), abs=1e-12)
    assert m["log_loss"] == pytest.approx(log_loss(y, p), rel=1e-9)
    assert m["brier"] == pytest.approx(brier_score_loss(y, p), rel=1e-9)
    assert m["gini"] == pytest.approx(2 * m["auc"] - 1)


def test_integer_weights_equal_repeated_rows(yp: tuple) -> None:
    y, p = yp
    w = bootstrap_counts(len(y), 1, seed=3)[0]
    idx = np.repeat(np.arange(len(y)), w)
    a = Scored(y, p, 10).metrics(w)
    assert a["auc"] == pytest.approx(roc_auc_score(y[idx], p[idx]), abs=1e-12)
    assert a["pr_auc"] == pytest.approx(average_precision_score(y[idx], p[idx]), abs=1e-12)
    assert a["log_loss"] == pytest.approx(log_loss(y[idx], p[idx]), rel=1e-9)


def test_bootstrap_counts_reproducible() -> None:
    assert (bootstrap_counts(100, 5, 7) == bootstrap_counts(100, 5, 7)).all()
