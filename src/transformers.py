"""Custom scikit-learn transformers.

Kept in their own module so pickled pipelines reference `src.transformers.<Class>` and load
from any entry point (tests, API), never `__main__.<Class>`.
"""
from __future__ import annotations

from typing import Any

import numpy as np
from sklearn.base import BaseEstimator, TransformerMixin


class QuantileCapper(BaseEstimator, TransformerMixin):
    """Clip each column to quantiles learned in `fit` (NaN ignored and preserved)."""

    def __init__(self, lower: float = 0.005, upper: float = 0.995) -> None:
        self.lower, self.upper = lower, upper

    def fit(self, X: Any, y: Any = None) -> "QuantileCapper":
        a = np.asarray(X, dtype=float)
        self.lo_ = np.nanquantile(a, self.lower, axis=0)
        self.hi_ = np.nanquantile(a, self.upper, axis=0)
        self.n_features_in_ = a.shape[1]
        return self

    def transform(self, X: Any) -> np.ndarray:
        return np.clip(np.asarray(X, dtype=float), self.lo_, self.hi_)

    def get_feature_names_out(self, input_features: Any = None) -> np.ndarray:
        return np.asarray(input_features, dtype=object)
