"""Phase 8b: apply reports/selection_rule.md (dated 2026-12-18, with Addendum 1) mechanically.

Reads the Phase 7 calibration and cut-off evidence and the Phase 8 backtests. Writes
reports/model_comparison.csv (one row per candidate, every criterion and gate) and
reports/tables/selection_trace.json (each step of the rule, in order). The decision memo is
written from these files. Test data are never read.
"""
from __future__ import annotations

import json
from typing import Any

import joblib
import numpy as np
import pandas as pd

from src.backtest import MODEL_ORDER
from src.calibrate import load_context
from src.evaluate import Scored, bootstrap_counts
from src.feature_engineering import load_raw
from src.utils import REPORTS, ROOT, load_config, write_json

T, F = REPORTS / "tables", REPORTS / "figures"
PROC = ROOT / "data" / "processed"
SIMPLICITY = {"scorecard": 1, "decision_tree": 2, "xgb_monotone": 3, "xgb_unconstrained": 4, "lightgbm": 4,
              "catboost": 4, "hist_gradient_boosting": 4, "random_forest": 4}
FAMILY = {"scorecard": "logistic", "decision_tree": "single_tree", "random_forest": "random_forest",
          "hist_gradient_boosting": "sklearn_hist_gb", "lightgbm": "lightgbm", "catboost": "catboost",
          "xgb_monotone": "xgboost", "xgb_unconstrained": "xgboost"}
MATERIAL_AUC = 0.005
G4_MARGIN, G5_RATIO, G3_PSI, G2_GAP = 0.01, 0.80, 0.25, 0.0025


def psi(ref: np.ndarray, new: np.ndarray, bins: int, eps: float) -> float:
    edges = np.unique(np.quantile(ref, np.linspace(0, 1, bins + 1)[1:-1]))
    a = np.bincount(np.searchsorted(edges, ref, side="right"), minlength=len(edges) + 1) / len(ref)
    b = np.bincount(np.searchsorted(edges, new, side="right"), minlength=len(edges) + 1) / len(new)
    a, b = np.maximum(a, eps), np.maximum(b, eps)
    return float(np.sum((b - a) * np.log(b / a)))


