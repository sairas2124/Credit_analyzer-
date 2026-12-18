"""Phase 7b: LGD estimate, break-even cut-off, risk bands, cut-off analysis, margin of safety.

Economics (configs/default.yaml -> economics), per unit of exposure over 12 months:
    expected profit = (1 - PD) * margin - PD * LGD     =>   break-even PD = margin / (margin + LGD)
  * LGD is estimated from recoveries on TRAIN defaults (lgd_ead_target_only columns, Phase 1):
        LGD = 1 - sum(recoveries - collection_recovery_fee) / sum(funded_amnt - total_rec_prncp)
    It excludes unpaid interest and is a portfolio mean, not a loan-level model (Phase 8A).
  * margin is an ASSUMPTION (config), shown with a sensitivity table.
Bands: High = PD > break-even. The approved range is cut into Low / Medium at the median
calibrated PD of approved calibration-split applicants; the brief's checks (>= 10% share, rising
default rates with non-overlapping bootstrap intervals) are run on validation.
Margin of safety: approve only if PD <= break-even / (1 + m) and affordability allows; m is the
smallest grid value whose approved calibration-split book keeps expected profit >= 0 under the
hypothetical severe scenario (every PD x severe_pd_multiplier).
Every metric at a cut-off carries a 95% bootstrap interval (1,000 resamples). Test is never loaded.
"""
from __future__ import annotations

from typing import Any

import duckdb
import numpy as np
import pandas as pd

from src.affordability import affordability
from src.calibrate import load_context
from src.data_loader import interim_path
from src.evaluate import bootstrap_counts
from src.splits import SPLITS_PARQUET
from src.utils import REPORTS, ROOT, load_config, log_stage, write_json

T, F = REPORTS / "tables", REPORTS / "figures"
PROC = ROOT / "data" / "processed"


# ------------------------------------------------------------------ economics
def estimate_lgd(cfg: dict[str, Any]) -> tuple[float, pd.DataFrame]:
    raw = interim_path(cfg, "hf_lc_accepted")
    q = f"""SELECT s.issue_month_idx // 12 AS issue_year, count(*) AS defaults,
              sum(r.funded_amnt - r.total_rec_prncp) AS ead_at_default,
              sum(r.recoveries - r.collection_recovery_fee) AS net_recoveries
            FROM '{raw}' r JOIN '{SPLITS_PARQUET}' s ON TRY_CAST(r.id AS BIGINT) = s.id
            WHERE s.split_oot = 'train' AND s.default_12m = 1 GROUP BY 1 ORDER BY 1"""
    t = duckdb.sql(q).df()
    t["lgd"] = 1 - t.net_recoveries / t.ead_at_default
    pooled = float(1 - t.net_recoveries.sum() / t.ead_at_default.sum())
    t = pd.concat([t, pd.DataFrame([{"issue_year": "pooled", "defaults": t.defaults.sum(),
                                     "ead_at_default": t.ead_at_default.sum(),
                                     "net_recoveries": t.net_recoveries.sum(), "lgd": pooled}])])
    return pooled, t


def break_even(margin: float, lgd: float) -> float:
    return margin / (margin + lgd)


def score(pd_: np.ndarray, cfg: dict[str, Any]) -> np.ndarray:
    s = cfg["score"]
    factor = s["pdo"] / np.log(2)
    offset = s["base_score"] - factor * np.log(s["base_odds"])
    return offset + factor * np.log((1 - pd_) / pd_)


