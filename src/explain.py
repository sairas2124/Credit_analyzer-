"""Phase 9: global and local explanations for the champion, and reason codes.

SHAP values are exact TreeSHAP from XGBoost (pred_contribs) on the champion's raw log-odds; the
Phase 7 Platt calibrator is monotone, so the ranking of reasons is unchanged by calibration.
Transformed columns (missing indicators, one-hot levels) are summed back to the 63 model inputs,
and inputs are also summed into the groups set in configs/reason_codes.yaml, because correlated
features share credit.

Test labels are read only from data/processed/test_predictions.parquet (Phase 9 rule); test
features are read with the label column dropped on load.
"""
from __future__ import annotations

from typing import Any

import joblib
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import xgboost as xgb
import yaml
from scipy.stats import spearmanr
from sklearn.metrics import roc_auc_score

from src.calibrate import CENSUS_REGION
from src.cutoff import break_even, policy_decisions
from src.feature_engineering import feature_lists, load_raw, make_features
from src.preprocessing import MODELS, transform
from src.tune_xgb import dmatrix, load_booster
from src.utils import REPORTS, ROOT, load_config, log_stage, write_json

T, F = REPORTS / "tables", REPORTS / "figures"
PROC = ROOT / "data" / "processed"
CODES = ROOT / "configs" / "reason_codes.yaml"


def test_features(cfg: dict[str, Any]) -> pd.DataFrame:
    """Test-split inputs WITHOUT the label (labels come only from test_predictions.parquet)."""
    f = make_features(load_raw(["test"], cfg, "core", allow_test=True), cfg)
    return f.drop(columns=["default_12m"]).sort_values("id").reset_index(drop=True)


def test_labels(model: str) -> pd.DataFrame:
    p = pd.read_parquet(PROC / "test_predictions.parquet")
    return p[p.model == model].sort_values("id").reset_index(drop=True)


def column_owner(columns: list[str], inputs: list[str], categorical: list[str]) -> list[str]:
    """Model input that each transformed column belongs to."""
    out = []
    for c in columns:
        if c in inputs:
            out.append(c)
        elif c.startswith("missingindicator_"):
            out.append(c[len("missingindicator_"):])
        else:
            owner = [k for k in categorical if c.startswith(k + "_")]
            assert len(owner) == 1, c
            out.append(owner[0])
    return out


def grouped(contrib: np.ndarray, owner: list[str], inputs: list[str]) -> pd.DataFrame:
    """Sum (n, n_cols) contributions into (n, n_inputs)."""
    idx = {k: i for i, k in enumerate(inputs)}
    M = np.zeros((len(owner), len(inputs)), dtype=np.float32)
    for j, o in enumerate(owner):
        M[j, idx[o]] = 1
    return pd.DataFrame(contrib @ M, columns=inputs)


def fmt(v: Any, unit: str) -> str:
    if v is None or (isinstance(v, float) and np.isnan(v)) or (not isinstance(v, str) and pd.isna(v)):
        return "not reported"
    if unit == "usd":
        return f"${float(v):,.0f}"
    if unit == "pct":
        return f"{float(v):.0f}%"
    if unit == "ratio":
        return f"{100 * float(v):.0f}%"
    if unit == "months":
        return f"{float(v):.0f} months"
    if unit == "count":
        return f"{float(v):.0f}"
    return str(v)


def sentence(feat: str, value: Any, raised: bool, codes: dict[str, Any]) -> str:
    c = codes[feat]               # KeyError = feature without wording; it must never reach output
    v = fmt(value, c["unit"])
    verb = "raised" if raised else "lowered"
    if v == "not reported":
        return f"{c['label']} not reported {verb} the estimated risk."
    return f"{c['label']} of {v} {verb} the estimated risk."


