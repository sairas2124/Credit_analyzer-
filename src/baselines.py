"""Phase 5: baseline models on identical out-of-time splits, plus three comparisons.

Models (fixed settings from configs/default.yaml -> baselines; no tuning, no class weights,
no resampling, no early stopping): WoE scorecard (benchmark), decision tree, random forest,
histogram gradient boosting, LightGBM, CatBoost. All fitted on the out-of-time train split.
Evaluated on train (point estimates only), validation and calibration (95% bootstrap intervals,
identical resamples for every model so differences can be paired later). Test is never loaded.

Comparisons (one model, `baselines.comparisons_model`), all evaluated on validation unless noted:
  * random split: same population minus the test months, randomly assigned; pipeline refitted
    on the random train part; evaluated on the random validation part
  * train-from-2013: fit only on train rows issued from `features.sensitivity_train_start`
  * core_plus_lender: adds LendingClub grade, sub-grade, rate, installment, verification, list status
"""
from __future__ import annotations

import time
from typing import Any

import joblib
import numpy as np
import pandas as pd
from catboost import CatBoostClassifier
from lightgbm import LGBMClassifier
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.tree import DecisionTreeClassifier

from src.evaluate import Scored, bootstrap_counts, evaluate, lift_table
from src.feature_engineering import feature_lists, load_raw, make_features
from src.preprocessing import MODELS, _as_object_cats, build_pipeline, transform
from src.scorecard import Scorecard
from src.target import ym_index
from src.utils import REPORTS, ROOT, load_config, log_stage, write_json

T, F = REPORTS / "tables", REPORTS / "figures"
PRED_PATH = ROOT / "data" / "processed" / "predictions_phase5.parquet"
EVAL_SPLITS = ["validation", "calibration"]


def ml_models(cfg: dict[str, Any]) -> dict[str, Any]:
    b, seed = cfg["baselines"], cfg["seeds"]["global"]
    return {
        "decision_tree": DecisionTreeClassifier(**b["decision_tree"], random_state=seed),
        "random_forest": RandomForestClassifier(**b["random_forest"], n_jobs=-1, random_state=seed),
        "hist_gradient_boosting": HistGradientBoostingClassifier(**b["hist_gradient_boosting"], random_state=seed),
        "lightgbm": LGBMClassifier(**b["lightgbm"], random_state=seed),
        "catboost": CatBoostClassifier(**b["catboost"], random_seed=seed, thread_count=-1),
    }


def source_feature(col: str, cats: list[str]) -> str:
    """Map a pipeline output column back to the feature it came from (for grouped importance)."""
    if col.startswith("missingindicator_"):
        return col[len("missingindicator_"):]
    for c in cats:
        if col.startswith(c + "_"):
            return c
    return col


def permutation_importance(predict, X: pd.DataFrame, y: np.ndarray, groups: dict[str, list[str]],
                           seed: int, repeats: int) -> pd.Series:
    """Mean AUC drop when all columns of a feature are shuffled together (validation sample)."""
    rng = np.random.default_rng(seed)
    base = Scored(y, predict(X), 10).metrics()["auc"]
    out = {}
    for g, cols in groups.items():
        drops = []
        for _ in range(repeats):
            Xp = X.copy()
            perm = rng.permutation(len(X))
            Xp[cols] = X[cols].values[perm]
            drops.append(base - Scored(y, predict(Xp), 10).metrics()["auc"])
        out[g] = float(np.mean(drops))
    return pd.Series(out).sort_values(ascending=False)


