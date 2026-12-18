"""Phase 9: the ONE opening of the test set (CLAUDE.md rule 5).

Every model is frozen before this runs: the six Phase 5 models and the two XGBoost settings are
refitted on the train split with their fixed settings (Phase 8 showed this reproduces Phase 5/6
exactly), the Phase 7 calibrators are loaded, and the cut-off, bands and margin of safety come
from Phase 7 files. Before any test label is used, the same fitted models re-score the calibration
split and must match the Phase 7 predictions (max |diff| < 1e-6); otherwise the run stops.

Writes data/processed/test_predictions.parquet (every model's test PD with the label; later steps
read ONLY this file for test labels), reports/final_test.json, reports/final_test_metrics.csv,
reports/tables/final_test_*.csv, and the test-open log reports/test_open_log.json.

Modes:
  --dry-run    identical pipeline, but the calibration split stands in for the test split; writes to
               the scratch folder given by --out; no test row is read.
  (default)    the opening. Refused if reports/test_open_log.json already exists.
  --reproduce  for `make reproduce`: re-runs and asserts the saved test predictions are reproduced,
               then appends a 'reproduction' entry to the log. Never a second analysis.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

import duckdb
import joblib
import numpy as np
import pandas as pd

from src.affordability import affordability
from src.backtest import MODEL_ORDER, fit_predict
from src.calibrate import CENSUS_REGION, slope_citl
from src.cutoff import break_even, decision_stats, policy_decisions, score
from src.data_loader import interim_path
from src.evaluate import Scored, bootstrap_counts, evaluate
from src.feature_engineering import load_raw, make_features
from src.preprocessing import MODELS
from src.splits import SPLITS_PARQUET
from src.utils import REPORTS, ROOT, git_commit, load_config, log_stage, utc_now, write_json

T = REPORTS / "tables"
PROC = ROOT / "data" / "processed"
OPEN_LOG = REPORTS / "test_open_log.json"
TEST_PRED = PROC / "test_predictions.parquet"


def context(df: pd.DataFrame, split: str, cfg: dict[str, Any], allow_test: bool) -> pd.DataFrame:
    """Strata and affordability columns (core_plus_lender for installment), aligned to df.id."""
    plus = make_features(load_raw([split], cfg, "core_plus_lender", allow_test=allow_test), cfg)
    st = duckdb.sql(f"""SELECT s.id, r.addr_state FROM '{interim_path(cfg, "hf_lc_accepted")}' r
                        JOIN '{SPLITS_PARQUET}' s ON TRY_CAST(r.id AS BIGINT) = s.id
                        WHERE s.split_oot = '{split}'""").df()
    c = plus.merge(st, on="id", how="left").set_index("id").reindex(df.id)
    out = pd.DataFrame({"id": df.id.values, "issue_month_idx": df.issue_month_idx.values,
                        "default_12m": df.default_12m.astype(int).values, "loan_amnt": c.loan_amnt.values,
                        "term_stratum": c.term.astype(int).astype(str).values + "m",
                        "census_region": c.addr_state.map(CENSUS_REGION).fillna("unknown").values,
                        "annual_inc": c.annual_inc.values})
    out["vintage"] = out.issue_month_idx.map(lambda i: f"{int(i) // 12}-{int(i) % 12 + 1:02d}")
    out["affordability_status"] = affordability(c.reset_index(drop=True), cfg["affordability"])["affordability_status"].values
    return out


def calibrated(raw: dict[str, np.ndarray], ctx: pd.DataFrame) -> pd.DataFrame:
    cal = joblib.load(MODELS / "calibrators_phase7.joblib")
    rows = []
    for m in MODEL_ORDER:
        c = cal["calibrators"][m]
        p, st = c.predict(raw[m], None if c.stratum is None else ctx.term_stratum.values)
        rows.append(pd.DataFrame({"id": ctx.id.values, "model": m, "calibrator": cal["chosen"][m], "pd_raw": raw[m],
                                  "pd_cal": p, "calibration_status": st}))
    return pd.concat(rows, ignore_index=True)


def bands_for(model: str, p: np.ndarray) -> np.ndarray:
    b = pd.read_csv(REPORTS / "bands.csv")
    b = b[b.model == model].set_index("band")
    return np.where(p > b.loc["High", "pd_from"], "High", np.where(p > b.loc["Medium", "pd_from"], "Medium", "Low"))


def interval(vals: np.ndarray, a: float) -> tuple[float, float]:
    return float(np.quantile(vals, a)), float(np.quantile(vals, 1 - a))


def analyse(pred: pd.DataFrame, ctx: pd.DataFrame, cfg: dict[str, Any], out_dir: Path, split_label: str) -> dict[str, Any]:
    e, lvl = cfg["economics"], cfg["splits"]["interval_level"]
    a = (1 - lvl) / 2
    lgd = json.loads((T / "economics.json").read_text())["lgd_estimated"]
    be = break_even(e["margin"]["value"], lgd)
    m_safety = e["margin_of_safety"]["value"]
    y = ctx.default_12m.values
    amt = ctx.loan_amnt.values.astype(float)
    counts = bootstrap_counts(len(y), cfg["evaluation"]["bootstrap_resamples"], cfg["seeds"]["global"])
    champ, chall, bench = cfg["phase9"]["champion"], cfg["phase9"]["challenger"], cfg["phase9"]["benchmark"]
    P = {m: g.set_index("id").pd_cal.reindex(ctx.id).values for m, g in pred.groupby("model")}
    assert all(not np.isnan(v).any() for v in P.values()), "uncalibrated rows on the evaluation split"
    S = {m: Scored(y, P[m], cfg["evaluation"]["ece_bins"]) for m in MODEL_ORDER}
    boot = {m: pd.DataFrame([S[m].metrics(w) for w in counts]) for m in MODEL_ORDER}

    rows = []
    for m in MODEL_ORDER:
        r = {"model": m, "split": split_label, "role": {champ: "champion", chall: "challenger", bench: "benchmark"}.get(m, "candidate"),
             **evaluate(y, P[m], cfg, counts)}
        sl = slope_citl(y, P[m])
        sb = np.array([[*slope_citl(y, P[m], w).values()] for w in counts])
        r.update(sl)
        r["cal_slope_lo"], r["cal_slope_hi"] = interval(sb[:, 0], a)
        r["cal_intercept_itl_lo"], r["cal_intercept_itl_hi"] = interval(sb[:, 1], a)
        dec = P[m] > be
        point = decision_stats(y, dec, amt, P[m], e["margin"]["value"], lgd)
        db = pd.DataFrame([decision_stats(y, dec, amt, P[m], e["margin"]["value"], lgd, w) for w in counts])
        for k in ["approval_rate", "bad_rate_approved", "recall_defaults", "realised_profit_per_unit"]:
            r[f"cutoff_{k}"] = point[k]
            r[f"cutoff_{k}_lo"], r[f"cutoff_{k}_hi"] = interval(db[k].values, a)
        rows.append(r)
    met = pd.DataFrame(rows)

    comp = []
    for m in MODEL_ORDER:
        if m == champ:
            continue
        for k in ["auc", "ks", "log_loss", "brier", "ece"]:
            d = boot[champ][k].values - boot[m][k].values
            lo, hi = interval(d, a)
            comp.append({"champion": champ, "other": m, "metric": k, "diff_champion_minus_other": S[champ].metrics()[k] - S[m].metrics()[k],
                         "diff_lo": lo, "diff_hi": hi, "interval_spans_zero": bool(lo <= 0 <= hi)})
    comp = pd.DataFrame(comp)

    # champion policy (margin of safety fixed in Phase 7/8) and segments
    pc = P[champ]
    dec = policy_decisions(pc, ctx.affordability_status.values, be, m_safety)
    pol = []
    for d_ in ("approve", "refer", "decline"):
        mk = dec == d_
        pol.append({"decision": d_, "loans": int(mk.sum()), "share": float(mk.mean()), "defaults": int(y[mk].sum()),
                    "default_rate": float(y[mk].mean()) if mk.any() else np.nan, "mean_pd": float(pc[mk].mean()) if mk.any() else np.nan})
    pol = pd.DataFrame(pol)
    seg = []
    for dim in ["vintage", "term_stratum", "census_region"]:
        for k in sorted(ctx[dim].unique()):
            mk = (ctx[dim] == k).values
            yy = y[mk]
            for m in (champ, chall, bench):
                s = Scored(yy, P[m][mk], 10).metrics()
                seg.append({"model": m, "dimension": dim, "group": k, "loans": int(mk.sum()), "defaults": int(yy.sum()),
                            "auc": s["auc"], "ece": s["ece"], "mean_pd": s["mean_pd"], "observed_rate": s["observed_rate"],
                            **(slope_citl(yy, P[m][mk]) if yy.sum() >= cfg["calibration"]["slope_min_defaults"] else {})})
    seg = pd.DataFrame(seg)
    bc = []
    band = bands_for(champ, pc)
    for bnd in ("Low", "Medium", "High"):
        mk = band == bnd
        bc.append({"band": bnd, "loans": int(mk.sum()), "share": float(mk.mean()), "defaults": int(y[mk].sum()),
                   "default_rate": float(y[mk].mean()), "mean_pd": float(pc[mk].mean())})
    bc = pd.DataFrame(bc)

    out_dir.mkdir(parents=True, exist_ok=True)
    met.to_csv(out_dir / "final_test_metrics.csv", index=False)
    comp.to_csv(out_dir / "final_test_comparisons.csv", index=False)
    pol.to_csv(out_dir / "final_test_policy.csv", index=False)
    seg.to_csv(out_dir / "final_test_segments.csv", index=False)
    bc.to_csv(out_dir / "final_test_bands.csv", index=False)
    cm = met.set_index("model").loc[champ]
    summary = {"split": split_label, "loans": int(len(y)), "defaults": int(y.sum()), "default_rate": float(y.mean()),
               "champion": champ, "challenger": chall, "benchmark": bench, "break_even_pd": be, "margin_of_safety": m_safety,
               "champion_metrics": {k: float(cm[k]) for k in ["auc", "auc_lo", "auc_hi", "ks", "ks_lo", "ks_hi", "gini", "pr_auc",
                                                               "log_loss", "brier", "ece", "ece_lo", "ece_hi", "mean_pd", "observed_rate",
                                                               "cal_slope", "cal_slope_lo", "cal_slope_hi",
                                                               "cutoff_approval_rate", "cutoff_bad_rate_approved", "cutoff_recall_defaults",
                                                               "cutoff_realised_profit_per_unit"]},
               "champion_policy": pol.set_index("decision").share.to_dict()}
    write_json(out_dir / "final_test.json", summary)
    return {"metrics": met, "comparisons": comp, "policy": pol, "segments": seg, "bands": bc, "summary": summary}


def run(mode: str, out: Path | None) -> None:
    cfg = load_config()
    target = "calibration" if mode == "dry-run" else "test"
    if mode == "open" and OPEN_LOG.exists():
        raise PermissionError("The test set was already opened (reports/test_open_log.json). Use --reproduce.")
    if mode == "reproduce" and not OPEN_LOG.exists():
        raise PermissionError("Nothing to reproduce: the test set has not been opened.")
    started = utc_now()
    with log_stage("final_test:load"):
        tr = make_features(load_raw(["train"], cfg, "core"), cfg)
        cal = make_features(load_raw(["calibration"], cfg, "core"), cfg)
        tgt = cal if target == "calibration" else make_features(load_raw(["test"], cfg, "core", allow_test=True), cfg)
    with log_stage("final_test:fit_and_score"):
        raw = fit_predict(tr, {"calibration": cal, "target": tgt}, cfg)
    # frozen-model check BEFORE any target label is used
    p7 = pd.read_parquet(PROC / "predictions_phase7.parquet")
    p7 = p7[p7.split == "calibration"]
    repro = {}
    for m in MODEL_ORDER:
        ref = p7[p7.model == m].set_index("id").pd_raw.reindex(cal.id).values
        repro[m] = float(np.max(np.abs(raw[m]["calibration"] - ref)))
    print("reproduction of Phase 7 calibration-split raw PDs, max |diff|:", {k: f"{v:.1e}" for k, v in repro.items()})
    assert max(repro.values()) < 1e-6, repro
    with log_stage("final_test:context"):
        ctx = context(tgt, target, cfg, allow_test=target == "test")
        pred = calibrated({m: raw[m]["target"] for m in MODEL_ORDER}, ctx)
    if mode == "dry-run":
        # the dry run must reproduce Phase 7 calibrated PDs on the calibration split too
        ref = p7.set_index(["model", "id"]).pd_cal
        got = pred.set_index(["model", "id"]).pd_cal
        assert np.allclose(got.values, ref.reindex(got.index).values, atol=1e-9)
        res = analyse(pred, ctx, cfg, out, "calibration (dry run)")
        print(res["metrics"][["model", "auc", "auc_lo", "auc_hi", "cal_slope", "cutoff_approval_rate"]].round(4).to_string(index=False))
        return
    full = pred.merge(ctx, on="id", how="left")
    full["score"] = score(full.pd_cal.values, cfg)
    full["split"] = "test"
    full = full.sort_values(["model", "id"]).reset_index(drop=True)
    digest = hashlib.sha256(pd.util.hash_pandas_object(full[["id", "model", "pd_cal", "default_12m"]], index=False).values.tobytes()).hexdigest()
    if mode == "reproduce":
        old = pd.read_parquet(TEST_PRED).sort_values(["model", "id"]).reset_index(drop=True)
        d = float(np.max(np.abs(old.pd_cal.values - full.pd_cal.values)))
        assert (old.id.values == full.id.values).all() and d < 1e-9, d
        log = json.loads(OPEN_LOG.read_text())
        log["reproductions"].append({"timestamp_utc": utc_now(), "git_commit": git_commit(), "max_abs_diff": d})
        write_json(OPEN_LOG, log)
        print(f"test predictions reproduced (max |diff| {d:.1e}); no new analysis")
        return
    full.to_parquet(TEST_PRED, index=False)
    write_json(OPEN_LOG, {"opened_utc": started, "finished_utc": utc_now(), "git_commit": git_commit(), "phase": 9,
                          "split": "test", "loans": int(len(ctx)), "defaults": int(ctx.default_12m.sum()),
                          "issue_months": [ctx.vintage.min(), ctx.vintage.max()], "models": MODEL_ORDER,
                          "frozen_check_max_abs_diff": repro, "predictions_file": str(TEST_PRED.relative_to(ROOT)),
                          "predictions_sha256": digest, "settings_fixed_in": "configs/default.yaml phase9 (2026-12-18)",
                          "reproductions": []})
    res = analyse(pred, ctx, cfg, REPORTS, "test")
    print(json.dumps(res["summary"], indent=1, default=float))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--reproduce", action="store_true")
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    from src.final_test import run as _run
    _run("dry-run" if a.dry_run else "reproduce" if a.reproduce else "open", a.out)
