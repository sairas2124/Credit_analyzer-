"""Metrics with bootstrap intervals, computed fast from presorted scores.

All ranking metrics are computed from per-row resample COUNTS (multinomial bootstrap: weight
= how many times a row was drawn), so one sort serves all 1,000 resamples. Unweighted
results equal sklearn's (tests/test_evaluate.py).

Metrics: AUC, Gini (2*AUC-1), KS, PR-AUC (average precision), log loss, Brier, ECE (equal-
frequency bins fixed on the full sample), mean predicted vs observed rate. Accuracy is not
computed: it is meaningless at a 3-4% default rate (brief: footnote only).
"""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

EPS = 1e-15


class Scored:
    """Scores grouped into unique-score blocks (descending), so ties are handled exactly."""

    def __init__(self, y: np.ndarray, p: np.ndarray, ece_bins: int) -> None:
        self.y = np.asarray(y, dtype=float)
        self.p = np.clip(np.asarray(p, dtype=float), EPS, 1 - EPS)
        order = np.argsort(-self.p, kind="mergesort")
        self.order = order
        ps = self.p[order]
        self.block_start = np.r_[0, np.flatnonzero(np.diff(ps)) + 1]
        self.y_sorted = self.y[order]
        edges = np.quantile(self.p, np.linspace(0, 1, ece_bins + 1))
        self.ece_bin = np.clip(np.searchsorted(edges[1:-1], self.p, side="right"), 0, ece_bins - 1)
        self.ece_bins = ece_bins

    def metrics(self, w: np.ndarray | None = None) -> dict[str, float]:
        w = np.ones_like(self.y) if w is None else np.asarray(w, dtype=float)
        ws = w[self.order]
        pos = np.add.reduceat(ws * self.y_sorted, self.block_start)
        neg = np.add.reduceat(ws * (1 - self.y_sorted), self.block_start)
        P, N = pos.sum(), neg.sum()
        cp, cn = np.cumsum(pos), np.cumsum(neg)
        # AUC: a negative block ranks below all earlier positives, ties count half
        auc = float(np.sum(neg * (cp - pos + 0.5 * pos)) / (P * N))
        tpr, fpr = cp / P, cn / N
        ks = float(np.max(np.abs(tpr - fpr)))
        prec = cp / np.maximum(cp + cn, EPS)
        ap = float(np.sum(np.diff(np.r_[0.0, tpr]) * prec))
        W = w.sum()
        ll = float(-np.sum(w * (self.y * np.log(self.p) + (1 - self.y) * np.log(1 - self.p))) / W)
        brier = float(np.sum(w * (self.p - self.y) ** 2) / W)
        bw = np.bincount(self.ece_bin, weights=w, minlength=self.ece_bins)
        by = np.bincount(self.ece_bin, weights=w * self.y, minlength=self.ece_bins)
        bp = np.bincount(self.ece_bin, weights=w * self.p, minlength=self.ece_bins)
        nz = bw > 0
        ece = float(np.sum(np.abs(by[nz] - bp[nz])) / W)
        return {"auc": auc, "gini": 2 * auc - 1, "ks": ks, "pr_auc": ap, "log_loss": ll, "brier": brier,
                "ece": ece, "mean_pd": float(np.sum(w * self.p) / W), "observed_rate": float(np.sum(w * self.y) / W)}


def bootstrap_counts(n: int, b: int, seed: int) -> np.ndarray:
    """(b, n) resample counts. Same seed + same n -> same resamples, so models can be paired."""
    rng = np.random.default_rng(seed)
    return np.stack([np.bincount(rng.integers(0, n, n), minlength=n) for _ in range(b)])


def evaluate(y: np.ndarray, p: np.ndarray, cfg: dict[str, Any], counts: np.ndarray | None = None,
             level: float | None = None) -> dict[str, float]:
    """Point metrics plus percentile bootstrap interval for each."""
    e = cfg["evaluation"]
    level = level or cfg["splits"]["interval_level"]
    s = Scored(y, p, e["ece_bins"])
    point = s.metrics()
    out = {k: v for k, v in point.items()}
    out.update({"n": int(len(y)), "defaults": int(np.sum(y))})
    if counts is not None:
        boots = pd.DataFrame([s.metrics(c) for c in counts])
        a = (1 - level) / 2
        for k in point:
            out[f"{k}_lo"] = float(boots[k].quantile(a))
            out[f"{k}_hi"] = float(boots[k].quantile(1 - a))
    return out


def lift_table(y: np.ndarray, p: np.ndarray, bins: int) -> pd.DataFrame:
    """Deciles by predicted PD, riskiest first: rate, lift, cumulative share of defaults caught."""
    d = pd.DataFrame({"y": y, "p": p})
    d["decile"] = pd.qcut(d.p.rank(method="first", ascending=False), bins, labels=range(1, bins + 1)).astype(int)
    g = d.groupby("decile").agg(loans=("y", "size"), defaults=("y", "sum"), mean_pd=("p", "mean"))
    g["default_rate"] = g.defaults / g.loans
    g["lift"] = g.default_rate / d.y.mean()
    g["cum_share_of_defaults"] = g.defaults.cumsum() / d.y.sum()
    return g.reset_index()