def reasons(S: pd.DataFrame, raw: pd.DataFrame, codes: dict[str, Any], n_up: int, n_down: int) -> pd.DataFrame:
    vals = S.values
    feats = np.array(S.columns)
    order = np.argsort(-vals, axis=1)
    rows = []
    for i in range(len(S)):
        up = [feats[j] for j in order[i, :n_up] if vals[i, j] > 0]
        down = [feats[j] for j in order[i, ::-1][:n_down] if vals[i, j] < 0]
        pos_mass = vals[i][vals[i] > 0].sum()
        r = {"id": raw.id.iat[i], "share_of_raising_shap_in_top": float(sum(vals[i, S.columns.get_loc(f)] for f in up) / pos_mass) if pos_mass > 0 else np.nan}
        for k in range(n_up):
            r[f"raises_{k + 1}"] = up[k] if k < len(up) else None
            r[f"raises_{k + 1}_text"] = sentence(up[k], raw[up[k]].iat[i], True, codes) if k < len(up) else None
        for k in range(n_down):
            r[f"lowers_{k + 1}"] = down[k] if k < len(down) else None
            r[f"lowers_{k + 1}_text"] = sentence(down[k], raw[down[k]].iat[i], False, codes) if k < len(down) else None
        main = [codes[f]["label"].lower() for f in up[:2]]
        r["applicant_sentence"] = ("The factors that most raised the estimated risk were "
                                   + " and ".join(main) + "." if main else "No factor raised the estimated risk above average.")
        rows.append(r)
    return pd.DataFrame(rows)


