"""Phase 8A: loss and exposure. LGD and EAD models, expected loss = PD x LGD x EAD, and a backtest of
expected against realised 12-month loss.

Targets come from post-default columns, allowed ONLY as targets (Phase 1: lgd_ead_target_only):
    EAD share  = (funded_amnt - total_rec_prncp) / funded_amnt      principal outstanding at default
    LGD        = 1 - (recoveries - collection_recovery_fee) / (funded_amnt - total_rec_prncp), clipped to [0, 1]
Inputs are the application-time core features only (Phase 4 pipeline), so LGD and EAD can be
predicted at application, like PD.
LGD is two-part because 25% of train defaults recover nothing: P(no recovery) x 1 +
(1 - P(no recovery)) x E[LGD | some recovery]. Baselines: flat train-mean LGD; train-mean EAD share
by term. Fitted on train defaults; judged on validation defaults (and calibration defaults).
Not a provision: no lifetime, forward-looking or discounting component (see loss_model_notes.md).
"""
from __future__ import annotations

from typing import Any

import duckdb
import joblib
import numpy as np
import pandas as pd
import xgboost as xgb

from src.data_loader import interim_path
from src.evaluate import Scored, bootstrap_counts
from src.feature_engineering import load_raw, make_features
from src.preprocessing import MODELS, transform
from src.splits import SPLITS_PARQUET
from src.tune_xgb import dmatrix
from src.utils import REPORTS, ROOT, load_config, log_stage, write_json

T, F = REPORTS / "tables", REPORTS / "figures"
PROC = ROOT / "data" / "processed"
SPLITS = ("train", "validation", "calibration")


def load(cfg: dict[str, Any]) -> pd.DataFrame:
    f = make_features(load_raw(list(SPLITS), cfg, "core"), cfg)
    raw = interim_path(cfg, "hf_lc_accepted")
    r = duckdb.sql(f"""SELECT s.id, r.funded_amnt, r.total_rec_prncp, r.recoveries, r.collection_recovery_fee
                       FROM '{raw}' r JOIN '{SPLITS_PARQUET}' s ON TRY_CAST(r.id AS BIGINT) = s.id
                       WHERE s.split_oot IN ('train', 'validation', 'calibration')""").df()
    f = f.merge(r, on="id", how="left").sort_values("id").reset_index(drop=True)
    ead_amt = f.funded_amnt - f.total_rec_prncp
    f["ead_share"] = ead_amt / f.funded_amnt
    f["ead_amount"] = ead_amt
    f["net_recovery"] = f.recoveries - f.collection_recovery_fee
    f["lgd"] = (1 - f.net_recovery / ead_amt.where(ead_amt > 0)).clip(0, 1)
    f["realised_loss_12m"] = np.where(f.default_12m == 1, ead_amt - f.net_recovery, 0.0)
    return f


def xgb_fit(X: pd.DataFrame, y: np.ndarray, objective: str, p: dict[str, Any], seed: int) -> xgb.Booster:
    params = {k: v for k, v in p.items() if k != "num_boost_round"}
    params.update({"objective": objective, "tree_method": "hist", "seed": seed, "verbosity": 0, "nthread": -1})
    return xgb.train(params, dmatrix(X, y), num_boost_round=p["num_boost_round"])


def reg_metrics(y: np.ndarray, pred: np.ndarray, base: np.ndarray, counts: np.ndarray, level: float) -> dict[str, float]:
    a = (1 - level) / 2
    mae = lambda yy, pp, w: float(np.sum(w * np.abs(yy - pp)) / w.sum())
    rmse = lambda yy, pp, w: float(np.sqrt(np.sum(w * (yy - pp) ** 2) / w.sum()))
    one = np.ones(len(y))
    d_mae = np.array([mae(y, pred, w) - mae(y, base, w) for w in counts])
    d_rmse = np.array([rmse(y, pred, w) - rmse(y, base, w) for w in counts])
    return {"n": len(y), "mean_actual": float(y.mean()), "mean_pred": float(pred.mean()), "mean_baseline": float(base.mean()),
            "mae_model": mae(y, pred, one), "mae_baseline": mae(y, base, one),
            "mae_diff": mae(y, pred, one) - mae(y, base, one), "mae_diff_lo": float(np.quantile(d_mae, a)), "mae_diff_hi": float(np.quantile(d_mae, 1 - a)),
            "rmse_model": rmse(y, pred, one), "rmse_baseline": rmse(y, base, one),
            "rmse_diff": rmse(y, pred, one) - rmse(y, base, one), "rmse_diff_lo": float(np.quantile(d_rmse, a)), "rmse_diff_hi": float(np.quantile(d_rmse, 1 - a)),
            "r2_model": 1 - np.sum((y - pred) ** 2) / np.sum((y - y.mean()) ** 2)}


