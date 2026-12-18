"""Phase 6: XGBoost tuned with Optuna on expanding-window time folds inside the train split.

Rules (configs/default.yaml -> tuning, fixed 2026-12-18 before any trial ran):
  * Folds: the last `cv_holdout_share` of train rows is cut into `cv_folds` whole-month blocks of
    about equal size. Fold k trains on every train month before block k (minus `cv_gap_months`)
    and validates on block k. The preprocessing pipeline is refitted on each fold's training
    rows, so no fold sees statistics from its own validation block.
  * Each fold early-stops on its validation block's log loss (50 rounds, at most 2,000 trees).
  * Objective: mean fold AUC (maximised). Median pruner on per-fold AUC.
  * Best trial: highest mean AUC; trials within `tie_auc_tolerance` of it are tied, and the
    lowest mean log loss among them wins.
  * Monotone constraints come from Phase 4 (tables/feature_sign_check_core.csv). Each constraint
    setting is tuned separately with the same budget.
After tuning, each setting's best parameters are refitted on the whole train split with early
stopping on the validation split, once per seed in `seeds.final_model_seeds`; XGBoost defaults are
fitted the same way. Validation metrics carry 1,000-resample bootstrap intervals; differences are
paired (same rows, same resamples).
The calibration and test splits are never loaded here.
"""
from __future__ import annotations

import argparse
import json
import math
import time
from typing import Any

import joblib
import numpy as np
import optuna
import pandas as pd
import xgboost as xgb

from src.evaluate import Scored, bootstrap_counts, evaluate
from src.feature_engineering import feature_lists, load_raw, make_features
from src.preprocessing import MODELS, _as_object_cats, build_pipeline, transform
from src.utils import REPORTS, ROOT, load_config, log_stage, write_json

T, F = REPORTS / "tables", REPORTS / "figures"
PROC = ROOT / "data" / "processed"
LOADED_SPLITS = ("train", "validation")   # the only splits this phase may read


# ---------------------------------------------------------------- data and folds
def load_frames(cfg: dict[str, Any]) -> dict[str, pd.DataFrame]:
    return {s: make_features(load_raw([s], cfg, "core"), cfg) for s in LOADED_SPLITS}


def time_folds(month: np.ndarray, cfg: dict[str, Any]) -> list[dict[str, Any]]:
    """Expanding-window folds over whole issue months of the train split."""
    t = cfg["tuning"]
    k, hold, gap = t["cv_folds"], t["cv_holdout_share"], t["cv_gap_months"]
    counts = pd.Series(month).value_counts().sort_index()
    cum = counts.cumsum() / counts.sum()
    months = counts.index.values
    # block i starts at the first month whose cumulative row share exceeds (1 - hold) + hold * i / k
    starts = [int(months[np.searchsorted(cum.values, (1 - hold) + hold * i / k, side="right")]) for i in range(k)]
    ends = starts[1:] + [int(months.max()) + 1]
    folds = []
    for i, (a, b) in enumerate(zip(starts, ends)):
        folds.append({"fold": i + 1, "train_month_max": a - 1 - gap, "val_month_min": a, "val_month_max": b - 1})
    return folds


def monotone_map(cfg: dict[str, Any]) -> dict[str, int]:
    sc = pd.read_csv(T / "feature_sign_check_core.csv")
    return {r.feature: int(r.monotone_constraint) for r in sc.itertuples() if int(r.monotone_constraint) != 0}


def dmatrix(X: pd.DataFrame, y: np.ndarray) -> xgb.DMatrix:
    """XGBoost rejects '[', ']' and '<' in feature names; replace them, keep the column order."""
    names = [c.replace("<", "lt").replace("[", "(").replace("]", ")") for c in X.columns]
    return xgb.DMatrix(X.values, label=y, feature_names=names)


def load_booster(path) -> xgb.Booster:
    """Load a saved booster trimmed to its early-stopping best iteration.
    Phase 6 run 2 saved the full model (best + 50 rounds); the trees after the best are never used."""
    b = xgb.Booster()
    b.load_model(path)
    best = b.attributes().get("best_iteration")
    if best is not None and b.num_boosted_rounds() > int(best) + 1:
        b = b[: int(best) + 1]
    return b


def spw_value(choice: str, y: np.ndarray) -> float:
    return 1.0 if choice == "one" else float(math.sqrt((y == 0).sum() / max((y == 1).sum(), 1)))