# ------------------------------------------------------------------ decision metrics
def decision_stats(y: np.ndarray, decline: np.ndarray, amt: np.ndarray, pd_: np.ndarray, margin: float,
                   lgd: float, w: np.ndarray | None = None) -> dict[str, float]:
    """Metrics of a decline rule. 'Positive' = default; a declined default is a true positive."""
    w = np.ones(len(y)) if w is None else w
    app = ~decline
    tp = np.sum(w * (decline & (y == 1))); fp = np.sum(w * (decline & (y == 0)))
    fn = np.sum(w * (app & (y == 1))); tn = np.sum(w * (app & (y == 0)))
    n = tp + fp + fn + tn
    prec = tp / (tp + fp) if tp + fp else np.nan
    rec = tp / (tp + fn) if tp + fn else np.nan
    wa = w * amt
    realised = np.sum(wa * app * ((1 - y) * margin - y * lgd)) / np.sum(wa)
    expected = np.sum(wa * app * ((1 - pd_) * margin - pd_ * lgd)) / np.sum(wa)
    return {"approval_rate": (tn + fn) / n, "bad_rate_approved": fn / (tn + fn) if tn + fn else np.nan,
            "recall_defaults": rec, "precision_defaults": prec,
            "f1_defaults": 2 * prec * rec / (prec + rec) if prec and rec else np.nan,
            "tp_declined_defaults": tp, "fp_declined_goods": fp, "fn_approved_defaults": fn, "tn_approved_goods": tn,
            "realised_profit_per_unit": realised, "expected_profit_per_unit": expected}


def with_interval(y, decline, amt, pd_, margin, lgd, counts, level) -> dict[str, float]:
    point = decision_stats(y, decline, amt, pd_, margin, lgd)
    boots = pd.DataFrame([decision_stats(y, decline, amt, pd_, margin, lgd, c) for c in counts])
    a = (1 - level) / 2
    out = dict(point)
    for k in ["approval_rate", "bad_rate_approved", "recall_defaults", "precision_defaults", "f1_defaults",
              "realised_profit_per_unit", "expected_profit_per_unit"]:
        out[f"{k}_lo"], out[f"{k}_hi"] = float(boots[k].quantile(a)), float(boots[k].quantile(1 - a))
    return out


def rate_interval(y: np.ndarray, m: np.ndarray, counts: np.ndarray, level: float) -> tuple[float, float]:
    num, den = counts[:, m] @ y[m], counts[:, m].sum(axis=1)
    r = num / den
    a = (1 - level) / 2
    return float(np.quantile(r, a)), float(np.quantile(r, 1 - a))


