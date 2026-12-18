"""Phase 8a: rolling-origin backtests for every candidate model (configs/default.yaml -> backtest).

For each window: refit the preprocessing pipeline and each model's FIXED settings (Phase 5
baselines; Phase 6 XGBoost parameters with the Phase 6 tree count, no early stopping) on every
non-test month up to `train_to`, then score `score_from`..`score_to`. Nothing past
`max_score_month` (2017-08) is loaded; the test split is never requested.

The reference window W4 trains on exactly the train split. It also scores the train, validation
and calibration splits, and must reproduce the Phase 5/6 predictions (asserted), which proves
the backtest code fits the same models the earlier phases evaluated.

Outputs: reports/backtest_metrics.csv (window x model, 95% bootstrap intervals),
reports/backtest_by_vintage.csv (issue month x model) and reports/tables/backtest_by_segment.csv
(term, census region), both with Hanley-McNeil 95% intervals; scored rows saved to data/processed.
"""
from __future__ import annotations

import json
from typing import Any

import duckdb
import numpy as np
import pandas as pd
import xgboost as xgb
from scipy.stats import norm

from src.baselines import ml_models
from src.calibrate import CENSUS_REGION
from src.data_loader import interim_path
from src.evaluate import Scored, bootstrap_counts, evaluate
from src.feature_engineering import feature_lists, load_raw, make_features
from src.preprocessing import _as_object_cats, build_pipeline, transform
from src.scorecard import Scorecard
from src.splits import SPLITS_PARQUET
from src.target import ym_index
from src.tune_xgb import dmatrix, xgb_params
from src.utils import REPORTS, ROOT, load_config, log_stage

T = REPORTS / "tables"
PROC = ROOT / "data" / "processed"
NON_TEST = ["train", "validation", "calibration", "gap"]
MODEL_ORDER = ["scorecard", "decision_tree", "random_forest", "hist_gradient_boosting", "lightgbm", "catboost",
               "xgb_monotone", "xgb_unconstrained"]


def load_all(cfg: dict[str, Any]) -> pd.DataFrame:
    df = make_features(load_raw(NON_TEST, cfg, "core"), cfg)
    df = df[df.issue_month_idx <= ym_index(cfg["backtest"]["max_score_month"])]
    st = duckdb.sql(f"""SELECT s.id, r.addr_state FROM '{interim_path(cfg, "hf_lc_accepted")}' r
                        JOIN '{SPLITS_PARQUET}' s ON TRY_CAST(r.id AS BIGINT) = s.id
                        WHERE s.split_oot IN ({", ".join(repr(s) for s in NON_TEST)})""").df()
    df = df.merge(st, on="id", how="left").sort_values("id").reset_index(drop=True)
    df["census_region"] = df.addr_state.map(CENSUS_REGION).fillna("unknown")
    df["term_stratum"] = df.term.astype(int).astype(str) + "m"
    df["vintage"] = df.issue_month_idx.map(lambda i: f"{int(i) // 12}-{int(i) % 12 + 1:02d}")
    assert "test" not in set(df.split_oot)
    return df


def fit_predict(tr: pd.DataFrame, targets: dict[str, pd.DataFrame], cfg: dict[str, Any]) -> dict[str, dict[str, np.ndarray]]:
    """Fit all eight candidates on `tr`; return {model: {target_name: pd_raw}}."""
    fl = feature_lists(cfg, "core")
    seed = cfg["seeds"]["final_model_seeds"][0]
    ytr = tr.default_12m.astype(int).values
    pipe = build_pipeline(cfg, "core").fit(_as_object_cats(tr, fl["categorical"]))
    Xtr = transform(pipe, tr, cfg, "core").astype(np.float32)
    Xt = {k: transform(pipe, d, cfg, "core").astype(np.float32) for k, d in targets.items()}
    out: dict[str, dict[str, np.ndarray]] = {}
    sc = Scorecard(cfg, fl["numeric"], fl["categorical"]).fit(tr, tr.default_12m)
    out["scorecard"] = {k: sc.predict_proba(d) for k, d in targets.items()}
    for name, m in ml_models(cfg).items():
        m.fit(Xtr, ytr)
        out[name] = {k: m.predict_proba(X)[:, 1] for k, X in Xt.items()}
    best = json.loads((T / "xgb_best_params.json").read_text())
    dtr = dmatrix(Xtr, ytr)
    for setting in cfg["tuning"]["constraint_settings"]:
        p = {k: best["best"][setting][k] for k in cfg["tuning"]["space"]}
        params = xgb_params(p, ytr, list(Xtr.columns), setting, cfg, seed)
        b = xgb.train(params, dtr, num_boost_round=best["final_trees"][f"xgb_{setting}"])
        out[f"xgb_{setting}"] = {k: b.predict(dmatrix(X, np.zeros(len(X)))) for k, X in Xt.items()}
    return out


def hanley_auc(y: np.ndarray, p: np.ndarray, z: float) -> tuple[float, float, float]:
    a = Scored(y, p, 10).metrics()["auc"]
    n1, n0 = y.sum(), len(y) - y.sum()
    q1, q2 = a / (2 - a), 2 * a * a / (1 + a)
    se = np.sqrt((a * (1 - a) + (n1 - 1) * (q1 - a * a) + (n0 - 1) * (q2 - a * a)) / (n1 * n0))
    return a, a - z * se, a + z * se


