"""Phase 10B: plot-ready dashboard files from saved artifacts, so the React app only draws.

Reads data/processed/test_predictions.parquet (frozen at the single Phase 9 opening; nothing is
re-scored) and writes reports/dashboard/*.json and cutoff_grid.csv:
  curves_test.json       ROC and precision-recall points, confusion matrix at break-even, per model
  reliability_test.json  equal-frequency reliability bins overall (every model) and by stratum (champion)
  cutoff_grid.csv        champion policy at fixed PD cut-offs: approval rate, bad rate among approved,
                         expected profit on test (margin ASSUMPTION, flat LGD), share of defaults caught
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

from src.splits import wilson
from src.utils import REPORTS, ROOT, load_config, log_test_access

OUT = REPORTS / "dashboard"
PROC = ROOT / "data" / "processed"


def roc_pr(y: np.ndarray, p: np.ndarray, k: int) -> dict:
    thr = np.unique(np.quantile(p, np.linspace(0, 1, k)))[::-1]
    pos, neg = y.sum(), len(y) - y.sum()
    tp = np.array([(y[p >= t] == 1).sum() for t in thr])
    fp = np.array([(y[p >= t] == 0).sum() for t in thr])
    rec, fpr = tp / pos, fp / neg
    prec = np.where(tp + fp > 0, tp / np.maximum(tp + fp, 1), 1.0)
    return {"threshold": thr.round(6).tolist(), "fpr": np.r_[0, fpr].round(5).tolist(), "tpr": np.r_[0, rec].round(5).tolist(),
            "recall": rec.round(5).tolist(), "precision": prec.round(5).tolist()}


def reliability(y: np.ndarray, p: np.ndarray, bins: int, z: float) -> list[dict]:
    q = pd.qcut(pd.Series(p).rank(method="first"), bins, labels=False)
    rows = []
    for b in range(bins):
        m = (q == b).to_numpy()
        k, n = int(y[m].sum()), int(m.sum())
        lo, hi = wilson(k, n, z)
        rows.append({"bin": b + 1, "loans": n, "defaults": k, "mean_pd": round(float(p[m].mean()), 6),
                     "observed": round(k / n, 6), "observed_lo": round(lo, 6), "observed_hi": round(hi, 6)})
    return rows


def run() -> None:
    cfg = load_config()
    c = cfg["phase10b"]
    z = 1.959963984540054
    econ = json.loads((REPORTS / "tables" / "economics.json").read_text())
    be, margin, lgd = econ["break_even_pd"], econ["margin"], econ["lgd_estimated"]
    tp = pd.read_parquet(PROC / "test_predictions.parquet")
    log_test_access(10, "dashboard_curves", "labels only from test_predictions.parquet (frozen); ROC/PR, confusion, reliability, cut-off grid; no re-scoring")
    OUT.mkdir(parents=True, exist_ok=True)

    curves, rel = {}, {"overall": {}, "by_stratum": {}}
    for model, d in tp.groupby("model", sort=True):
        y, p = d.default_12m.to_numpy().astype(int), d.pd_cal.to_numpy()
        pred = p > be
        cm = {"tn": int(((~pred) & (y == 0)).sum()), "fp": int((pred & (y == 0)).sum()),
              "fn": int(((~pred) & (y == 1)).sum()), "tp": int((pred & (y == 1)).sum())}
        cm["recall_of_defaults"] = cm["tp"] / max(cm["tp"] + cm["fn"], 1)
        cm["precision"] = cm["tp"] / max(cm["tp"] + cm["fp"], 1)
        curves[model] = {**roc_pr(y, p, c["curve_points"]), "confusion_at_break_even": cm, "loans": len(y), "defaults": int(y.sum())}
        rel["overall"][model] = reliability(y, p, c["reliability_bins"], z)
    champ = cfg["phase9"]["champion"]
    d = tp[tp.model == champ]
    for dim in ("term_stratum", "census_region", "vintage"):
        rel["by_stratum"][dim] = {str(s): reliability(g.default_12m.to_numpy().astype(int), g.pd_cal.to_numpy(), c["reliability_bins"], z)
                                  for s, g in d.groupby(dim, sort=True)}
    meta = {"source": "data/processed/test_predictions.parquet (frozen at the single test opening)", "break_even_pd": be,
            "confusion_rule": "predicted default = calibrated PD above break-even", "split": "test 2017-10..2018-03"}
    (OUT / "curves_test.json").write_text(json.dumps({"meta": meta, "models": curves}))
    (OUT / "reliability_test.json").write_text(json.dumps({"meta": meta | {"bins": "equal-frequency", "interval": "Wilson 95%"}, **rel}))

    y, p, amt = d.default_12m.to_numpy().astype(int), d.pd_cal.to_numpy(), d.loan_amnt.to_numpy()
    rows = []
    for cut in c["cutoff_grid_pd"]:
        a = p <= cut
        k, n = int(y[a].sum()), int(a.sum())
        lo, hi = wilson(k, n, z)
        profit = float((amt[a] * np.where(y[a] == 1, -lgd, margin)).sum())
        rows.append({"cutoff_pd": cut, "is_break_even": abs(cut - be) < 1e-6, "approval_rate": n / len(y), "approved_loans": n,
                     "approved_defaults": k, "bad_rate_approved": k / max(n, 1), "bad_rate_lo": lo, "bad_rate_hi": hi,
                     "defaults_caught_share": 1 - k / y.sum(), "expected_profit_usd": profit,
                     "expected_profit_per_usd_exposure": profit / amt.sum(),
                     "assumptions": f"margin {margin} (assumption); flat LGD {lgd:.3f}; profit on loan amount, 12-month outcome"})
    pd.DataFrame(rows).to_csv(OUT / "cutoff_grid.csv", index=False)
    print(pd.DataFrame(rows)[["cutoff_pd", "approval_rate", "bad_rate_approved", "defaults_caught_share", "expected_profit_per_usd_exposure"]].round(4).to_string(index=False))


if __name__ == "__main__":
    run()