def run() -> None:
    cfg = load_config()
    lc, seed, lvl, B = cfg["phase8a"]["loss"], cfg["seeds"]["global"], cfg["splits"]["interval_level"], cfg["evaluation"]["bootstrap_resamples"]
    with log_stage("loss:load"):
        f = load(cfg)
        pipe = joblib.load(MODELS / "preprocessing_core.joblib")
        X = transform(pipe, f, cfg, "core").astype(np.float32)
    tr = (f.split_oot == "train").values
    dflt = (f.default_12m == 1).values
    trd = tr & dflt
    assert f.loc[trd, "ead_amount"].gt(0).all()

    with log_stage("loss:fit"):
        no_rec = (f.lgd >= lc["lgd_no_recovery_at"]).astype(int).values
        clf = xgb_fit(X[trd], no_rec[trd], "binary:logistic", lc["xgb"], seed)
        rec = trd & (no_rec == 0)
        reg = xgb_fit(X[rec], f.lgd.values[rec], "reg:squarederror", lc["xgb"], seed)
        ead = xgb_fit(X[trd], f.ead_share.values[trd], "reg:squarederror", lc["xgb"], seed)
    dall = dmatrix(X, np.zeros(len(X)))
    p_norec = clf.predict(dall)
    f["lgd_pred"] = np.clip(p_norec + (1 - p_norec) * np.clip(reg.predict(dall), 0, 1), 0, 1)
    f["ead_share_pred"] = np.clip(ead.predict(dall), 0, 1)
    lgd_flat = float(f.lgd[trd].mean())
    ead_by_term = f[trd].groupby("term").ead_share.mean()
    f["ead_share_base"] = f.term.map(ead_by_term).values
    joblib.dump({"lgd_no_recovery": clf, "lgd_given_recovery": reg, "ead_share": ead, "lgd_flat": lgd_flat,
                 "ead_share_by_term": ead_by_term.to_dict()}, MODELS / "loss_models_phase8a.joblib")

    lgd_rows, ead_rows = [], []
    with log_stage("loss:metrics"):
        for s in ("train", "validation", "calibration"):
            m = (f.split_oot == s).values & dflt
            counts = bootstrap_counts(int(m.sum()), B, seed)
            y = f.lgd.values[m]
            r = reg_metrics(y, f.lgd_pred.values[m], np.full(m.sum(), lgd_flat), counts, lvl)
            r["no_recovery_auc"] = Scored(no_rec[m], p_norec[m], 10).metrics()["auc"]
            r["no_recovery_share"] = float(no_rec[m].mean())
            lgd_rows.append({"split": s, "fit_on": "train defaults", **r})
            ead_rows.append({"split": s, "fit_on": "train defaults",
                             **reg_metrics(f.ead_share.values[m], f.ead_share_pred.values[m], f.ead_share_base.values[m], counts, lvl)})
    lgd_m, ead_m = pd.DataFrame(lgd_rows), pd.DataFrame(ead_rows)
    lgd_m.to_csv(REPORTS / "lgd_metrics.csv", index=False)
    ead_m.to_csv(REPORTS / "ead_metrics.csv", index=False)

    # ---- expected loss with the champion's calibrated PD, against realised 12-month loss ------
    with log_stage("loss:expected_loss"):
        cp = pd.read_parquet(PROC / "predictions_phase7.parquet")
        cp = cp[cp.model == "xgb_monotone"].set_index("id").pd_cal
        el_rows, port_rows = [], []
        for s in ("validation", "calibration"):
            g = f[f.split_oot == s].copy()
            g["pd"] = cp.reindex(g.id).values
            assert g.pd.notna().all()
            g["el_model"] = g.pd * g.lgd_pred * g.ead_share_pred * g.loan_amnt
            g["el_flat"] = g.pd * lgd_flat * g.ead_share_base * g.loan_amnt
            counts = bootstrap_counts(len(g), B, seed)
            a = (1 - lvl) / 2
            tot = lambda col, w: float(np.sum(w * g[col].values))
            for col in ("el_model", "el_flat", "realised_loss_12m"):
                boots = np.array([tot(col, w) / tot("loan_amnt", w) for w in counts])
                port_rows.append({"split": s, "quantity": col, "loans": len(g), "defaults": int(g.default_12m.sum()),
                                  "total": tot(col, np.ones(len(g))), "rate_of_exposure": tot(col, np.ones(len(g))) / g.loan_amnt.sum(),
                                  "rate_lo": float(np.quantile(boots, a)), "rate_hi": float(np.quantile(boots, 1 - a))})
            for v, h in g.groupby("issue_month_idx"):
                el_rows.append({"split": s, "vintage": f"{int(v) // 12}-{int(v) % 12 + 1:02d}", "loans": len(h),
                                "defaults": int(h.default_12m.sum()), "exposure": h.loan_amnt.sum(),
                                "el_model_rate": h.el_model.sum() / h.loan_amnt.sum(),
                                "el_flat_rate": h.el_flat.sum() / h.loan_amnt.sum(),
                                "realised_loss_rate": h.realised_loss_12m.sum() / h.loan_amnt.sum()})
        port = pd.DataFrame(port_rows)
        port.to_csv(T / "expected_loss_portfolio.csv", index=False)
        pd.DataFrame(el_rows).to_csv(T / "expected_loss_by_vintage.csv", index=False)
        f.loc[f.split_oot != "train", ["id", "split_oot", "lgd_pred", "ead_share_pred"]].to_parquet(PROC / "loss_predictions.parquet", index=False)
    write_json(T / "loss_summary.json", {"lgd_flat_train": lgd_flat, "ead_share_by_term_train": ead_by_term.to_dict(),
                                          "train_defaults": int(trd.sum()), "no_recovery_share_train": float(no_rec[trd].mean())})
    print(lgd_m[["split", "n", "mean_actual", "mean_pred", "mae_model", "mae_baseline", "mae_diff", "mae_diff_lo", "mae_diff_hi",
                 "rmse_diff", "rmse_diff_lo", "rmse_diff_hi", "r2_model", "no_recovery_auc", "no_recovery_share"]].round(4).to_string(index=False))
    print(ead_m[["split", "n", "mean_actual", "mean_pred", "mae_model", "mae_baseline", "mae_diff", "mae_diff_lo", "mae_diff_hi",
                 "rmse_diff", "rmse_diff_lo", "rmse_diff_hi", "r2_model"]].round(4).to_string(index=False))
    print(port.round(5).to_string(index=False))


if __name__ == "__main__":
    run()
