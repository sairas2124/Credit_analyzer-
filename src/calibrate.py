"""Phase 7a: calibration. Fit on the calibration split, compare on validation.

For every Phase 5/6 model:
  * raw PDs on the calibration and validation splits (Phase 5 file; XGBoost scored here)
  * four calibrators fitted on the calibration split only:
      platt_pooled, isotonic_pooled, platt_term, isotonic_term
    A per-term calibrator is fitted only for a term holding >= calibration_min_defaults_per_stratum
    defaults; a stratum without one returns PD = NaN with calibration_status uncalibrated_stratum
    (never a pooled or neighbouring calibrator). Per-region calibrators are never fitted.
  * choice: lowest validation log loss; within tie_log_loss the simpler wins.
Reported on validation: Brier, ECE (10 equal-frequency bins), calibration slope and
calibration-in-the-large, with 95% bootstrap intervals, plus reliability by term, census region,
state and vintage for the models in calibration.assess_models.
The test split is never loaded.
"""
from __future__ import annotations

from typing import Any

import joblib
import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.isotonic import IsotonicRegression

from src.evaluate import bootstrap_counts, evaluate
from scipy.stats import norm

from src.data_loader import interim_path
from src.feature_engineering import load_raw, make_features
from src.splits import SPLITS_PARQUET
from src.preprocessing import MODELS, transform
from src.splits import wilson
from src.tune_xgb import dmatrix, load_booster
from src.utils import REPORTS, ROOT, load_config, log_stage, write_json

T, F = REPORTS / "tables", REPORTS / "figures"
PROC = ROOT / "data" / "processed"
SPLITS = ("validation", "calibration")
SIMPLICITY = ["platt_pooled", "platt_term", "isotonic_pooled", "isotonic_term"]

# US Census Bureau regions (fixed public classification), used for assessment only
CENSUS_REGION = {
    **dict.fromkeys(["CT", "ME", "MA", "NH", "RI", "VT", "NJ", "NY", "PA"], "Northeast"),
    **dict.fromkeys(["IL", "IN", "MI", "OH", "WI", "IA", "KS", "MN", "MO", "NE", "ND", "SD"], "Midwest"),
    **dict.fromkeys(["DE", "FL", "GA", "MD", "NC", "SC", "VA", "DC", "WV", "AL", "KY", "MS", "TN",
                     "AR", "LA", "OK", "TX"], "South"),
    **dict.fromkeys(["AZ", "CO", "ID", "MT", "NV", "NM", "UT", "WY", "AK", "CA", "HI", "OR", "WA"], "West"),
}


# ------------------------------------------------------------------ logistic fits
def logit(p: np.ndarray, clip: float = 1e-6) -> np.ndarray:
    p = np.clip(p, clip, 1 - clip)
    return np.log(p / (1 - p))


def sigmoid(z: np.ndarray) -> np.ndarray:
    return 1 / (1 + np.exp(-z))


def logistic_fit(x: np.ndarray, y: np.ndarray, w: np.ndarray | None = None, slope: bool = True,
                 iters: int = 50) -> tuple[float, float]:
    """Unpenalised weighted logistic regression y ~ a + b*x by Newton's method.
    slope=False fits a with b fixed at 1 (x as offset): calibration-in-the-large."""
    w = np.ones_like(x) if w is None else w
    a, b = 0.0, 1.0
    for _ in range(iters):
        p = sigmoid(a + b * x)
        r, v = w * (y - p), w * p * (1 - p)
        if slope:
            g = np.array([r.sum(), (r * x).sum()])
            H = np.array([[v.sum(), (v * x).sum()], [(v * x).sum(), (v * x * x).sum()]])
            step = np.linalg.solve(H, g)
            a, b = a + step[0], b + step[1]
        else:
            step = np.array([r.sum() / v.sum(), 0.0])
            a += step[0]
        if np.abs(step).max() < 1e-10:
            break
    return float(a), float(b)


