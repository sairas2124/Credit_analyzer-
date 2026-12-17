"""WoE-binned logistic-regression scorecard: the benchmark every other model must beat.

Fitted on the training split only:
  1. Bin each feature (numeric: train quantile edges, up to max_bins; categorical: levels, rare
     levels merged; missing always its own bin).
  2. WoE_b = ln( ((good_b + s) / G) / ((bad_b + s) / B) ), s = smoothing. Higher WoE = safer.
     IV = sum_b (good_b/G - bad_b/B) * WoE_b.
  3. Keep features with IV >= min_iv, greedily by IV, skipping one whose WoE correlates above
     max_woe_corr with a kept feature; at most max_features.
  4. L2 logistic regression of default on WoE. With this WoE convention every coefficient must
     be negative; a feature with a positive coefficient is dropped and the model refitted.
  5. Points: Factor = PDO / ln 2, Offset = BaseScore - Factor * ln(BaseOdds);
     points_ij = -(beta_i * WoE_ij + alpha / k) * Factor + Offset / k  (k features),
     so total score = Offset + Factor * ln(good:bad odds).
Unseen categories or missing values with no training bin get WoE 0 (neutral).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression


@dataclass
class FeatureBins:
    name: str
    kind: str                                   # numeric | categorical
    edges: np.ndarray | None = None             # interior edges (numeric)
    levels: list[str] = field(default_factory=list)
    woe: dict[str, float] = field(default_factory=dict)
    table: pd.DataFrame | None = None
    iv: float = 0.0

    def bin_labels(self, x: pd.Series) -> pd.Series:
        if self.kind == "numeric":
            idx = np.searchsorted(self.edges, x.astype(float).values, side="right")
            lab = pd.Series([f"b{i:02d}" for i in idx], index=x.index)
        else:
            s = x.astype(object).where(x.notna(), None)
            lab = s.map(lambda v: v if v in self.levels else "__other__")
        return lab.where(x.notna(), "__missing__")

    def transform(self, x: pd.Series) -> np.ndarray:
        return self.bin_labels(x).map(self.woe).fillna(0.0).values.astype(float)


def fit_bins(x: pd.Series, y: pd.Series, name: str, kind: str, sc: dict[str, Any]) -> FeatureBins:
    fb = FeatureBins(name, kind)
    if kind == "numeric":
        xs = x.dropna().astype(float)
        q = np.unique(np.quantile(xs, np.linspace(0, 1, sc["max_bins"] + 1))[1:-1]) if len(xs) else np.array([])
        fb.edges = q
    else:
        share = x.value_counts(normalize=True)
        fb.levels = [str(v) for v in share[share >= sc["min_bin_share"]].index]
    lab = fb.bin_labels(x)
    g = pd.DataFrame({"bin": lab, "y": y.values}).groupby("bin").y.agg(bad="sum", n="size")
    g["good"] = g.n - g.bad
    s = sc["woe_smoothing"]
    G, B = g.good.sum(), g.bad.sum()
    g["woe"] = np.log(((g.good + s) / G) / ((g.bad + s) / B))
    g["iv_part"] = (g.good / G - g.bad / B) * g.woe
    g["default_rate"] = g.bad / g.n
    if kind == "numeric":
        bounds = np.r_[-np.inf, fb.edges, np.inf]
        g["range"] = [("missing" if b == "__missing__" else f"({bounds[int(b[1:])]:g}, {bounds[int(b[1:]) + 1]:g}]")
                      for b in g.index]
    else:
        g["range"] = g.index
    fb.woe = g.woe.to_dict()
    fb.iv = float(g.iv_part.sum())
    fb.table = g.reset_index()
    return fb


class Scorecard:
    def __init__(self, cfg: dict[str, Any], numeric: list[str], categorical: list[str]) -> None:
        self.cfg, self.sc = cfg, cfg["baselines"]["scorecard"]
        self.numeric, self.categorical = numeric, categorical

    def fit(self, X: pd.DataFrame, y: pd.Series) -> "Scorecard":
        self.bins = {c: fit_bins(X[c], y, c, "numeric", self.sc) for c in self.numeric}
        self.bins.update({c: fit_bins(X[c], y, c, "categorical", self.sc) for c in self.categorical})
        self.iv = pd.Series({c: b.iv for c, b in self.bins.items()}).sort_values(ascending=False)
        W = pd.DataFrame({c: self.bins[c].transform(X[c]) for c in self.iv.index[self.iv >= self.sc["min_iv"]]})
        chosen: list[str] = []
        for c in W.columns:
            if len(chosen) >= self.sc["max_features"]:
                break
            if all(abs(np.corrcoef(W[c], W[k])[0, 1]) <= self.sc["max_woe_corr"] for k in chosen):
                chosen.append(c)
        self.dropped_for_sign: list[str] = []
        while True:
            lr = LogisticRegression(alpha=1.0 / self.sc["C"], max_iter=1000).fit(W[chosen], y)
            bad = [c for c, b in zip(chosen, lr.coef_[0]) if b >= 0]
            if not bad:
                break
            worst = max(bad, key=lambda c: lr.coef_[0][chosen.index(c)])
            chosen.remove(worst)
            self.dropped_for_sign.append(worst)
        self.features, self.lr = chosen, lr
        return self

    def woe_matrix(self, X: pd.DataFrame) -> pd.DataFrame:
        return pd.DataFrame({c: self.bins[c].transform(X[c]) for c in self.features}, index=X.index)

    def predict_proba(self, X: pd.DataFrame) -> np.ndarray:
        return self.lr.predict_proba(self.woe_matrix(X))[:, 1]

    def points_table(self) -> pd.DataFrame:
        s = self.cfg["score"]
        factor = s["pdo"] / np.log(2)
        offset = s["base_score"] - factor * np.log(s["base_odds"])
        k, alpha = len(self.features), float(self.lr.intercept_[0])
        rows = []
        for c, beta in zip(self.features, self.lr.coef_[0]):
            for _, r in self.bins[c].table.iterrows():
                pts = -(beta * r.woe + alpha / k) * factor + offset / k
                rows.append({"feature": c, "bin": r["bin"], "range": r["range"], "train_loans": int(r.n),
                             "train_default_rate": round(float(r.default_rate), 5), "woe": round(float(r.woe), 4),
                             "coefficient": round(float(beta), 4), "points": round(float(pts), 1)})
        return pd.DataFrame(rows)

    def iv_table(self) -> pd.DataFrame:
        t = self.iv.rename("iv").reset_index().rename(columns={"index": "feature"})
        t["selected"] = t.feature.isin(self.features)
        t["dropped_for_sign"] = t.feature.isin(self.dropped_for_sign)
        t["iv_band"] = pd.cut(t.iv, [-np.inf, 0.02, 0.1, 0.3, 0.5, np.inf],
                              labels=["useless", "weak", "medium", "strong", "suspicious"]).astype(str)
        return t