def run() -> None:
    cfg = load_config()
    lvl = cfg["splits"]["interval_level"]
    a = (1 - lvl) / 2
    bt = pd.read_csv(REPORTS / "backtest_metrics.csv")
    calm = pd.read_csv(REPORTS / "calibration_metrics.csv").set_index("model")
    econ = json.loads((T / "economics.json").read_text())
    be, margin, lgd = econ["break_even_pd"], econ["margin"], econ["lgd_estimated"]
    cp = pd.read_parquet(PROC / "predictions_phase7.parquet")
    ctx = load_context(cfg)
    val = ctx["validation"][["id", "default_12m", "loan_amnt", "census_region"]]
    y = val.default_12m.astype(int).values
    amt = val.loan_amnt.values.astype(float)
    counts = bootstrap_counts(len(y), cfg["evaluation"]["bootstrap_resamples"], cfg["seeds"]["global"])
    pv = {m: cp[(cp.model == m) & (cp.split == "validation")].set_index("id").pd_cal.reindex(val.id).values for m in MODEL_ORDER}

    # G3 inputs: calibrated train scores (W4 refit, raw) and calibrated calibration-split scores
    w4 = pd.read_parquet(PROC / "backtest_w4_train_scores.parquet")
    cals = joblib.load(ROOT / "models" / "calibrators_phase7.joblib")
    tr_term = load_raw(["train"], cfg, "core")[["id", "term"]]
    tr_term = (tr_term.set_index("id").term.reindex(w4.id).astype(str).str.extract(r"(\d+)")[0] + "m").values
    stab = cfg["stability"]

    def profit(p: np.ndarray, w: np.ndarray | None = None) -> float:
        w = np.ones(len(y)) if w is None else w
        app = p <= be
        wa = w * amt
        return float(np.sum(wa * app * ((1 - y) * margin - y * lgd)) / np.sum(wa))

    rows = []
    for m in MODEL_ORDER:
        g = bt[bt.model == m].set_index("window")
        sc = bt[bt.model == "scorecard"].set_index("window")
        cal_obj = cals["calibrators"][m]
        pt, st = cal_obj.predict(w4[m].values, tr_term if cal_obj.stratum else None)
        assert (st == "calibrated").all()
        pcal = cp[(cp.model == m) & (cp.split == "calibration")].pd_cal.values
        c = calm.loc[m]
        reg = pd.DataFrame({"r": val.census_region.values, "app": pv[m] <= be}).groupby("r").app.mean()
        reg = reg.drop(index="unknown", errors="ignore")
        r = {"model": m, "family": FAMILY[m], "simplicity": SIMPLICITY[m],
             "mean_backtest_auc": g.auc.mean(), "w5_auc": g.loc["W5", "auc"],
             **{f"{w}_auc": g.loc[w, "auc"] for w in g.index},
             "backtest_auc_sd": g.auc.std(),
             "min_auc_minus_scorecard": float((g.auc - sc.auc).min()),
             "val_auc_calibrated": c.auc, "val_log_loss_calibrated": c.log_loss, "val_brier_calibrated": c.brier,
             "cal_slope": c.cal_slope, "cal_slope_lo": c.cal_slope_lo, "cal_slope_hi": c.cal_slope_hi,
             "mean_pd": c.mean_pd, "mean_pd_lo": c.mean_pd_lo, "mean_pd_hi": c.mean_pd_hi, "observed_rate": c.observed_rate,
             "psi_score_train_to_calibration": psi(pt, pcal, stab["psi_bins"], stab["psi_epsilon"]),
             "region_approval_min": reg.min(), "region_approval_max": reg.max(),
             "region_approval_ratio": reg.min() / reg.max(), "region_lowest": reg.idxmin(), "region_highest": reg.idxmax(),
             "realised_profit_at_cutoff": profit(pv[m])}
        boots = np.array([profit(pv[m], w) for w in counts])
        r["realised_profit_lo"], r["realised_profit_hi"] = float(np.quantile(boots, a)), float(np.quantile(boots, 1 - a))
        lo, hi = cfg["calibration"]["slope_target"]
        r["G1_calibration_slope"] = bool(lo <= c.cal_slope <= hi)
        r["G2_calibration_level"] = bool((c.mean_pd_lo <= c.observed_rate <= c.mean_pd_hi) or abs(c.mean_pd - c.observed_rate) <= G2_GAP)
        r["G3_stability"] = bool(r["psi_score_train_to_calibration"] < G3_PSI)
        r["G4_backtest_consistency"] = bool(r["min_auc_minus_scorecard"] >= -G4_MARGIN)
        r["G5_region_screen"] = bool(r["region_approval_ratio"] >= G5_RATIO)
        r["passes_all_gates"] = all(r[k] for k in r if k.startswith("G") and k[1].isdigit())
        rows.append(r)
    comp = pd.DataFrame(rows)

    # ---- Steps 2-4 ------------------------------------------------------------------------
    trace: dict[str, Any] = {"rule": "reports/selection_rule.md (2026-12-18, Addendum 1)"}
    pool = comp[comp.passes_all_gates] if comp.passes_all_gates.any() else comp
    gates = [k for k in comp.columns if k[:1] == "G" and k[1:2].isdigit()]
    trace["gate_failures"] = {row["model"]: [k for k in gates if not row[k]] for _, row in comp.iterrows()}
    trace["pool"] = pool.model.tolist()
    trace["no_model_passed_all_gates"] = not comp.passes_all_gates.any()
    leader = pool.sort_values("mean_backtest_auc", ascending=False).iloc[0]
    trace["step2_leader"] = {"model": leader.model, "mean_backtest_auc": leader.mean_backtest_auc}

    def paired_auc(m1: str, m2: str) -> tuple[float, float, float]:
        s1, s2 = Scored(y, pv[m1], 10), Scored(y, pv[m2], 10)
        d = np.array([s1.metrics(w)["auc"] - s2.metrics(w)["auc"] for w in counts])
        return s1.metrics()["auc"] - s2.metrics()["auc"], float(np.quantile(d, a)), float(np.quantile(d, 1 - a))

    def paired_profit(m1: str, m2: str) -> tuple[float, float, float]:
        d = np.array([profit(pv[m1], w) - profit(pv[m2], w) for w in counts])
        return profit(pv[m1]) - profit(pv[m2]), float(np.quantile(d, a)), float(np.quantile(d, 1 - a))

    winner = leader.model
    step3 = []
    for _, s in pool[pool.simplicity < leader.simplicity].sort_values(["simplicity", "mean_backtest_auc"],
                                                                       ascending=[True, False]).iterrows():
        gap = leader.mean_backtest_auc - s.mean_backtest_auc
        dauc = paired_auc(leader.model, s.model)
        dprof = paired_profit(s.model, leader.model)
        cond_a = bool(gap < MATERIAL_AUC or (dauc[1] <= 0 <= dauc[2]))
        cond_b = bool(dprof[2] >= 0)
        step3.append({"simpler": s.model, "backtest_auc_gap": gap, "val_dauc_leader_minus_simpler": dauc,
                      "val_dprofit_simpler_minus_leader": dprof, "auc_not_material": cond_a,
                      "profit_not_lower": cond_b, "replaces_leader": cond_a and cond_b})
        if cond_a and cond_b:
            winner = s.model
            break
    trace["step3"] = step3
    w = comp.set_index("model").loc[winner]
    tied = pool[(pool.simplicity == w.simplicity) & (abs(pool.mean_backtest_auc - w.mean_backtest_auc) < MATERIAL_AUC)]
    step4 = None
    if len(tied) > 1:
        tb = tied.sort_values(["realised_profit_at_cutoff", "val_log_loss_calibrated"], ascending=[False, True])
        step4 = {"tied": tied.model.tolist(), "order_by_profit_then_log_loss": tb.model.tolist()}
        winner = tb.model.iloc[0]
    trace["step4"] = step4
    champ = winner
    others = pool[(pool.model != champ) & (pool.family != FAMILY[champ])].sort_values("mean_backtest_auc", ascending=False)
    if champ == "scorecard":
        xg = pool[pool.family == "xgboost"].sort_values("mean_backtest_auc", ascending=False)
        challenger = xg.model.iloc[0] if len(xg) else others.model.iloc[0]
    else:
        challenger = others.model.iloc[0]
    trace.update({"champion": champ, "challenger": challenger, "benchmark": "scorecard",
                  "champion_vs_challenger_val_dauc": paired_auc(champ, challenger),
                  "champion_vs_scorecard_val_dauc": paired_auc(champ, "scorecard") if champ != "scorecard" else None,
                  "champion_vs_scorecard_val_dprofit": paired_profit(champ, "scorecard") if champ != "scorecard" else None})
    comp["role"] = comp.model.map(lambda m: "champion" if m == champ else "challenger" if m == challenger
                                  else "benchmark" if m == "scorecard" else "")
    comp["backtest_rank"] = comp.mean_backtest_auc.rank(ascending=False).astype(int)
    comp.to_csv(REPORTS / "model_comparison.csv", index=False)
    write_json(T / "selection_trace.json", trace)
    figures(bt, comp)
    cols = ["model", "role", "mean_backtest_auc", "w5_auc", "min_auc_minus_scorecard", "cal_slope", "psi_score_train_to_calibration",
            "region_approval_ratio", "realised_profit_at_cutoff", "realised_profit_lo", "realised_profit_hi",
            "G1_calibration_slope", "G2_calibration_level", "G3_stability", "G4_backtest_consistency", "G5_region_screen"]
    print(comp.sort_values("mean_backtest_auc", ascending=False)[cols].round(4).to_string(index=False))
    print(json.dumps(trace, indent=1, default=str))


