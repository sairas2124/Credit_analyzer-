"""Phase 10: monitoring signals with warning and action levels (configs/default.yaml -> monitoring).

Demonstration run (`python -m src.monitor`): treats each matured test issue month as one monitoring
period, reading ONLY saved artifacts (test_predictions.parquet, the Phase 9A derived file, Phase 2
feature PSI). Nothing is retrained or redeployed automatically: an alarm proposes the next step of
the ladder (investigate -> recalibrate -> retrain as challenger -> retire) for a human to decide.
"""
from __future__ import annotations

import json
from typing import Any

import numpy as np
import pandas as pd
from scipy.stats import binom

from src.calibrate import slope_citl
from src.evaluate import Scored
from src.utils import REPORTS, ROOT, load_config

T = REPORTS / "tables"
PROC = ROOT / "data" / "processed"


def psi(ref: np.ndarray, cur: np.ndarray, bins: int = 10, eps: float = 1e-4) -> float:
    edges = np.unique(np.quantile(ref, np.linspace(0, 1, bins + 1)[1:-1]))
    r = np.bincount(np.searchsorted(edges, ref, side="right"), minlength=len(edges) + 1) / len(ref)
    c = np.bincount(np.searchsorted(edges, cur, side="right"), minlength=len(edges) + 1) / len(cur)
    r, c = np.maximum(r, eps), np.maximum(c, eps)
    return float(np.sum((c - r) * np.log(c / r)))


def level(value: float, warn: float, action: float, higher_is_worse: bool = True) -> str:
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return "not_assessable"
    v = value if higher_is_worse else -value
    w, a = (warn, action) if higher_is_worse else (-warn, -action)
    return "action" if v >= a else "warning" if v >= w else "ok"


def band_interval(n: int, p: float, lvl: float) -> tuple[float, float]:
    a = (1 - lvl) / 2
    return binom.ppf(a, n, p) / n, binom.ppf(1 - a, n, p) / n


def period_signals(g: pd.DataFrame, ref: dict[str, Any], mc: dict[str, Any], ref_pd: np.ndarray) -> list[dict[str, Any]]:
    y, p = g.default_12m.values, g.pd_cal.values
    out = []
    add = lambda sig, metric, val, st, action: out.append({"signal": sig, "metric": metric, "value": val, "level": st, "proposed_action": action})
    s = Scored(y, p, 10).metrics()
    add("population drift", "PSI of PD vs reference period", psi(ref_pd, p), level(psi(ref_pd, p), **mc["psi"]), "investigate")
    if y.sum() >= mc["min_defaults_for_slope"]:
        sl = slope_citl(y, p)["cal_slope"]
        lo_w, hi_w = mc["calibration_slope"]["warn_outside"]; lo_a, hi_a = mc["calibration_slope"]["action_outside"]
        st = "action" if not lo_a <= sl <= hi_a else "warning" if not lo_w <= sl <= hi_w else "ok"
        add("calibration", "calibration slope", sl, st, "recalibrate on the newest matured cohort")
    else:
        add("calibration", "calibration slope", np.nan, "not_assessable", "wait for more defaults")
    add("discrimination", "AUC drop vs reference", ref["auc"] - s["auc"], level(ref["auc"] - s["auc"], **mc["auc_drop"]), "retrain as challenger")
    add("discrimination", "KS drop vs reference", ref["ks"] - s["ks"], level(ref["ks"] - s["ks"], **mc["ks_drop"]), "retrain as challenger")
    worst = "ok"
    for bnd, gg in g.groupby("band"):
        lo95, hi95 = band_interval(len(gg), gg.pd_cal.mean(), mc["band_default_rate"]["warn_level"])
        lo99, hi99 = band_interval(len(gg), gg.pd_cal.mean(), mc["band_default_rate"]["action_level"])
        r = gg.default_12m.mean()
        st = "action" if not lo99 <= r <= hi99 else "warning" if not lo95 <= r <= hi95 else "ok"
        add("band default rate", f"band {bnd}: observed vs expected interval", r, st, "investigate, then recalibrate")
    app = (g.decision == "approve").mean()
    add("approval rate", "change vs reference (pp)", 100 * abs(app - ref["approval_rate"]),
        level(100 * abs(app - ref["approval_rate"]), **mc["approval_rate_change_pp"]), "investigate")
    m = g.ood_flag.mean() / ref["ood_rate"]
    add("out-of-distribution rate", "multiple of reference rate", m, level(m, **mc["ood_rate_multiple"]), "investigate")
    return out


def run() -> None:
    cfg = load_config()
    mc = cfg["monitoring"]
    pred = pd.read_parquet(PROC / "test_predictions.parquet")
    c = pred[pred.model == cfg["phase9"]["champion"]].set_index("id")
    der = pd.read_parquet(PROC / "test_derived_phase9a.parquet").set_index("id")
    g = c.join(der[["ood_flag", "decision", "band"]])
    ft = json.loads((REPORTS / "final_test.json").read_text())["champion_metrics"]
    tr = pd.read_csv(REPORTS / "policy_tradeoff.csv").set_index("margin_of_safety").loc[cfg["economics"]["margin_of_safety"]["value"]]
    ref = {"auc": ft["auc"], "ks": ft["ks"], "approval_rate": float(tr.approval_rate), "ood_rate": float(g.ood_flag.mean())}
    first = sorted(g.vintage.unique())[0]
    ref_pd = g[g.vintage == first].pd_cal.values
    rows = []
    for v, gg in g.groupby("vintage"):
        for s in period_signals(gg, ref, mc, ref_pd):
            rows.append({"period": v, "loans": len(gg), "defaults": int(gg.default_12m.sum()), **s})
    psi_f = pd.read_csv(T / "psi_features.csv")
    col = "psi_values_test"            # train -> test months, observed values only (missingness reported separately in Phase 2)
    from src.feature_engineering import feature_lists
    fl = feature_lists(cfg, "core")
    psi_f = psi_f[psi_f.iloc[:, 0].isin(fl["raw"])]               # model inputs only
    for _, r in psi_f.sort_values(col, ascending=False).head(10).iterrows():
        rows.append({"period": "train -> test months (Phase 2)", "signal": "feature drift", "metric": f"PSI (values) {r.iloc[0]}; null-share change {r.null_share_test - r.null_share_train:+.3f}", "value": r[col],
                     "level": level(r[col], **mc["psi"]), "proposed_action": "investigate"})
    rows.append({"period": "all", "signal": "stale bureau share", "metric": "monthly share of stale reports", "value": np.nan,
                 "level": "not_assessable", "proposed_action": "set bureau_max_age_days and stale_share_limit (open governance decision)"})
    df = pd.DataFrame(rows)
    df["reference"] = json.dumps({k: round(v, 4) for k, v in ref.items()} | {"psi_reference_period": first})
    df.to_csv(REPORTS / "monitoring_demo.csv", index=False)
    print(df[df.level.isin(["warning", "action"])][["period", "signal", "metric", "value", "level"]].round(4).to_string(index=False))
    print(df.level.value_counts().to_dict())


if __name__ == "__main__":
    run()