def build_fold_data(train: pd.DataFrame, cfg: dict[str, Any]) -> list[dict[str, Any]]:
    fl = feature_lists(cfg, "core")
    m = train.issue_month_idx.values
    out = []
    for f in time_folds(m, cfg):
        tr = train[m <= f["train_month_max"]]
        va = train[(m >= f["val_month_min"]) & (m <= f["val_month_max"])]
        pipe = build_pipeline(cfg, "core").fit(_as_object_cats(tr, fl["categorical"]))
        Xtr = transform(pipe, tr, cfg, "core").astype(np.float32)
        Xva = transform(pipe, va, cfg, "core").astype(np.float32)
        ytr, yva = tr.default_12m.astype(int).values, va.default_12m.astype(int).values
        out.append({**f, "n_train": len(tr), "train_defaults": int(ytr.sum()), "n_val": len(va),
                    "val_defaults": int(yva.sum()), "dtrain": dmatrix(Xtr, ytr),
                    "dval": dmatrix(Xva, yva), "ytrain": ytr, "yval": yva,
                    "columns": list(Xtr.columns)})
    return out


# ---------------------------------------------------------------- parameters
def suggest(trial: optuna.Trial, cfg: dict[str, Any]) -> dict[str, Any]:
    p = {}
    for name, s in cfg["tuning"]["space"].items():
        if s["type"] == "int":
            p[name] = trial.suggest_int(name, s["low"], s["high"])
        elif s["type"] == "float":
            p[name] = trial.suggest_float(name, s["low"], s["high"], log=s.get("log", False))
        else:
            p[name] = trial.suggest_categorical(name, s["choices"])
    return p


def xgb_params(p: dict[str, Any], y_train: np.ndarray, columns: list[str], setting: str,
               cfg: dict[str, Any], seed: int) -> dict[str, Any]:
    t = cfg["tuning"]
    out = {k: v for k, v in p.items() if k != "scale_pos_weight"}
    out.update({"objective": t["objective"], "eval_metric": t["eval_metric"], "tree_method": "hist",
                "nthread": t["nthread"], "seed": seed, "verbosity": 0,
                "scale_pos_weight": spw_value(p.get("scale_pos_weight", "one"), y_train)})
    if "learning_rate" in out:
        out["eta"] = out.pop("learning_rate")
    if setting == "monotone":
        mono = monotone_map(cfg)
        out["monotone_constraints"] = "(" + ",".join(str(mono.get(c, 0)) for c in columns) + ")"
    return out


def fit_booster(params: dict[str, Any], dtrain: xgb.DMatrix, dval: xgb.DMatrix, cfg: dict[str, Any]):
    t = cfg["tuning"]
    b = xgb.train(params, dtrain, num_boost_round=t["max_trees"], evals=[(dval, "val")],
                  early_stopping_rounds=t["early_stopping_rounds"], verbose_eval=False)
    return b, b.predict(dval, iteration_range=(0, b.best_iteration + 1))


# ---------------------------------------------------------------- tuning
def objective_factory(folds: list[dict[str, Any]], setting: str, cfg: dict[str, Any]):
    seed = cfg["seeds"]["global"]

    def objective(trial: optuna.Trial) -> float:
        p = suggest(trial, cfg)
        aucs, lls, trees, secs = [], [], [], []
        for i, f in enumerate(folds):
            t0 = time.perf_counter()
            b, pr = fit_booster(xgb_params(p, f["ytrain"], f["columns"], setting, cfg, seed), f["dtrain"], f["dval"], cfg)
            m = Scored(f["yval"], pr, 10).metrics()
            aucs.append(m["auc"]); lls.append(m["log_loss"]); trees.append(b.best_iteration + 1)
            secs.append(time.perf_counter() - t0)
            trial.set_user_attr("fold_auc", aucs); trial.set_user_attr("fold_log_loss", lls)
            trial.set_user_attr("fold_trees", trees); trial.set_user_attr("fold_seconds", secs)
            trial.report(m["auc"], i)
            if trial.should_prune():
                raise optuna.TrialPruned()
        trial.set_user_attr("mean_log_loss", float(np.mean(lls)))
        return float(np.mean(aucs))
    return objective