def slope_citl(y: np.ndarray, p: np.ndarray, w: np.ndarray | None = None) -> dict[str, float]:
    x = logit(p)
    _, b = logistic_fit(x, y, w)
    a, _ = logistic_fit(x, y, w, slope=False)
    return {"cal_slope": b, "cal_intercept_itl": a}


# ------------------------------------------------------------------ calibrators
class Platt:
    def fit(self, p, y):
        self.a, self.b = logistic_fit(logit(p), y)
        return self

    def predict(self, p):
        return sigmoid(self.a + self.b * logit(p))


class Isotonic:
    def fit(self, p, y):
        self.m = IsotonicRegression(out_of_bounds="clip", y_min=0.0, y_max=1.0).fit(p, y)
        return self

    def predict(self, p):
        return self.m.predict(p)


class StratifiedCalibrator:
    """One calibrator per stratum value, fitted only where defaults >= min_defaults.
    stratum=None means pooled. Rows in a stratum without its own calibrator get NaN + status."""

    def __init__(self, method: str, stratum: str | None, min_defaults: int, clip: list[float]) -> None:
        self.method, self.stratum, self.min_defaults, self.clip = method, stratum, min_defaults, clip

    def _new(self):
        return Platt() if self.method == "platt" else Isotonic()

    def fit(self, p: np.ndarray, y: np.ndarray, s: np.ndarray | None = None) -> "StratifiedCalibrator":
        self.models, self.fit_counts = {}, {}
        keys = ["__all__"] if self.stratum is None else sorted(pd.unique(s))
        for k in keys:
            m = np.ones(len(p), bool) if self.stratum is None else (s == k)
            d = int(y[m].sum())
            self.fit_counts[k] = {"rows": int(m.sum()), "defaults": d}
            if d >= self.min_defaults:
                self.models[k] = self._new().fit(p[m], y[m])
        return self

    def predict(self, p: np.ndarray, s: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray]:
        out = np.full(len(p), np.nan)
        status = np.full(len(p), "uncalibrated_stratum", dtype=object)
        keys = np.full(len(p), "__all__", dtype=object) if self.stratum is None else s
        for k, m in self.models.items():
            idx = keys == k
            out[idx] = np.clip(m.predict(p[idx]), *self.clip)
            status[idx] = "calibrated"
        return out, status


# ------------------------------------------------------------------ data
def load_context(cfg: dict[str, Any]) -> dict[str, pd.DataFrame]:
    """Strata and economics columns for validation and calibration rows (ordered by id)."""
    raw = interim_path(cfg, "hf_lc_accepted")
    import duckdb
    extra = duckdb.sql(f"""SELECT s.id, r.addr_state FROM '{raw}' r JOIN '{SPLITS_PARQUET}' s
                           ON TRY_CAST(r.id AS BIGINT) = s.id WHERE s.split_oot IN ('validation', 'calibration')""").df()
    out = {}
    for s in SPLITS:
        f = make_features(load_raw([s], cfg, "core_plus_lender"), cfg)
        f = f.merge(extra, on="id", how="left")
        f["census_region"] = f.addr_state.map(CENSUS_REGION).fillna("unknown")
        f["vintage"] = f.issue_month_idx.map(lambda i: f"{int(i) // 12}-{int(i) % 12 + 1:02d}")
        f["term_stratum"] = f.term.astype(int).astype(str) + "m"
        out[s] = f.sort_values("id").reset_index(drop=True)
    return out