def run() -> None:
    cfg = load_config()
    seed, B = cfg["seeds"]["global"], cfg["evaluation"]["bootstrap_resamples"]
    fl = feature_lists(cfg, "core")
    with log_stage("baselines:load"):
        frames = {s: make_features(load_raw([s], cfg, "core"), cfg) for s in ["train"] + EVAL_SPLITS}
        pipe = joblib.load(MODELS / "preprocessing_core.joblib")
        Xs = {s: transform(pipe, d, cfg, "core").astype(np.float32) for s, d in frames.items()}
        ys = {s: d.default_12m.astype(int).values for s, d in frames.items()}
        counts = {s: bootstrap_counts(len(ys[s]), B, seed) for s in EVAL_SPLITS}

    preds: dict[str, dict[str, np.ndarray]] = {}
    fitted: dict[str, Any] = {}
    timing = {}
    # Scorecard on cleaned (untransformed) features: it bins them itself
    t0 = time.perf_counter()
    with log_stage("baselines:scorecard"):
        sc = Scorecard(cfg, fl["numeric"], fl["categorical"]).fit(frames["train"], frames["train"].default_12m)
        preds["scorecard"] = {s: sc.predict_proba(frames[s]) for s in frames}
        fitted["scorecard"] = sc
    timing["scorecard"] = time.perf_counter() - t0
    sc.iv_table().to_csv(T / "scorecard_iv.csv", index=False)
    sc.points_table().to_csv(T / "scorecard_points.csv", index=False)

    for name, m in ml_models(cfg).items():
        t0 = time.perf_counter()
        with log_stage(f"baselines:{name}"):
            m.fit(Xs["train"], ys["train"])
            preds[name] = {s: m.predict_proba(Xs[s])[:, 1] for s in Xs}
            fitted[name] = m
        timing[name] = time.perf_counter() - t0

    # ---- metrics -------------------------------------------------------------------------
    rows, lifts = [], []
    with log_stage("baselines:metrics"):
        for name, pr in preds.items():
            rows.append({"model": name, "split": "train", **evaluate(ys["train"], pr["train"], cfg)})
            for s in EVAL_SPLITS:
                rows.append({"model": name, "split": s, **evaluate(ys[s], pr[s], cfg, counts[s])})
            lt = lift_table(ys["validation"], pr["validation"], cfg["evaluation"]["lift_bins"])
            lifts.append(lt.assign(model=name))
    met = pd.DataFrame(rows)
    met["fit_seconds"] = met.model.map(timing).round(1)
    met.to_csv(REPORTS / "baseline_metrics.csv", index=False)
    pd.concat(lifts).to_csv(T / "lift_by_decile.csv", index=False)

    pr_rows = []
    for s in EVAL_SPLITS:
        base = pd.DataFrame({"id": frames[s].id.values, "split": s, "default_12m": ys[s]})
        for name in preds:
            pr_rows.append(base.assign(model=name, pd_raw=preds[name][s]))
    pd.concat(pr_rows).to_parquet(PRED_PATH, index=False)

    # ---- importance (validation sample, grouped by source feature) -------------------------
    with log_stage("baselines:importance"):
        rng = np.random.default_rng(seed)
        idx = rng.choice(len(ys["validation"]), size=min(cfg["baselines"].get("importance_rows", 50000),
                                                          len(ys["validation"])), replace=False)
        Xv, yv, Fv = Xs["validation"].iloc[idx], ys["validation"][idx], frames["validation"].iloc[idx]
        groups: dict[str, list[str]] = {}
        for c in Xv.columns:
            groups.setdefault(source_feature(c, fl["categorical"]), []).append(c)
        imps = []
        for name, m in fitted.items():
            if name == "scorecard":
                g = {c: [c] for c in m.features}
                imp = permutation_importance(m.predict_proba, Fv, yv, g, seed, cfg["baselines"]["importance_repeats"])
            else:
                imp = permutation_importance(lambda X, m=m: m.predict_proba(X)[:, 1], Xv, yv, groups, seed,
                                             cfg["baselines"]["importance_repeats"])
            imps.append(imp.rename("auc_drop").reset_index().rename(columns={"index": "feature"}).assign(model=name))
        pd.concat(imps).to_csv(T / "baseline_permutation_importance.csv", index=False)

    comparisons(cfg, frames, Xs, ys, counts, preds)
    figures(cfg, ys, preds, met)
    write_json(T / "baseline_scorecard_summary.json", {
        "selected_features": sc.features, "dropped_for_sign": sc.dropped_for_sign,
        "intercept": float(sc.lr.intercept_[0]), "n_selected": len(sc.features)})
    print(met[met.split != "train"][["model", "split", "auc", "auc_lo", "auc_hi", "ks", "ks_lo", "ks_hi",
                                     "gini", "log_loss", "brier", "ece", "mean_pd", "observed_rate"]]
          .round(4).to_string(index=False))
    print(met[met.split == "train"][["model", "auc", "ks", "log_loss"]].round(4).to_string(index=False))
    print("scorecard features:", sc.features, "| dropped for sign:", sc.dropped_for_sign)
    print({k: round(v, 1) for k, v in timing.items()})