def run_study(folds, setting: str, n_trials: int, cfg: dict[str, Any], storage: str | None) -> optuna.Study:
    t = cfg["tuning"]
    sampler = optuna.samplers.TPESampler(seed=cfg["seeds"]["global"])
    pruner = optuna.pruners.MedianPruner(n_startup_trials=t["pruner_startup_trials"], n_warmup_steps=0)
    study = optuna.create_study(study_name=f"xgb_{setting}_v{t.get('study_version', 1)}", direction="maximize",
                                sampler=sampler, pruner=pruner, storage=storage, load_if_exists=storage is not None)
    prev = T / "phase6_run1" / "optuna_trials.csv"
    if not study.trials and t.get("warm_start_top_k") and prev.exists():
        pt = pd.read_csv(prev)
        pt = pt[(pt.setting == setting) & (pt.state == "COMPLETE")].nlargest(t["warm_start_top_k"], "mean_auc")
        for _, r in pt.iterrows():
            study.enqueue_trial({k: (r[k].item() if hasattr(r[k], "item") else r[k]) for k in t["space"]})
    done = sum(tr.state in (optuna.trial.TrialState.COMPLETE, optuna.trial.TrialState.PRUNED) for tr in study.trials)
    if done < n_trials:
        study.optimize(objective_factory(folds, setting, cfg), n_trials=n_trials - done)
    return study


def trials_frame(study: optuna.Study, setting: str) -> pd.DataFrame:
    rows = []
    for tr in study.trials:
        rows.append({"setting": setting, "trial": tr.number, "state": tr.state.name,
                     "mean_auc": tr.value, "mean_log_loss": tr.user_attrs.get("mean_log_loss"),
                     "folds_run": len(tr.user_attrs.get("fold_auc", [])),
                     **{f"fold{i+1}_auc": v for i, v in enumerate(tr.user_attrs.get("fold_auc", []))},
                     **{f"fold{i+1}_trees": v for i, v in enumerate(tr.user_attrs.get("fold_trees", []))},
                     "seconds": round(sum(tr.user_attrs.get("fold_seconds", [])), 1), **tr.params})
    return pd.DataFrame(rows)


def pick_best(tf: pd.DataFrame, cfg: dict[str, Any]) -> pd.Series:
    done = tf[tf.state == "COMPLETE"]
    tied = done[done.mean_auc >= done.mean_auc.max() - cfg["tuning"]["tie_auc_tolerance"]]
    return tied.sort_values(["mean_log_loss", "trial"]).iloc[0]


def bound_check(best: pd.Series, cfg: dict[str, Any], setting: str) -> list[dict[str, Any]]:
    tol, rows = cfg["tuning"]["bound_tolerance"], []
    for name, s in cfg["tuning"]["space"].items():
        v = best[name]
        if s["type"] == "categorical":
            ch = s["choices"]
            at = (v == ch[0] or v == ch[-1]) and len(ch) > 2 and not isinstance(ch[0], str)
            pos = ch.index(v) / (len(ch) - 1) if not isinstance(ch[0], str) else None
        else:
            lo, hi = s["low"], s["high"]
            if s.get("log"):
                pos = (math.log(v) - math.log(lo)) / (math.log(hi) - math.log(lo))
            else:
                pos = (v - lo) / (hi - lo)
            at = pos <= tol or pos >= 1 - tol
        rows.append({"setting": setting, "parameter": name, "best": v, "low": s.get("low", s.get("choices", [None])[0]),
                     "high": s.get("high", s.get("choices", [None])[-1]),
                     "position_in_range": None if pos is None else round(pos, 3), "at_bound": bool(at)})
    return rows


# ---------------------------------------------------------------- final fits
def paired(y, p_new, p_ref, counts, cfg, metric="auc") -> dict[str, float]:
    a, b = Scored(y, p_new, 10), Scored(y, p_ref, 10)
    d = np.array([a.metrics(c)[metric] - b.metrics(c)[metric] for c in counts])
    lv = (1 - cfg["splits"]["interval_level"]) / 2
    return {"diff": float(a.metrics()[metric] - b.metrics()[metric]),
            "diff_lo": float(np.quantile(d, lv)), "diff_hi": float(np.quantile(d, 1 - lv))}