def figures(bt: pd.DataFrame, comp: pd.DataFrame) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    pal = dict(zip(MODEL_ORDER, ["#000000", "#9aa5b1", "#e69f00", "#56b4e9", "#009e73", "#cc79a7", "#d55e00", "#0072b2"]))
    vint = pd.read_csv(REPORTS / "backtest_by_vintage.csv")
    fig, axes = plt.subplots(1, 2, figsize=(16, 5.4))
    wins = sorted(bt.window.unique(), key=lambda s: int(s[1:]))
    for i, m in enumerate(MODEL_ORDER):
        g = bt[bt.model == m].set_index("window").loc[wins]
        x = np.arange(len(wins)) + (i - 3.5) * 0.08
        axes[0].errorbar(x, g.auc, yerr=[g.auc - g.auc_lo, g.auc_hi - g.auc], fmt="o", ms=3, capsize=2, color=pal[m], label=m)
        v = vint[vint.model == m].sort_values("vintage").drop_duplicates("vintage", keep="last")
        axes[1].plot(pd.to_datetime(v.vintage), v.auc, lw=1.1, color=pal[m], label=m)
    labels = [f"{w}\n{bt[bt.window == w].score_from.iloc[0]}→{bt[bt.window == w].score_to.iloc[0]}" for w in wins]
    axes[0].set_xticks(range(len(wins)), labels, fontsize=8)
    axes[0].set(ylabel="AUC on the scored window (95% bootstrap)", title="Rolling-origin backtests: every model refitted per window")
    axes[1].set(ylabel="AUC by issue month (backtest scores)", title="AUC by issue month (vintages with >= 100 defaults)")
    for ax in axes:
        ax.legend(fontsize=7, ncol=2)
    champ = comp[comp.role == "champion"].model.iloc[0]
    fig.suptitle(f"Phase 8: champion by selection rule = {champ}", fontsize=11)
    fig.tight_layout()
    fig.savefig(F / "backtest_auc.png", dpi=120)
    plt.close(fig)


if __name__ == "__main__":
    run()