def comparisons(cfg: dict[str, Any], frames, Xs, ys, counts, preds) -> None:
    name = cfg["baselines"]["comparisons_model"]
    seed, B = cfg["seeds"]["global"], cfg["evaluation"]["bootstrap_resamples"]
    rows = []
    base_val = evaluate(ys["validation"], preds[name]["validation"], cfg, counts["validation"])
    rows.append({"comparison": "out_of_time (reference)", "fit_rows": len(ys["train"]),
                 "eval_rows": len(ys["validation"]), **base_val})

    with log_stage("baselines:cmp_random_split"):
        # Random split over the same population EXCLUDING test months; pipeline refitted on it
        allf = make_features(load_raw(["train", "validation", "calibration", "gap"], cfg, "core"), cfg)
        sp = pd.read_parquet(ROOT / "data" / "processed" / "splits.parquet")[["id", "split_random"]]
        allf = allf.merge(sp, on="id", how="left")
        rtr, rva = allf[allf.split_random == "train"], allf[allf.split_random == "validation"]
        fl = feature_lists(cfg, "core")
        rpipe = build_pipeline(cfg, "core").fit(_as_object_cats(rtr, fl["categorical"]))
        m = ml_models(cfg)[name].fit(transform(rpipe, rtr, cfg, "core").astype(np.float32), rtr.default_12m.values)
        p = m.predict_proba(transform(rpipe, rva, cfg, "core").astype(np.float32))[:, 1]
        yv = rva.default_12m.astype(int).values
        rows.append({"comparison": "random_split (test months excluded)", "fit_rows": len(rtr), "eval_rows": len(rva),
                     **evaluate(yv, p, cfg, bootstrap_counts(len(yv), B, seed))})

    with log_stage("baselines:cmp_train_from_2013"):
        keep = frames["train"].issue_month_idx.values >= ym_index(cfg["features"]["sensitivity_train_start"])
        m = ml_models(cfg)[name].fit(Xs["train"][keep], ys["train"][keep])
        p = m.predict_proba(Xs["validation"])[:, 1]
        rows.append({"comparison": f"train_from_{cfg['features']['sensitivity_train_start']}", "fit_rows": int(keep.sum()),
                     "eval_rows": len(p), **evaluate(ys["validation"], p, cfg, counts["validation"]),
                     **paired_diff(ys["validation"], p, preds[name]["validation"], counts["validation"], cfg)})

    with log_stage("baselines:cmp_core_plus_lender"):
        lp = joblib.load(MODELS / "preprocessing_core_plus_lender.joblib")
        tr = make_features(load_raw(["train"], cfg, "core_plus_lender"), cfg)
        va = make_features(load_raw(["validation"], cfg, "core_plus_lender"), cfg)
        m = ml_models(cfg)[name].fit(transform(lp, tr, cfg, "core_plus_lender").astype(np.float32), tr.default_12m.values)
        p = m.predict_proba(transform(lp, va, cfg, "core_plus_lender").astype(np.float32))[:, 1]
        assert (va.id.values == frames["validation"].id.values).all()
        rows.append({"comparison": "core_plus_lender (grade, rate, ...)", "fit_rows": len(tr), "eval_rows": len(p),
                     **evaluate(ys["validation"], p, cfg, counts["validation"]),
                     **paired_diff(ys["validation"], p, preds[name]["validation"], counts["validation"], cfg)})
    out = pd.DataFrame(rows)
    out.insert(0, "model", name)
    out.to_csv(T / "baseline_comparisons.csv", index=False)
    print(out[["comparison", "fit_rows", "eval_rows", "auc", "auc_lo", "auc_hi", "ks", "log_loss"] +
              [c for c in out.columns if c.startswith("diff_auc")]].round(4).to_string(index=False))


def paired_diff(y: np.ndarray, p_new: np.ndarray, p_ref: np.ndarray, counts: np.ndarray,
                cfg: dict[str, Any]) -> dict[str, float]:
    """AUC(new) - AUC(ref) on the same rows and the same resamples, with percentile interval."""
    a, b = Scored(y, p_new, 10), Scored(y, p_ref, 10)
    d = np.array([a.metrics(c)["auc"] - b.metrics(c)["auc"] for c in counts])
    lv = (1 - cfg["splits"]["interval_level"]) / 2
    return {"diff_auc_vs_reference": float(a.metrics()["auc"] - b.metrics()["auc"]),
            "diff_auc_lo": float(np.quantile(d, lv)), "diff_auc_hi": float(np.quantile(d, 1 - lv))}