def run(n_trials: int | None = None, probe: bool = False) -> None:
    cfg = load_config()
    n_trials = n_trials or cfg["tuning"]["optuna_trials"]
    optuna.logging.set_verbosity(optuna.logging.WARNING)
    with log_stage("tune_xgb:load"):
        frames = load_frames(cfg)
        folds = build_fold_data(frames["train"], cfg)
    fold_info = pd.DataFrame([{k: v for k, v in f.items() if k in
                               ("fold", "train_month_max", "val_month_min", "val_month_max", "n_train",
                                "train_defaults", "n_val", "val_defaults")} for f in folds])
    print(fold_info.to_string(index=False))
    if probe:
        for setting in cfg["tuning"]["constraint_settings"]:
            t0 = time.perf_counter()
            st = run_study(folds, setting, n_trials, cfg, None)
            tf = trials_frame(st, setting)
            print(setting, f"{time.perf_counter() - t0:.0f}s for {n_trials} trials")
            print(tf.drop(columns=[c for c in tf.columns if c in cfg["tuning"]["space"]]).round(4).to_string(index=False))
        return

    ym = lambda i: f"{int(i) // 12}-{int(i) % 12 + 1:02d}"
    fold_info["train_to"] = fold_info.train_month_max.map(ym)
    fold_info["val_from"] = fold_info.val_month_min.map(ym)
    fold_info["val_to"] = fold_info.val_month_max.map(ym)
    fold_info.to_csv(T / "xgb_cv_folds.csv", index=False)
    PROC.mkdir(parents=True, exist_ok=True)
    storage = f"sqlite:///{PROC / 'optuna_phase6.db'}"
    tfs, best, bounds = [], {}, []
    for setting in cfg["tuning"]["constraint_settings"]:
        with log_stage(f"tune_xgb:study:{setting}"):
            st = run_study(folds, setting, n_trials, cfg, storage)
        tf = trials_frame(st, setting)
        tfs.append(tf)
        b = pick_best(tf, cfg)
        best[setting] = {k: (b[k].item() if hasattr(b[k], "item") else b[k]) for k in cfg["tuning"]["space"]}
        best[setting].update({"trial": int(b.trial), "mean_cv_auc": float(b.mean_auc),
                              "mean_cv_log_loss": float(b.mean_log_loss)})
        bounds += bound_check(b, cfg, setting)
    trials = pd.concat(tfs)
    trials.to_csv(REPORTS / "optuna_trials.csv", index=False)
    pd.DataFrame(bounds).to_csv(T / "xgb_bound_check.csv", index=False)
    del folds

    # ---- refit on the whole train split, early stopping on validation -----------------------
    pipe = joblib.load(MODELS / "preprocessing_core.joblib")
    X = {s: transform(pipe, frames[s], cfg, "core").astype(np.float32) for s in LOADED_SPLITS}
    y = {s: frames[s].default_12m.astype(int).values for s in LOADED_SPLITS}
    cols = list(X["train"].columns)
    dtr, dva = dmatrix(X["train"], y["train"]), dmatrix(X["validation"], y["validation"])
    counts = bootstrap_counts(len(y["validation"]), cfg["evaluation"]["bootstrap_resamples"], cfg["seeds"]["global"])
    preds, seed_rows, models = {}, [], {}
    with log_stage("tune_xgb:final_fits"):
        dflt = {"objective": cfg["tuning"]["objective"], "eval_metric": cfg["tuning"]["eval_metric"],
                "tree_method": "hist", "nthread": cfg["tuning"]["nthread"], "seed": cfg["seeds"]["global"], "verbosity": 0}
        b, preds["xgb_default"] = fit_booster(dflt, dtr, dva, cfg)
        models["xgb_default"] = (b, cfg["seeds"]["global"])
        for setting in cfg["tuning"]["constraint_settings"]:
            p = {k: best[setting][k] for k in cfg["tuning"]["space"]}
            for seed in cfg["seeds"]["final_model_seeds"]:
                b, pr = fit_booster(xgb_params(p, y["train"], cols, setting, cfg, seed), dtr, dva, cfg)
                m = evaluate(y["validation"], pr, cfg)
                seed_rows.append({"setting": setting, "seed": seed, "trees": b.best_iteration + 1, **m})
                if seed == cfg["seeds"]["final_model_seeds"][0]:
                    preds[f"xgb_{setting}"], models[f"xgb_{setting}"] = pr, (b, seed)
    sv = pd.DataFrame(seed_rows)
    summ = sv.groupby("setting")[["auc", "ks", "log_loss", "brier", "trees"]].agg(["mean", "std", "min", "max"])
    sv.to_csv(T / "xgb_seed_variance.csv", index=False)
    summ.round(5).to_csv(T / "xgb_seed_variance_summary.csv")

    # ---- validation metrics and paired comparisons ------------------------------------------
    with log_stage("tune_xgb:metrics"):
        p5 = pd.read_parquet(PROC / "predictions_phase5.parquet")
        p5 = p5[p5.split == "validation"]
        order = pd.Series(range(len(frames["validation"])), index=frames["validation"].id.values)
        for name in ("scorecard", "lightgbm"):
            s = p5[p5.model == name].set_index("id").pd_raw
            assert len(s) == len(order) and set(s.index) == set(order.index)
            preds[f"phase5_{name}"] = s.reindex(order.index).values
        met = pd.DataFrame([{"model": k, "split": "validation", **evaluate(y["validation"], v, cfg, counts)}
                            for k, v in preds.items()])
        met.to_csv(REPORTS / "xgb_metrics.csv", index=False)
        cmp_rows = []
        for setting in cfg["tuning"]["constraint_settings"]:
            new = preds[f"xgb_{setting}"]
            for ref in ("xgb_default", "phase5_lightgbm", "phase5_scorecard"):
                for metric in ("auc", "log_loss"):
                    cmp_rows.append({"model": f"xgb_{setting}", "reference": ref, "metric": metric,
                                     **paired(y["validation"], new, preds[ref], counts, cfg, metric)})
        for metric in ("auc", "log_loss"):
            cmp_rows.append({"model": "xgb_monotone", "reference": "xgb_unconstrained", "metric": metric,
                             **paired(y["validation"], preds["xgb_monotone"], preds["xgb_unconstrained"], counts, cfg, metric)})
        cmp = pd.DataFrame(cmp_rows)
        cmp.to_csv(T / "xgb_paired_comparisons.csv", index=False)

    for name, (b, seed) in models.items():
        b[: b.best_iteration + 1].save_model(MODELS / f"{name}_core_seed{seed}.ubj")   # only the trees used
    write_json(T / "xgb_best_params.json", {
        "rule": "max mean fold AUC; within tie_auc_tolerance, lowest mean fold log loss",
        "trials_per_setting": n_trials, "best": best,
        "final_trees": {k: int(b.best_iteration + 1) for k, (b, _) in models.items()},
        "scale_pos_weight_full_train": spw_value("sqrt_neg_pos", y["train"])})
    pd.DataFrame({"id": frames["validation"].id.values, "default_12m": y["validation"],
                  **{k: v for k, v in preds.items() if k.startswith("xgb_")}}).to_parquet(
        PROC / "predictions_phase6.parquet", index=False)
    figure(trials, cfg)

    print(trials.groupby(["setting", "state"]).size().to_string())
    print(json.dumps(best, indent=1, default=str))
    print(pd.DataFrame(bounds).to_string(index=False))
    print(met[["model", "auc", "auc_lo", "auc_hi", "ks", "log_loss", "brier", "ece", "mean_pd", "observed_rate"]].round(4).to_string(index=False))
    print(summ.round(4).to_string())
    print(cmp.round(4).to_string(index=False))