# ------------------------------------------------------------------ run
def run() -> None:
    cfg = load_config()
    e, lvl = cfg["economics"], cfg["splits"]["interval_level"]
    with log_stage("cutoff:load"):
        lgd, lgd_tab = estimate_lgd(cfg)
        lgd_tab.to_csv(T / "lgd_estimate.csv", index=False)
        margin = e["margin"]["value"]
        be = break_even(margin, lgd)
        ctx = load_context(cfg)
        for s in ctx:
            ctx[s] = pd.concat([ctx[s], affordability(ctx[s], cfg["affordability"])], axis=1)
        cp = pd.read_parquet(PROC / "predictions_phase7.parquet")
        counts = {s: bootstrap_counts(len(ctx[s]), cfg["evaluation"]["bootstrap_resamples"], cfg["seeds"]["global"])
                  for s in ctx}
    models = list(cp.model.unique())

    def frame(model: str, split: str) -> pd.DataFrame:
        g = cp[(cp.model == model) & (cp.split == split)].set_index("id")
        d = ctx[split][["id", "default_12m", "loan_amnt", "affordability_status"]].copy()
        d["pd"] = g.pd_cal.reindex(d.id).values
        assert d.pd.notna().all(), f"{model}/{split}: uncalibrated rows reached the cut-off"
        return d

    band_rows, cut_rows, metric_rows, mos_rows, bandcal_rows = [], [], [], [], []
    with log_stage("cutoff:bands_and_curves"):
        for model in models:
            cal, val = frame(model, "calibration"), frame(model, "validation")
            y, p, amt = val.default_12m.values.astype(int), val.pd.values, val.loan_amnt.values.astype(float)
            # bands: boundary from the calibration split, checks on validation
            lm = float(np.median(cal.pd[cal.pd <= be]))
            band = np.where(p > be, "High", np.where(p > lm, "Medium", "Low"))
            prev_hi = None
            for b, lo_pd, hi_pd in [("Low", 0.0, lm), ("Medium", lm, be), ("High", be, 1.0)]:
                m = band == b
                r = y[m].mean()
                lo, hi = rate_interval(y, m, counts["validation"], lvl)
                band_rows.append({"model": model, "band": b, "pd_from": lo_pd, "pd_to": hi_pd,
                                  "score_from": float(score(np.array([min(hi_pd, 1 - 1e-9)]), cfg)[0]) if hi_pd < 1 else -np.inf,
                                  "score_to": float(score(np.array([max(lo_pd, 1e-9)]), cfg)[0]) if lo_pd > 0 else np.inf,
                                  "validation_share": m.mean(), "loans": int(m.sum()), "defaults": int(y[m].sum()),
                                  "default_rate": r, "default_rate_lo": lo, "default_rate_hi": hi,
                                  "mean_pd": p[m].mean(),
                                  "share_ok": bool(m.mean() >= e["bands"]["min_share"]) if b != "High" else None,
                                  "rises_and_separates": None if prev_hi is None else bool(lo > prev_hi)})
                bandcal_rows.append({"model": model, "band": b, "loans": int(m.sum()), "defaults": int(y[m].sum()),
                                     "mean_pd": p[m].mean(), "observed_rate": r, "observed_lo": lo, "observed_hi": hi,
                                     "mean_pd_inside_observed_interval": bool(lo <= p[m].mean() <= hi)})
                prev_hi = hi
            # approval-rate curve on validation
            order = np.sort(p)
            for ar in np.round(np.arange(0.05, 1.0001, 0.01), 2):
                thr = order[min(int(np.ceil(ar * len(p))) - 1, len(p) - 1)]
                cut_rows.append({"model": model, "target_approval_rate": ar, "pd_threshold": thr,
                                 **decision_stats(y, p > thr, amt, p, margin, lgd)})
            # metrics at the economics cut-off and at the fixed approval rate, with intervals
            thr80 = order[int(np.ceil(e["fixed_approval_rate"] * len(p))) - 1]
            for name, thr in [("break_even", be), (f"fixed_approval_{e['fixed_approval_rate']}", thr80)]:
                metric_rows.append({"model": model, "cutoff": name, "pd_threshold": thr,
                                    **with_interval(y, p > thr, amt, p, margin, lgd, counts["validation"], lvl)})
            # margin of safety on the calibration split
            mos_rows += margin_of_safety(model, cal, be, margin, lgd, cfg)
    bands = pd.DataFrame(band_rows)
    bands.to_csv(REPORTS / "bands.csv", index=False)
    pd.DataFrame(cut_rows).to_csv(REPORTS / "cutoff_analysis.csv", index=False)
    met = pd.DataFrame(metric_rows)
    met.to_csv(T / "cutoff_metrics.csv", index=False)
    pd.DataFrame(bandcal_rows).to_csv(T / "calibration_by_band.csv", index=False)
    mos = pd.DataFrame(mos_rows)
    mos.to_csv(T / "margin_of_safety_tradeoff.csv", index=False)
    chosen = choose_margin(mos, cfg)
    chosen.to_csv(T / "margin_of_safety.csv", index=False)
    sens = be_sensitivity(cp, ctx, lgd, cfg)
    sens.to_csv(T / "break_even_sensitivity.csv", index=False)
    write_json(T / "economics.json", {
        "margin": margin, "margin_flag": e["margin"]["flag"], "lgd_estimated": lgd, "lgd_method": e["lgd"]["method"],
        "lgd_note": "portfolio mean on train defaults; excludes unpaid interest; NRB minimum 45% not binding",
        "break_even_pd": be, "break_even_score": float(score(np.array([be]), cfg)[0]),
        "severe_pd_multiplier": e["margin_of_safety"]["severe_pd_multiplier"], "severe_flag": e["margin_of_safety"]["severe_flag"]})
    figures(cp, bands, met, mos, chosen, be, cfg)

    print(f"LGD {lgd:.4f} | margin {margin} (assumption) | break-even PD {be:.4f} | score {score(np.array([be]), cfg)[0]:.1f}")
    show = ["xgb_monotone", "xgb_unconstrained", "scorecard", "lightgbm"]
    print(bands[bands.model.isin(show)][["model", "band", "pd_from", "pd_to", "score_from", "score_to", "validation_share",
                                         "defaults", "default_rate", "default_rate_lo", "default_rate_hi", "share_ok",
                                         "rises_and_separates"]].round(4).to_string(index=False))
    print(met[["model", "cutoff", "pd_threshold", "approval_rate", "bad_rate_approved", "recall_defaults", "recall_defaults_lo",
               "recall_defaults_hi", "precision_defaults", "f1_defaults", "realised_profit_per_unit",
               "realised_profit_per_unit_lo", "realised_profit_per_unit_hi", "expected_profit_per_unit"]].round(4).to_string(index=False))
    print(chosen.round(4).to_string(index=False))
    print(sens.round(4).to_string(index=False))