def run() -> None:
    cfg = load_config()
    p9 = cfg["phase9"]
    champ, seed = p9["champion"], cfg["seeds"]["global"]
    fl = feature_lists(cfg, "core")
    inputs = fl["numeric"] + fl["categorical"]
    codes = yaml.safe_load(CODES.read_text())
    assert set(inputs) <= set(codes), set(inputs) - set(codes)
    with log_stage("explain:load"):
        pipe = joblib.load(MODELS / "preprocessing_core.joblib")
        te = test_features(cfg)
        lab = test_labels(champ)
        assert (lab.id.values == te.id.values).all()
        X = transform(pipe, te, cfg, "core").astype(np.float32)
        owner = column_owner(list(X.columns), inputs, fl["categorical"])
        booster = load_booster(MODELS / f"{champ}_core_seed{cfg['seeds']['final_model_seeds'][0]}.ubj")
    with log_stage("explain:treeshap_all_test"):
        contrib = booster.predict(dmatrix(X, np.zeros(len(X))), pred_contribs=True)
        margin = booster.predict(dmatrix(X, np.zeros(len(X))), output_margin=True)
        assert np.allclose(contrib.sum(axis=1), margin, atol=1e-3)
        S = grouped(contrib[:, :-1], owner, inputs)
    # ---- stratified sample (by default flag) --------------------------------------------------
    rng = np.random.default_rng(seed)
    y = lab.default_12m.values
    n = p9["shap_sample"]
    idx = np.concatenate([rng.choice(np.where(y == k)[0], size=int(round(n * (y == k).mean())), replace=False) for k in (0, 1)])
    idx = np.sort(idx)
    Ss, Rs = S.iloc[idx].reset_index(drop=True), te.iloc[idx].reset_index(drop=True)
    imp = pd.DataFrame({"feature": inputs, "mean_abs_shap": np.abs(Ss.values).mean(axis=0)})
    imp["group"] = imp.feature.map(lambda f: codes[f]["group"])
    imp["label"] = imp.feature.map(lambda f: codes[f]["label"])
    # gain importance (grouped)
    gain = booster.get_score(importance_type="total_gain")
    col_ix = {f"f{i}": c for i, c in enumerate(X.columns)}
    gname = {dmatrix(X.iloc[:1], np.zeros(1)).feature_names[i]: owner[i] for i in range(len(owner))}
    g = pd.Series({gname.get(k, col_ix.get(k)): 0.0 for k in gain})
    g = pd.Series(0.0, index=inputs)
    for k, v in gain.items():
        g[gname[k]] += v
    imp["gain"] = imp.feature.map(g / g.sum())
    # permutation importance on validation (AUC drop), grouped columns permuted together
    with log_stage("explain:permutation_validation"):
        val = make_features(load_raw(["validation"], cfg, "core"), cfg)
        vi = np.sort(rng.choice(len(val), size=min(50000, len(val)), replace=False))
        val = val.iloc[vi].reset_index(drop=True)
        Xv = transform(pipe, val, cfg, "core").astype(np.float32)
        yv = val.default_12m.astype(int).values
        base = roc_auc_score(yv, booster.predict(dmatrix(Xv, yv)))
        perm = {}
        for f in inputs:
            cols = [c for c, o in zip(Xv.columns, owner) if o == f]
            drops = []
            for r in range(3):
                Xp = Xv.copy()
                pi = rng.permutation(len(Xp))
                Xp[cols] = Xv[cols].values[pi]
                drops.append(base - roc_auc_score(yv, booster.predict(dmatrix(Xp, yv))))
            perm[f] = float(np.mean(drops))
    imp["permutation_auc_drop_validation"] = imp.feature.map(perm)
    for k in ["mean_abs_shap", "gain", "permutation_auc_drop_validation"]:
        imp[f"rank_{k}"] = imp[k].rank(ascending=False, method="min").astype(int)
    # direction check against the expected-direction table
    sign = pd.read_csv(T / "feature_sign_check_core.csv").set_index("feature")
    dirs = []
    for f in fl["numeric"]:
        v = Rs[f].astype(float).values
        ok = ~np.isnan(v)
        rho = spearmanr(v[ok], Ss[f].values[ok]).statistic if ok.sum() > 50 and np.nanstd(v[ok]) > 0 else np.nan
        exp = sign.loc[f, "expected_sign"] if f in sign.index else "0"
        agrees = None if exp in ("0", 0) or np.isnan(rho) else bool((rho > 0) == (exp == "+"))
        dirs.append({"feature": f, "expected_sign": exp, "monotone_constraint": int(sign.loc[f, "monotone_constraint"]) if f in sign.index else 0,
                     "spearman_value_vs_shap": rho, "rows_with_value": int(ok.sum()), "agrees": agrees,
                     "mean_abs_shap": float(np.abs(Ss[f]).mean())})
    dirs = pd.DataFrame(dirs)
    imp = imp.merge(dirs[["feature", "expected_sign", "spearman_value_vs_shap", "agrees"]], on="feature", how="left")
    imp = imp.sort_values("mean_abs_shap", ascending=False)
    imp.to_csv(REPORTS / "shap_importance.csv", index=False)
    grp = imp.groupby("group")[["mean_abs_shap", "gain", "permutation_auc_drop_validation"]].sum().sort_values("mean_abs_shap", ascending=False)
    grp.to_csv(T / "shap_importance_by_group.csv")
    dirs.to_csv(T / "shap_direction_check.csv", index=False)

    # ---- figures --------------------------------------------------------------------------------
    top = imp.head(20).iloc[::-1]
    fig, ax = plt.subplots(1, 2, figsize=(14, 7))
    ax[0].barh(top.label, top.mean_abs_shap, color="#4C72B0")
    ax[0].set_xlabel("mean |SHAP| (log-odds), test sample n=%d" % len(idx)); ax[0].set_title("Champion: top 20 inputs")
    ax[1].barh(grp.index[::-1], grp.mean_abs_shap[::-1], color="#55A868")
    ax[1].set_xlabel("summed mean |SHAP|"); ax[1].set_title("By feature group (correlated features share credit)")
    fig.tight_layout(); fig.savefig(F / "shap_importance.png", dpi=120); plt.close(fig)
    # beeswarm-style summary on numeric inputs: SHAP coloured by value rank
    num_top = [f for f in imp.feature if f in fl["numeric"]][:15]
    fig, ax = plt.subplots(figsize=(9, 8))
    for k, f in enumerate(num_top[::-1]):
        v = Rs[f].astype(float)
        col = v.rank(pct=True).fillna(0.5).values
        jitter = rng.normal(0, 0.08, len(v))
        ax.scatter(Ss[f].values, k + jitter, c=col, cmap="coolwarm", s=2, alpha=0.5)
    ax.set_yticks(range(len(num_top))); ax.set_yticklabels([codes[f]["label"] for f in num_top[::-1]], fontsize=8)
    ax.axvline(0, color="grey", lw=0.5); ax.set_xlabel("SHAP value (log-odds); colour = feature value rank (blue low, red high)")
    ax.set_title("SHAP summary, champion, stratified test sample")
    fig.tight_layout(); fig.savefig(F / "shap_summary.png", dpi=120); plt.close(fig)
    fig, axs = plt.subplots(2, 3, figsize=(14, 8))
    for a_, f in zip(axs.ravel(), num_top[:p9["shap_dependence_top"]]):
        v = Rs[f].astype(float)
        lo, hi = np.nanquantile(v, [0.005, 0.995])
        m = v.between(lo, hi)
        a_.scatter(v[m], Ss[f][m], s=2, alpha=0.3)
        a_.axhline(0, color="grey", lw=0.5); a_.set_xlabel(codes[f]["label"], fontsize=8); a_.set_ylabel("SHAP")
    fig.suptitle("Dependence plots, top six numeric inputs (0.5-99.5% of values shown)")
    fig.tight_layout(); fig.savefig(F / "shap_dependence_top6.png", dpi=120); plt.close(fig)

    # ---- reason codes for every test applicant --------------------------------------------------
    with log_stage("explain:reason_codes"):
        lgd = json_load(T / "economics.json")["lgd_estimated"]
        be = break_even(cfg["economics"]["margin"]["value"], lgd)
        rc = reasons(S, te, codes, p9["reasons_raise"], p9["reasons_lower"])
        rc = rc.merge(lab[["id", "pd_cal", "score", "affordability_status"]], on="id")
        rc["decision"] = policy_decisions(rc.pd_cal.values, rc.affordability_status.values, be, cfg["economics"]["margin_of_safety"]["value"])
        b = pd.read_csv(REPORTS / "bands.csv"); b = b[b.model == champ].set_index("band")
        rc["band"] = np.where(rc.pd_cal > b.loc["High", "pd_from"], "High", np.where(rc.pd_cal > b.loc["Medium", "pd_from"], "Medium", "Low"))
        contrary = set(dirs[dirs.agrees == False].feature)          # SHAP direction contradicts the expected-direction table
        rc["counterintuitive_reasons"] = rc[[f"raises_{k + 1}" for k in range(p9["reasons_raise"])]].apply(
            lambda r: ";".join(x for x in r if x in contrary), axis=1)
        rc["analyst_review_reason_direction"] = rc.counterintuitive_reasons != ""
        rc.to_parquet(PROC / "reason_codes_test.parquet", index=False)
        rc.iloc[idx].to_csv(REPORTS / "reason_codes.csv", index=False)
        used = pd.unique(rc[[c for c in rc.columns if c.startswith(("raises_", "lowers_")) and not c.endswith("_text")]].values.ravel())
        used = [u for u in used if u is not None and not (isinstance(u, float) and np.isnan(u))]
        dec = rc[rc.decision != "approve"]
        cov = {"applicants": len(rc), "declined_or_referred": int(len(dec)),
               "features_reaching_output": len(used), "features_reaching_output_without_wording": sorted(set(used) - set(codes)),
               "declined_or_referred_with_4_raising_reasons": float(dec.raises_4.notna().mean()),
               "declined_or_referred_with_at_least_1_raising_reason": float(dec.raises_1.notna().mean()),
               "median_share_of_raising_shap_in_top4_declined_or_referred": float(dec.share_of_raising_shap_in_top.median()),
               "p10_share_of_raising_shap_in_top4_declined_or_referred": float(dec.share_of_raising_shap_in_top.quantile(0.1)),
               "contrary_direction_features": sorted(contrary),
               "declined_or_referred_with_contrary_reason": float(dec.analyst_review_reason_direction.mean()),
               "most_common_first_reason_declined": dec.raises_1.value_counts().head(8).to_dict(),
               "shap_sample_rows": int(len(idx)), "shap_sample_defaults": int(y[idx].sum()),
               "validation_permutation_rows": int(len(val)), "validation_permutation_base_auc": base}
    write_json(T / "reason_code_coverage.json", cov)
    print(imp[["feature", "group", "mean_abs_shap", "rank_mean_abs_shap", "rank_gain", "rank_permutation_auc_drop_validation", "expected_sign",
               "spearman_value_vs_shap", "agrees"]].head(25).round(4).to_string(index=False))
    print(grp.round(4).to_string())
    print("direction disagreements:", dirs[dirs.agrees == False][["feature", "expected_sign", "monotone_constraint", "spearman_value_vs_shap", "mean_abs_shap"]].round(4).to_string(index=False))
    print({k: v for k, v in cov.items()})
    print(rc.loc[rc.decision == "decline"].iloc[0][[c for c in rc.columns if c.endswith("_text")] + ["applicant_sentence", "pd_cal", "score"]].to_string())


def json_load(p):
    import json
    return json.loads(p.read_text())


if __name__ == "__main__":
    from src.explain import run as _run
    _run()