def figure(trials: pd.DataFrame, cfg: dict[str, Any]) -> None:
    """Fold-1 AUC for every trial (pruned trials stop after fold 1, so it is the only comparable measure)."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(1, 2, figsize=(14, 4.6), sharey=True)
    for ax, (setting, g) in zip(axes, trials.groupby("setting", sort=False)):
        c, pr = g[g.state == "COMPLETE"], g[g.state == "PRUNED"]
        best = pick_best(g, cfg)
        ax.scatter(pr.trial, pr.fold1_auc, s=14, marker="x", color="#bbb", label=f"pruned after fold 1 ({len(pr)})")
        ax.scatter(c.trial, c.fold1_auc, s=16, color="#1f4e79", label=f"all 3 folds run ({len(c)})")
        ax.axhline(best.fold1_auc, color="#e69f00", lw=1.2,
                   label=f"chosen trial {int(best.trial)}: fold-1 {best.fold1_auc:.4f}, 3-fold mean {best.mean_auc:.4f}")
        ax.set(title=f"{setting}: no trial beats the chosen one by more than "
                     f"{max(0, g.fold1_auc.max() - best.fold1_auc):.4f} on fold 1", xlabel="Trial")
        ax.legend(fontsize=8, loc="lower right")
    f1 = pd.read_csv(T / "xgb_cv_folds.csv").iloc[0]
    axes[0].set_ylabel(f"AUC on fold 1 ({f1.val_from} → {f1.val_to})")
    fig.suptitle("Optuna search run 2, on time folds inside the train split only", fontsize=11)
    fig.tight_layout()
    fig.savefig(F / "xgb_optuna_history.png", dpi=120)
    plt.close(fig)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--trials", type=int, default=None)
    ap.add_argument("--probe", action="store_true", help="time a few trials; write nothing to reports/")
    a = ap.parse_args()
    run(a.trials, a.probe)