def policy_decisions(pd_: np.ndarray, aff: np.ndarray, be: float, m: float) -> np.ndarray:
    """approve / refer / decline under the margin-of-safety rule (OOD flag: not available until Phase 8A)."""
    approve_line = be / (1 + m)
    dec = np.full(len(pd_), "approve", dtype=object)
    dec[(aff == "stretched") | (aff == "not_assessable")] = "refer"
    dec[(pd_ > approve_line) & (pd_ <= be)] = "refer"
    dec[(pd_ > be) | (aff == "unaffordable")] = "decline"
    return dec


def margin_of_safety(model: str, cal: pd.DataFrame, be: float, margin: float, lgd: float,
                     cfg: dict[str, Any]) -> list[dict[str, Any]]:
    ms = cfg["economics"]["margin_of_safety"]
    p, y = cal.pd.values, cal.default_12m.values.astype(int)
    amt, aff = cal.loan_amnt.values.astype(float), cal.affordability_status.values
    rows = []
    for k in sorted({ms["severe_pd_multiplier"], 1.22, 1.5, 3.0}):
        for m in ms["grid"]:
            d = policy_decisions(p, aff, be, m)
            a = d == "approve"
            if not a.any():
                continue                      # nothing approved: no book to measure
            wa = amt[a]
            ps = np.minimum(1.0, p[a] * k)
            rows.append({"model": model, "severe_pd_multiplier": k, "is_configured_multiplier": k == ms["severe_pd_multiplier"],
                         "margin_of_safety": m, "approve_pd_max": be / (1 + m),
                         "approval_rate": a.mean(), "refer_rate": (d == "refer").mean(), "decline_rate": (d == "decline").mean(),
                         "approved_loans": int(a.sum()), "approved_defaults": int(y[a].sum()),
                         "bad_rate_approved": y[a].mean() if a.any() else np.nan,
                         "expected_loss_rate_base": float(np.sum(wa * p[a] * lgd) / wa.sum()),
                         "expected_loss_rate_severe": float(np.sum(wa * ps * lgd) / wa.sum()),
                         "expected_profit_base": float(np.sum(wa * ((1 - p[a]) * margin - p[a] * lgd)) / wa.sum()),
                         "expected_profit_severe": float(np.sum(wa * ((1 - ps) * margin - ps * lgd)) / wa.sum()),
                         "realised_profit": float(np.sum(wa * ((1 - y[a]) * margin - y[a] * lgd)) / wa.sum()),
                         "approved_exposure_share": float(wa.sum() / amt.sum())})
    return rows


def choose_margin(mos: pd.DataFrame, cfg: dict[str, Any]) -> pd.DataFrame:
    out = []
    for (model, k), g in mos.groupby(["model", "severe_pd_multiplier"]):
        ok = g[g.expected_profit_severe >= 0]
        r = ok.iloc[0] if len(ok) else g.iloc[-1]
        out.append({"model": model, "severe_pd_multiplier": k, "is_configured_multiplier": bool(r.is_configured_multiplier),
                    "margin_of_safety": r.margin_of_safety if len(ok) else np.nan,
                    "budget_met_in_grid": bool(len(ok)), "approve_pd_max": r.approve_pd_max,
                    "approval_rate": r.approval_rate, "refer_rate": r.refer_rate, "decline_rate": r.decline_rate,
                    "bad_rate_approved": r.bad_rate_approved, "expected_profit_severe": r.expected_profit_severe,
                    "expected_profit_base": r.expected_profit_base})
    return pd.DataFrame(out)