def figures(cfg: dict[str, Any], ys, preds, met: pd.DataFrame) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from sklearn.calibration import calibration_curve
    from sklearn.metrics import precision_recall_curve, roc_curve

    y = ys["validation"]
    colors = dict(zip(preds, ["#000000", "#9aa5b1", "#e69f00", "#56b4e9", "#009e73", "#cc79a7"]))
    fig, axes = plt.subplots(1, 3, figsize=(17, 5.2))
    for name, pr in preds.items():
        p = pr["validation"]
        r = met[(met.model == name) & (met.split == "validation")].iloc[0]
        fpr, tpr, _ = roc_curve(y, p)
        axes[0].plot(fpr, tpr, color=colors[name], lw=1.3, label=f"{name} AUC {r.auc:.3f}")
        prec, rec, _ = precision_recall_curve(y, p)
        axes[1].plot(rec, prec, color=colors[name], lw=1.1, label=f"{name} PR-AUC {r.pr_auc:.3f}")
        fp, mp = calibration_curve(y, p, n_bins=10, strategy="quantile")
        axes[2].plot(mp * 100, fp * 100, "o-", color=colors[name], ms=3, lw=1, label=name)
    axes[0].plot([0, 1], [0, 1], ":", color="grey")
    axes[0].set(xlabel="False positive rate", ylabel="True positive rate (defaults caught)",
                title="ROC, validation (2016-08 → 2017-03)")
    axes[1].axhline(y.mean(), ls=":", color="grey")
    axes[1].set(xlabel="Recall of defaults", ylabel="Precision", title="Precision–recall, validation")
    lim = max(axes[2].get_xlim()[1], axes[2].get_ylim()[1])
    axes[2].plot([0, lim], [0, lim], ":", color="grey")
    vm = met[met.split == "validation"]
    axes[2].set(xlabel="Mean predicted PD (%)", ylabel="Observed default rate (%)",
                title=f"Uncalibrated: mean PD {vm.mean_pd.min()*100:.2f}–{vm.mean_pd.max()*100:.2f}% "
                      f"vs observed {vm.observed_rate.iloc[0]*100:.2f}%")
    for a in axes:
        a.legend(fontsize=7)
    fig.tight_layout()
    fig.savefig(F / "baseline_roc_pr_calibration.png", dpi=120)
    plt.close(fig)

    v = met[met.split == "validation"].set_index("model")
    fig, axes = plt.subplots(1, 2, figsize=(13, 4.5))
    for ax, k, lab in [(axes[0], "auc", "AUC"), (axes[1], "ks", "KS")]:
        order = v.sort_values(k).index
        ax.errorbar(v.loc[order, k], range(len(order)),
                    xerr=[v.loc[order, k] - v.loc[order, f"{k}_lo"], v.loc[order, f"{k}_hi"] - v.loc[order, k]],
                    fmt="o", color="#1f4e79", capsize=3)
        ax.set_yticks(range(len(order)), order)
        ax.set_xlabel(f"{lab} on validation (95% bootstrap interval)")
    best = v.auc.idxmax()
    fig.suptitle(f"Baselines on validation: {best} ranks best; scorecard AUC "
                 f"{v.loc['scorecard', 'auc']:.3f} is the benchmark to beat", fontsize=11)
    fig.tight_layout()
    fig.savefig(F / "baseline_model_comparison.png", dpi=120)
    plt.close(fig)

    imp = pd.read_csv(T / "baseline_permutation_importance.csv")
    fig, axes = plt.subplots(2, 3, figsize=(17, 9))
    for ax, (name, g) in zip(axes.flat, imp.groupby("model", sort=False)):
        g = g.head(12).iloc[::-1]
        ax.barh(g.feature, g.auc_drop * 100, color=colors[name] if name != "scorecard" else "#444")
        ax.set_title(name, fontsize=10)
        ax.set_xlabel("AUC drop when shuffled (×100), validation sample", fontsize=8)
        ax.tick_params(labelsize=7)
    imp["rank"] = imp.groupby("model").auc_drop.rank(ascending=False)
    top = imp[imp.model != "scorecard"].groupby("feature")["rank"].mean().nsmallest(4).index.tolist()
    fig.suptitle("Permutation importance (validation sample). Best mean rank across ML models: " + ", ".join(top),
                 fontsize=11)
    fig.tight_layout()
    fig.savefig(F / "baseline_feature_importance.png", dpi=120)
    plt.close(fig)


if __name__ == "__main__":
    run()