def raw_predictions(cfg: dict[str, Any], ctx: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Long table id, split, model, pd_raw for both splits; XGBoost scored from saved models."""
    p5 = pd.read_parquet(PROC / "predictions_phase5.parquet")[["id", "split", "model", "pd_raw"]]
    pipe = joblib.load(MODELS / "preprocessing_core.joblib")
    seed = cfg["seeds"]["final_model_seeds"][0]
    rows = [p5]
    for name in ("xgb_monotone", "xgb_unconstrained"):
        b = load_booster(MODELS / f"{name}_core_seed{seed}.ubj")
        for s in SPLITS:
            X = transform(pipe, ctx[s], cfg, "core").astype(np.float32)
            rows.append(pd.DataFrame({"id": ctx[s].id.values, "split": s, "model": name,
                                      "pd_raw": b.predict(dmatrix(X, ctx[s].default_12m.values))}))
    out = pd.concat(rows, ignore_index=True)
    # Phase 6 validation predictions must match the saved file exactly (same model, same rows)
    p6 = pd.read_parquet(PROC / "predictions_phase6.parquet").set_index("id")
    for name in ("xgb_monotone", "xgb_unconstrained"):
        v = out[(out.model == name) & (out.split == "validation")].set_index("id").pd_raw
        assert np.allclose(v.values, p6.loc[v.index, name].values, atol=1e-6)
    return out


# ------------------------------------------------------------------ run
def run() -> None:
    cfg = load_config()
    c = cfg["calibration"]
    min_d = cfg["regulatory_mode"]["governance"]["calibration_min_defaults_per_stratum"]
    with log_stage("calibrate:load"):
        ctx = load_context(cfg)
        preds = raw_predictions(cfg, ctx)
    y = {s: ctx[s].default_12m.astype(int).values for s in SPLITS}
    term = {s: ctx[s].term_stratum.values for s in SPLITS}
    counts = bootstrap_counts(len(y["validation"]), cfg["evaluation"]["bootstrap_resamples"], cfg["seeds"]["global"])

    rows, chosen, out_preds, cal_objs = [], {}, [], {}
    with log_stage("calibrate:fit"):
        for model, g in preds.groupby("model", sort=False):
            p = {s: g[g.split == s].set_index("id").pd_raw.reindex(ctx[s].id).values for s in SPLITS}
            assert not any(np.isnan(v).any() for v in p.values())
            variants = {}
            for method in c["methods"]:
                for strat in c["strata"]:
                    name = f"{method}_{strat}"
                    cal = StratifiedCalibrator(method, None if strat == "pooled" else "term", min_d, c["pd_clip"])
                    cal.fit(p["calibration"], y["calibration"], None if strat == "pooled" else term["calibration"])
                    pv, st = cal.predict(p["validation"], None if strat == "pooled" else term["validation"])
                    ok = st == "calibrated"
                    m = evaluate(y["validation"][ok], pv[ok], cfg)
                    variants[name] = (cal, m)
                    rows.append({"model": model, "calibrator": name, "uncalibrated_rows": int((~ok).sum()),
                                 "fit_strata": str(cal.fit_counts), **m, **slope_citl(y["validation"][ok], pv[ok])})
            raw = evaluate(y["validation"], p["validation"], cfg)
            rows.append({"model": model, "calibrator": "none (raw)", "uncalibrated_rows": 0, **raw,
                         **slope_citl(y["validation"], p["validation"])})
            best_ll = min(v[1]["log_loss"] for v in variants.values())
            pick = next(n for n in SIMPLICITY if variants[n][1]["log_loss"] <= best_ll + c["tie_log_loss"])
            chosen[model] = pick
            cal_objs[model] = variants[pick][0]
            strat_v = None if pick.endswith("pooled") else term
            for s in SPLITS:
                pc, st = variants[pick][0].predict(p[s], None if strat_v is None else strat_v[s])
                out_preds.append(pd.DataFrame({"id": ctx[s].id.values, "split": s, "model": model,
                                               "default_12m": y[s], "pd_raw": p[s], "pd_cal": pc,
                                               "calibration_status": st}))
    comp = pd.DataFrame(rows)
    comp["chosen"] = [chosen[m] == k for m, k in zip(comp.model, comp.calibrator)]
    comp.to_csv(T / "calibration_comparison.csv", index=False)
    cp = pd.concat(out_preds, ignore_index=True)
    cp.to_parquet(PROC / "predictions_phase7.parquet", index=False)
    joblib.dump({"chosen": chosen, "calibrators": cal_objs}, MODELS / "calibrators_phase7.joblib")

    # ---- chosen calibrator on validation, with bootstrap intervals ---------------------------
    with log_stage("calibrate:metrics"):
        lv = (1 - cfg["splits"]["interval_level"]) / 2
        mrows = []
        for model, g in cp[cp.split == "validation"].groupby("model", sort=False):
            pc = g.pd_cal.values
            m = evaluate(y["validation"], pc, cfg, counts)
            sc = slope_citl(y["validation"], pc)
            boots = np.array([[*slope_citl(y["validation"], pc, w).values()] for w in counts])
            sc.update({"cal_slope_lo": float(np.quantile(boots[:, 0], lv)), "cal_slope_hi": float(np.quantile(boots[:, 0], 1 - lv)),
                       "cal_intercept_itl_lo": float(np.quantile(boots[:, 1], lv)),
                       "cal_intercept_itl_hi": float(np.quantile(boots[:, 1], 1 - lv))})
            lo, hi = c["slope_target"]
            mrows.append({"model": model, "calibrator": chosen[model], **m, **sc,
                          "slope_in_target": lo <= sc["cal_slope"] <= hi,
                          "nepal_pd_floor_binds_share": float((pc < cfg["regulatory_mode"]["modes"]["nepal_nfrs9"]["pd"]["floor"]).mean())})
        met = pd.DataFrame(mrows)
        met.to_csv(REPORTS / "calibration_metrics.csv", index=False)

    with log_stage("calibrate:strata"):
        strata = stratum_report(cp, ctx, cfg)
        strata.to_csv(REPORTS / "calibration_by_stratum.csv", index=False)
    figures(cp, ctx, met, strata, cfg)
    write_json(T / "calibration_choice.json", {"rule": "lowest validation log loss; ties -> simpler",
                                              "chosen": chosen, "min_defaults_per_stratum": min_d,
                                              "fit_counts": {m: cal_objs[m].fit_counts for m in cal_objs}})
    show = comp[comp.model.isin(c["assess_models"])][["model", "calibrator", "log_loss", "brier", "ece", "auc",
                                                       "cal_slope", "cal_intercept_itl", "mean_pd", "observed_rate", "chosen"]]
    print(show.round(5).to_string(index=False))
    print(met[["model", "calibrator", "auc", "log_loss", "brier", "ece", "ece_lo", "ece_hi", "cal_slope", "cal_slope_lo",
               "cal_slope_hi", "cal_intercept_itl", "mean_pd", "observed_rate", "slope_in_target",
               "nepal_pd_floor_binds_share"]].round(4).to_string(index=False))


def stratum_report(cp: pd.DataFrame, ctx: dict[str, pd.DataFrame], cfg: dict[str, Any]) -> pd.DataFrame:
    c = cfg["calibration"]
    v = ctx["validation"][["id", "term_stratum", "census_region", "addr_state", "vintage"]]
    rows = []
    for model in c["assess_models"]:
        g = cp[(cp.split == "validation") & (cp.model == model)].merge(v, on="id")
        for dim, col in [("product (term)", "term_stratum"), ("census region", "census_region"),
                         ("state", "addr_state"), ("vintage (issue month)", "vintage")]:
            for k, h in g.groupby(col):
                yy, pp = h.default_12m.values, h.pd_cal.values
                ok = ~np.isnan(pp)
                d = int(yy.sum())
                lo, hi = wilson(d, len(yy), norm.ppf(0.5 + cfg["splits"]["interval_level"] / 2))
                r = {"model": model, "dimension": dim, "stratum": k, "loans": len(yy), "defaults": d,
                     "mean_pd": float(np.nanmean(pp)), "observed_rate": d / len(yy), "observed_lo": lo, "observed_hi": hi,
                     "observed_minus_pd_pp": 100 * (d / len(yy) - np.nanmean(pp)),
                     "mean_pd_inside_observed_interval": bool(lo <= np.nanmean(pp) <= hi),
                     "calibration_status": "calibrated" if ok.all() else "uncalibrated_stratum"}
                if d >= c["slope_min_defaults"]:
                    from src.evaluate import Scored
                    r["ece"] = Scored(yy[ok], pp[ok], 10).metrics()["ece"]
                    r.update(slope_citl(yy[ok], pp[ok]))
                rows.append(r)
    return pd.DataFrame(rows)


def figures(cp, ctx, met, strata, cfg) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from sklearn.calibration import calibration_curve

    v = cp[cp.split == "validation"]
    fig, axes = plt.subplots(1, 2, figsize=(14, 5.4))
    pal = ["#000000", "#9aa5b1", "#e69f00", "#56b4e9", "#009e73", "#cc79a7", "#d55e00", "#0072b2"]
    for col, (model, g) in zip(pal, v.groupby("model", sort=False)):
        for ax, which in zip(axes, ["pd_raw", "pd_cal"]):
            fp, mp = calibration_curve(g.default_12m, g[which], n_bins=10, strategy="quantile")
            ax.plot(mp * 100, fp * 100, "o-", ms=3, lw=1, color=col, label=model)
    lim = 14
    for ax, t in zip(axes, ["Before calibration", "After the chosen calibrator (fitted on calibration split)"]):
        ax.plot([0, lim], [0, lim], ":", color="grey")
        ax.set(xlim=(0, lim), ylim=(0, lim), xlabel="Mean predicted PD (%)", ylabel="Observed 12-month default rate (%)",
               title=t)
        ax.legend(fontsize=7)
    s = met.set_index("model")
    fig.suptitle(f"Validation reliability, deciles. Calibration slope after calibration: "
                 f"{s.cal_slope.min():.2f}–{s.cal_slope.max():.2f}; mean PD {s.mean_pd.min()*100:.2f}–{s.mean_pd.max()*100:.2f}% "
                 f"vs observed {s.observed_rate.iloc[0]*100:.2f}%", fontsize=10)
    fig.tight_layout()
    fig.savefig(F / "calibration_reliability_overall.png", dpi=120)
    plt.close(fig)

    for model in cfg["calibration"]["assess_models"]:
        st = strata[strata.model == model]
        fig, axes = plt.subplots(1, 3, figsize=(17, 5))
        for ax, dim in zip(axes, ["product (term)", "census region", "vintage (issue month)"]):
            d = st[st.dimension == dim]
            x = np.arange(len(d))
            ax.errorbar(x, d.observed_rate * 100, yerr=[(d.observed_rate - d.observed_lo).clip(lower=0) * 100,
                                                       (d.observed_hi - d.observed_rate).clip(lower=0) * 100],
                        fmt="o", color="#1f4e79", capsize=3, label="observed (95% Wilson)")
            ax.scatter(x, d.mean_pd * 100, marker="_", s=300, color="#e69f00", label="mean calibrated PD")
            ax.set_xticks(x, [f"{k}\n{int(n):,} d" for k, n in zip(d.stratum, d.defaults)], fontsize=7,
                          rotation=0 if len(d) < 6 else 45)
            ax.set(title=dim, ylabel="12-month default rate (%)")
            ax.legend(fontsize=7)
        inside = st[st.dimension != "state"].mean_pd_inside_observed_interval
        fig.suptitle(f"{model}: calibrated PD vs observed on validation by stratum "
                     f"({int(inside.sum())} of {len(inside)} strata have mean PD inside the observed interval)", fontsize=10)
        fig.tight_layout()
        fig.savefig(F / f"calibration_by_stratum_{model}.png", dpi=120)
        plt.close(fig)


if __name__ == "__main__":
    # import from the package so pickled calibrators reference src.calibrate, not __main__ (see Phase 4 bug)
    from src.calibrate import run as _run
    _run()