def be_sensitivity(cp: pd.DataFrame, ctx, lgd: float, cfg: dict[str, Any]) -> pd.DataFrame:
    rows = []
    for mg in cfg["economics"]["margin"]["sensitivity"]:
        for l in (lgd, cfg["economics"]["lgd"]["fallback_value"]):
            be = break_even(mg, l)
            r = {"margin": mg, "lgd": l, "break_even_pd": be, "break_even_score": float(score(np.array([be]), cfg)[0])}
            for model in ("xgb_monotone", "xgb_unconstrained", "scorecard"):
                v = cp[(cp.model == model) & (cp.split == "validation")]
                r[f"approval_rate_{model}"] = float((v.pd_cal <= be).mean())
            rows.append(r)
    return pd.DataFrame(rows)


def figures(cp, bands, met, mos, chosen, be, cfg) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    cut = pd.read_csv(REPORTS / "cutoff_analysis.csv")
    pal = dict(zip(cp.model.unique(), ["#000000", "#9aa5b1", "#e69f00", "#56b4e9", "#009e73", "#cc79a7", "#d55e00", "#0072b2"]))
    fig, axes = plt.subplots(1, 2, figsize=(15, 5.4))
    for model, g in cut.groupby("model", sort=False):
        axes[0].plot(g.approval_rate * 100, g.bad_rate_approved * 100, color=pal[model], lw=1.2, label=model)
        axes[1].plot(g.approval_rate * 100, g.realised_profit_per_unit * 100, color=pal[model], lw=1.2, label=model)
        r = met[(met.model == model) & (met.cutoff == "break_even")].iloc[0]
        axes[0].scatter(r.approval_rate * 100, r.bad_rate_approved * 100, color=pal[model], s=25, zorder=3)
        axes[1].scatter(r.approval_rate * 100, r.realised_profit_per_unit * 100, color=pal[model], s=25, zorder=3)
    axes[0].set(xlabel="Approval rate (%)", ylabel="12-month default rate among approved (%)",
                title="Approval rate vs bad rate (validation); dots = break-even cut-off")
    axes[1].axhline(0, color="grey", lw=0.8)
    axes[1].set(xlabel="Approval rate (%)", ylabel="Realised 12-month profit per unit of all applied exposure (%)",
                title=f"Profit under the ASSUMED margin; break-even PD {be*100:.2f}%")
    for a in axes:
        a.legend(fontsize=7)
    fig.tight_layout()
    fig.savefig(F / "cutoff_approval_vs_badrate.png", dpi=120)
    plt.close(fig)

    show = cfg["calibration"]["assess_models"]
    fig, axes = plt.subplots(1, 2, figsize=(15, 5))
    for i, model in enumerate(show):
        b = bands[bands.model == model]
        x = np.arange(3) + (i - 1) * 0.22
        axes[0].bar(x, b.default_rate * 100, width=0.2, color=pal[model], label=model,
                    yerr=[(b.default_rate - b.default_rate_lo) * 100, (b.default_rate_hi - b.default_rate) * 100], capsize=3)
        g = mos[(mos.model == model) & mos.is_configured_multiplier]
        axes[1].plot(g.approval_rate * 100, g.expected_profit_severe * 100, "o-", ms=3, color=pal[model], label=model)
        c = chosen[(chosen.model == model) & chosen.is_configured_multiplier].iloc[0]
        axes[1].scatter(c.approval_rate * 100, c.expected_profit_severe * 100, s=80, facecolors="none",
                        edgecolors=pal[model], lw=1.5)
    axes[0].set_xticks(np.arange(3), ["Low", "Medium", "High"])
    axes[0].set(ylabel="Observed default rate, validation (%)", title="Risk bands: default rate with 95% bootstrap interval")
    axes[1].axhline(0, color="grey", lw=0.8)
    k = cfg["economics"]["margin_of_safety"]["severe_pd_multiplier"]
    axes[1].set(xlabel="Approval rate (%), calibration split", ylabel="Expected profit of approved book, severe scenario (%)",
                title=f"Margin of safety, HYPOTHETICAL severe (PD × {k})\ncircle = smallest margin m keeping severe profit ≥ 0")
    for a in axes:
        a.legend(fontsize=7)
    fig.tight_layout()
    fig.savefig(F / "bands_and_margin_of_safety.png", dpi=120)
    plt.close(fig)


if __name__ == "__main__":
    run()