def reproduce_check(preds: dict, targets: dict[str, pd.DataFrame]) -> dict[str, float]:
    """Max |difference| between W4 predictions and the saved Phase 5/6 predictions."""
    p5 = pd.read_parquet(PROC / "predictions_phase5.parquet")
    p6 = pd.read_parquet(PROC / "predictions_phase6.parquet").set_index("id")
    out = {}
    for model, d in preds.items():
        for split in ("validation", "calibration"):
            ids = targets[split].id.values
            if model.startswith("xgb_"):
                if split != "validation":
                    continue
                ref = p6.loc[ids, model].values
            else:
                ref = p5[(p5.model == model) & (p5.split == split)].set_index("id").pd_raw.reindex(ids).values
            out[f"{model}/{split}"] = float(np.max(np.abs(d[split] - ref)))
    return out


def run() -> None:
    cfg = load_config()
    bt, B, seed = cfg["backtest"], cfg["evaluation"]["bootstrap_resamples"], cfg["seeds"]["global"]
    z = norm.ppf(0.5 + cfg["splits"]["interval_level"] / 2)
    with log_stage("backtest:load"):
        df = load_all(cfg)
    m = df.issue_month_idx.values
    windows = sorted(bt["windows"], key=lambda w: not w.get("reference", False))   # reference first
    metric_rows, vint_rows, seg_rows, scored = [], [], [], []
    for w in windows:
        tr = df[m <= ym_index(w["train_to"])]
        sc = df[(m >= ym_index(w["score_from"])) & (m <= ym_index(w["score_to"]))]
        targets = {"score": sc}
        if w.get("reference"):
            targets.update({s: df[df.split_oot == s] for s in ("train", "validation", "calibration")})
            assert set(tr.split_oot) == {"train"} and len(tr) == len(targets["train"])
        with log_stage(f"backtest:{w['name']}"):
            preds = fit_predict(tr, targets, cfg)
        if w.get("reference"):
            diffs = reproduce_check(preds, targets)
            (T / "backtest_reproduction_check.json").write_text(json.dumps(diffs, indent=1))
            print("W4 reproduction, max |diff| vs Phase 5/6:", {k: f"{v:.2e}" for k, v in diffs.items()})
            assert max(diffs.values()) < 1e-6, f"W4 does not reproduce earlier phases: {diffs}"
            pd.DataFrame({"id": targets["train"].id.values,
                          **{k: v["train"] for k, v in preds.items()}}).to_parquet(PROC / "backtest_w4_train_scores.parquet", index=False)
        y = sc.default_12m.astype(int).values
        counts = bootstrap_counts(len(y), B, seed)
        with log_stage(f"backtest:{w['name']}:metrics"):
            ref = Scored(y, preds["scorecard"]["score"], 10)
            for model in MODEL_ORDER:
                p = preds[model]["score"]
                r = {"window": w["name"], "train_to": w["train_to"], "score_from": w["score_from"], "score_to": w["score_to"],
                     "train_loans": len(tr), "train_defaults": int(tr.default_12m.sum()),
                     "tuning_overlap": w["name"] in bt["tuning_overlap_windows"], "model": model,
                     **evaluate(y, p, cfg, counts)}
                s = Scored(y, p, 10)
                d = np.array([s.metrics(c)["auc"] - ref.metrics(c)["auc"] for c in counts])
                a = (1 - cfg["splits"]["interval_level"]) / 2
                r.update({"auc_minus_scorecard": r["auc"] - ref.metrics()["auc"],
                          "auc_minus_scorecard_lo": float(np.quantile(d, a)),
                          "auc_minus_scorecard_hi": float(np.quantile(d, 1 - a))})
                metric_rows.append(r)
                for v, g in sc.assign(p=p).groupby("vintage"):
                    yy = g.default_12m.astype(int).values
                    if yy.sum() >= bt["vintage_min_defaults"]:
                        auc, lo, hi = hanley_auc(yy, g.p.values, z)
                        vint_rows.append({"window": w["name"], "vintage": v, "model": model, "loans": len(yy),
                                          "defaults": int(yy.sum()), "auc": auc, "auc_lo": lo, "auc_hi": hi})
                for col in bt["segments"]:
                    for v, g in sc.assign(p=p).groupby(col):
                        yy = g.default_12m.astype(int).values
                        if yy.sum() >= bt["vintage_min_defaults"]:
                            auc, lo, hi = hanley_auc(yy, g.p.values, z)
                            seg_rows.append({"window": w["name"], "segment": col, "value": v, "model": model,
                                             "loans": len(yy), "defaults": int(yy.sum()), "auc": auc, "auc_lo": lo, "auc_hi": hi})
                scored.append(pd.DataFrame({"window": w["name"], "id": sc.id.values, "model": model, "pd_raw": p}))
        del counts
        print(pd.DataFrame([r for r in metric_rows if r["window"] == w["name"]])[["model", "auc", "auc_lo", "auc_hi", "auc_minus_scorecard"]].round(4).to_string(index=False))
    met = pd.DataFrame(metric_rows)
    met["window_order"] = met.window.str[1:].astype(int)
    met = met.sort_values(["window_order", "model"]).drop(columns="window_order")
    met.to_csv(REPORTS / "backtest_metrics.csv", index=False)
    pd.DataFrame(vint_rows).to_csv(REPORTS / "backtest_by_vintage.csv", index=False)
    pd.DataFrame(seg_rows).to_csv(T / "backtest_by_segment.csv", index=False)
    pd.concat(scored).to_parquet(PROC / "backtest_predictions.parquet", index=False)
    piv = met.pivot(index="model", columns="window", values="auc").reindex(MODEL_ORDER)
    piv["mean_all"] = piv[[w["name"] for w in bt["windows"]]].mean(axis=1)
    print(piv.round(4).to_string())


if __name__ == "__main__":
    run()
