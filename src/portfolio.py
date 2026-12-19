"""Phase 9A: portfolio and concentration, correlated-loss simulation, hypothetical stress scenarios,
and the margin-of-safety policy evaluated on the test set (with its fairness audit).

Test labels come ONLY from data/processed/test_predictions.parquet. Test features are re-read with
the label masked (-1) for the scenarios and out-of-distribution flags. Every model and setting is
frozen; the margin of safety (m = 0.1) was set on the calibration split before the test opened.
Expected loss = champion calibrated PD x flat LGD (0.905, Phase 8A) x EAD (loan amount x
Phase 8A EAD-share model). These are portfolio statistics, NOT a regulatory capital figure and NOT
a provision. Realised loss on test is not run (loss columns were not saved at the single opening).
"""
from __future__ import annotations

import json
from typing import Any

import duckdb
import joblib
import numpy as np
import pandas as pd
import yaml
from scipy.optimize import brentq
from scipy.stats import multivariate_normal, norm

from src.affordability import affordability
from src.audit import Champion, income_band
from src.calibrate import CENSUS_REGION
from src.cutoff import break_even, decision_stats, policy_decisions
from src.data_loader import interim_path
from src.evaluate import bootstrap_counts
from src.feature_engineering import load_raw, make_features
from src.preprocessing import MODELS, transform
from src.reliability import rule_flags
from src.splits import SPLITS_PARQUET, wilson
from src.tune_xgb import dmatrix
from src.utils import REPORTS, ROOT, load_config, log_stage, log_test_access, write_json

T = REPORTS / "tables"
PROC = ROOT / "data" / "processed"
EMP = ["< 1 year"] + ["1 year"] + [f"{k} years" for k in range(2, 10)] + ["10+ years"]


# ------------------------------------------------------------------ frozen pieces
class Frozen:
    def __init__(self, cfg: dict[str, Any]) -> None:
        self.cfg = cfg
        self.ch = Champion(cfg)
        self.loss = joblib.load(MODELS / "loss_models_phase8a.joblib")
        self.ood = joblib.load(MODELS / "ood_phase8a.joblib")
        econ = json.loads((T / "economics.json").read_text())
        self.lgd = econ["lgd_estimated"]
        self.margin = cfg["economics"]["margin"]["value"]
        self.be = break_even(self.margin, self.lgd)
        self.m = cfg["economics"]["margin_of_safety"]["value"]

    def score(self, raw_plus: pd.DataFrame) -> pd.DataFrame:
        """raw core_plus_lender rows -> PD, EAD share, affordability, OOD flag."""
        f = make_features(raw_plus, self.cfg)
        X = transform(self.ch.pipe, f, self.cfg, "core").astype(np.float32)
        p, _ = self.ch.cal.predict(self.ch.b.predict(dmatrix(X, np.zeros(len(X)))))
        ead = np.clip(self.loss["ead_share"].predict(dmatrix(X, np.zeros(len(X)))), 0, 1)
        fl = rule_flags(f, self.ood)
        ood = (fl[["flag_out_of_range", "flag_missing", "flag_unseen_category"]].any(axis=1).values
               | (self.ood["iforest"].score_samples(X.values) < self.ood["iforest_threshold"]))
        aff = affordability(f.reset_index(drop=True), self.cfg["affordability"])["affordability_status"].values
        return pd.DataFrame({"id": f.id.values, "pd": p, "ead_share": ead, "loan_amnt": f.loan_amnt.values.astype(float),
                             "affordability_status": aff, "ood_flag": ood, "purpose": f.purpose.astype(str).values})

    def decide(self, p: np.ndarray, aff: np.ndarray, ood: np.ndarray, m: float | None = None) -> np.ndarray:
        d = policy_decisions(p, aff, self.be, self.m if m is None else m)
        if self.cfg["phase9a"]["policy"]["apply_ood_refer"]:
            d = np.where((d == "approve") & ood, "refer", d)          # rule line 4: outside_training_population
        return d


def masked_test_plus(cfg: dict[str, Any]) -> pd.DataFrame:
    r = load_raw(["test"], cfg, "core_plus_lender", allow_test=True)
    r["default_12m"] = -1                                          # label masked on load
    return r.sort_values("id").reset_index(drop=True)


# ------------------------------------------------------------------ portfolio and concentration
def hhi(shares: np.ndarray) -> float:
    return float(np.sum(shares ** 2))


def portfolio(book: pd.DataFrame, name: str, dims: list[str], top_n: int, lgd: float) -> tuple[dict, list[dict], list[dict]]:
    ead_amt = book.loan_amnt * book.ead_share
    el = book.pd * lgd * ead_amt
    expo = book.loan_amnt.sum()
    y = book.default_12m.values
    s = {"book": name, "loans": len(book), "exposure": float(expo), "ead_amount": float(ead_amt.sum()),
         "expected_loss": float(el.sum()), "expected_loss_rate": float(el.sum() / expo), "mean_pd": float(book.pd.mean()),
         "exposure_weighted_pd": float(np.average(book.pd, weights=book.loan_amnt)), "lgd_flat": lgd,
         "observed_defaults_12m": int(y.sum()), "observed_default_rate_12m": float(y.mean()),
         "observed_defaulted_exposure_share": float(book.loan_amnt[y == 1].sum() / expo),
         "realised_loss": "not run (test loss columns not saved at the single opening)",
         **{f"loan_amnt_p{q}": float(np.percentile(book.loan_amnt, q)) for q in (10, 25, 50, 75, 90, 99)}}
    conc, segs = [], []
    for dim in dims:
        g = book.assign(el=el, d=y).groupby(dim).agg(loans=("pd", "size"), exposure=("loan_amnt", "sum"), el=("el", "sum"),
                                                     defaults=("d", "sum"))
        g["exposure_share"] = g.exposure / g.exposure.sum()
        g["el_share"] = g.el / g.el.sum()
        g["default_share"] = g.defaults / max(g.defaults.sum(), 1)
        g["el_share_over_exposure_share"] = g.el_share / g.exposure_share
        g["el_rate"] = g.el / g.exposure
        g["observed_default_rate"] = g.defaults / g.loans
        conc.append({"book": name, "dimension": dim, "segments": len(g),
                     "top_n": top_n, "top_n_exposure_share": float(g.exposure_share.nlargest(top_n).sum()),
                     "top_n_default_share": float(g.default_share.nlargest(top_n).sum()),
                     "hhi_exposure": hhi(g.exposure_share.values), "hhi_expected_loss": hhi(g.el_share.values),
                     "hhi_defaults": hhi(g.default_share.values), "hhi_equal_split": 1 / len(g)})
        for k, r in g.iterrows():
            segs.append({"book": name, "dimension": dim, "segment": k, **r.to_dict()})
    return s, conc, segs


# ------------------------------------------------------------------ default correlation and Vasicek
def bvn(k: float, rho: float) -> float:
    return float(multivariate_normal(mean=[0, 0], cov=[[1, rho], [rho, 1]]).cdf([k, k]))


def estimate_rho(cells: pd.DataFrame) -> dict[str, float]:
    """Method of moments: across cells, observed variance of default rates minus binomial noise
    = Phi2(k, k; rho) - p^2, with k = Phi^-1(p)."""
    p = cells.defaults.sum() / cells.loans.sum()
    dr = cells.defaults / cells.loans
    var_obs = float(np.var(dr, ddof=1))
    noise = float(np.mean(p * (1 - p) / cells.loans))
    var_sys = var_obs - noise
    k = norm.ppf(p)
    rho = 0.0 if var_sys <= 0 else brentq(lambda r: bvn(k, r) - p * p - var_sys, 1e-6, 0.95)
    return {"cells": len(cells), "mean_loans_per_cell": float(cells.loans.mean()), "pooled_default_rate": float(p),
            "var_observed": var_obs, "var_binomial_noise": noise, "var_systematic": var_sys,
            "default_correlation": var_sys / (p * (1 - p)) if var_sys > 0 else 0.0, "asset_correlation_rho": rho}


def vasicek(book: pd.DataFrame, rho: float, lgd: float, sims: int, buckets: int, qs: list[float], seed: int) -> dict[str, float]:
    ead_lgd = (book.loan_amnt * book.ead_share * lgd).values
    b = pd.qcut(book.pd.rank(method="first"), buckets, labels=False).values
    E = np.bincount(b, weights=ead_lgd, minlength=buckets)
    P = np.bincount(b, weights=ead_lgd * book.pd.values, minlength=buckets) / E      # EL-consistent bucket PD
    expo = book.loan_amnt.sum()
    z = np.random.default_rng(seed).standard_normal(sims)
    kk = norm.ppf(P)
    L = np.zeros(sims)
    for j in range(0, sims, 20000):
        zz = z[j:j + 20000, None]
        L[j:j + 20000] = norm.cdf((kk[None, :] - np.sqrt(rho) * zz) / np.sqrt(1 - rho)) @ E
    L /= expo
    out = {"rho": rho, "simulations": sims, "expected_loss_rate_analytic": float(E @ P / expo), "expected_loss_rate_sim": float(L.mean())}
    for q in qs:
        out[f"loss_rate_p{q * 100:g}"] = float(np.quantile(L, q))
    out["unexpected_loss_p99_minus_el"] = out["loss_rate_p99"] - out["expected_loss_rate_sim"]
    return out


# ------------------------------------------------------------------ scenarios
def shock(raw: pd.DataFrame, s: dict[str, float]) -> pd.DataFrame:
    d = raw.copy()
    f_inc = 1 + s["income_pct"] / 100
    d["annual_inc"] = d.annual_inc * f_inc
    d["dti"] = d.dti / f_inc + s["dti_points"]
    rate0 = pd.to_numeric(d.int_rate.astype(str).str.rstrip("%"), errors="coerce")
    n = pd.to_numeric(d.term.astype(str).str.extract(r"(\d+)")[0], errors="coerce")
    amt0 = d.loan_amnt.astype(float)
    amt1 = amt0 * (1 + s["loan_amount_pct"] / 100)

    def annuity(P, rate):
        r = rate / 1200
        return P * r / (1 - (1 + r) ** (-n))
    base = annuity(amt0, rate0)
    d["installment"] = d.installment * annuity(amt1, rate0 + s["rate_pp"]) / base
    d["loan_amnt"] = amt1
    if s["emp_years"]:
        idx = d.emp_length.map({v: i for i, v in enumerate(EMP)})
        new = (idx + s["emp_years"]).clip(0, 10)
        d["emp_length"] = np.where(idx.notna(), new.map(lambda i: EMP[int(i)] if pd.notna(i) else None), d.emp_length)
        d["emp_length"] = d.emp_length.astype(raw.emp_length.dtype)
    return d


def run() -> None:
    cfg = load_config()
    c9a, champ, seed = cfg["phase9a"], cfg["phase9"]["champion"], cfg["seeds"]["global"]
    z = norm.ppf(0.5 + cfg["splits"]["interval_level"] / 2)
    a = (1 - cfg["splits"]["interval_level"]) / 2
    log_test_access(9, "phase9a_analysis", "test features re-read with label masked (scenarios, OOD); labels only from test_predictions.parquet")
    with log_stage("portfolio:load"):
        fz = Frozen(cfg)
        pred = pd.read_parquet(PROC / "test_predictions.parquet")
        lab = pred[pred.model == champ].sort_values("id").reset_index(drop=True)
        raw = masked_test_plus(cfg)
        base = fz.score(raw)
        assert (base.id.values == lab.id.values).all()
        assert np.max(np.abs(base.pd.values - lab.pd_cal.values)) < 1e-9, "frozen champion must reproduce the saved test PDs"
        assert (base.affordability_status.values == lab.affordability_status.values).all()
        tr = make_features(load_raw(["train"], cfg, "core"), cfg)
        edges = np.quantile(tr.annual_inc.dropna(), np.linspace(0, 1, 6)[1:-1])
        b = pd.read_csv(REPORTS / "bands.csv"); b = b[b.model == champ].set_index("band")
        book = base.assign(default_12m=lab.default_12m.values, census_region=lab.census_region.values,
                           term_stratum=lab.term_stratum.values, vintage=lab.vintage.values,
                           income_band=income_band(lab.annual_inc, edges),
                           band=np.where(base.pd > b.loc["High", "pd_from"], "High", np.where(base.pd > b.loc["Medium", "pd_from"], "Medium", "Low")))
        book["decision"] = fz.decide(book.pd.values, book.affordability_status.values, book.ood_flag.values)
        book[["id", "ead_share", "ood_flag", "decision", "band", "income_band"]].to_parquet(PROC / "test_derived_phase9a.parquet", index=False)

    # ---- portfolio and concentration --------------------------------------------------------------
    with log_stage("portfolio:concentration"):
        books = {"all_test_loans": book, "policy_approved": book[book.decision == "approve"]}
        summ, conc, segs = [], [], []
        for name, bk in books.items():
            s, c, g = portfolio(bk, name, c9a["concentration_dims"], c9a["concentration_top_n"], fz.lgd)
            summ.append(s); conc += c; segs += g
        for name, bk in books.items():
            for bnd in ("Low", "Medium", "High"):
                summ[[x["book"] for x in summ].index(name)][f"band_share_{bnd}"] = float((bk.band == bnd).mean())
        pd.DataFrame(summ).to_csv(REPORTS / "portfolio_summary.csv", index=False)
        pd.DataFrame(conc).to_csv(REPORTS / "concentration.csv", index=False)
        pd.DataFrame(segs).to_csv(T / "concentration_segments.csv", index=False)

    # ---- default correlation (development data only) and loss distribution ------------------------
    with log_stage("portfolio:correlation"):
        cc = c9a["correlation"]
        dev = duckdb.sql(f"""SELECT s.issue_month_idx, s.default_12m, r.addr_state FROM '{SPLITS_PARQUET}' s
                             JOIN '{interim_path(cfg, "hf_lc_accepted")}' r ON TRY_CAST(r.id AS BIGINT) = s.id
                             WHERE s.split_oot IN ({", ".join(repr(x) for x in cc["estimate_on"])})""").df()
        assert "test" not in cc["estimate_on"]
        dev = dev[dev.issue_month_idx > dev.issue_month_idx.max() - cc["window_months"]]
        dev["vintage"] = dev.issue_month_idx
        dev["census_region"] = dev.addr_state.map(CENSUS_REGION).fillna("unknown")
        rho_rows = []
        for dims in cc["cell_dims"]:
            cells = dev.groupby(dims).default_12m.agg(loans="size", defaults="sum").reset_index()
            cells = cells[cells.loans >= 500]
            rho_rows.append({"cells_by": "x".join(dims), "dev_months": int(dev.issue_month_idx.nunique()),
                             "dev_loans": len(dev), **estimate_rho(cells)})
        rho_df = pd.DataFrame(rho_rows)
        rho_df.to_csv(T / "default_correlation.csv", index=False)
        rho_est = float(rho_df.set_index("cells_by").loc["vintage", "asset_correlation_rho"])
        dist = []
        grid = [("estimated (vintage cells, development data)", rho_est)] + [("assumed", r) for r in cc["assumed_grid"]]
        grid += [("estimated (vintage x region cells, development data)", float(rho_df.set_index("cells_by").loc["vintagexcensus_region", "asset_correlation_rho"]))]
        for name, bk in books.items():
            for lbl, r in grid:
                if r <= 0:
                    dist.append({"book": name, "rho_source": lbl, "rho": r, "note": "rho <= 0: no systematic variance detected"}); continue
                dist.append({"book": name, "rho_source": lbl, **vasicek(bk, r, fz.lgd, cc["simulations"], cc["pd_buckets"], cc["quantiles"], seed),
                             "note": "portfolio statistic, not a regulatory capital figure; one-factor large-portfolio approximation"})
        pd.DataFrame(dist).to_csv(REPORTS / "loss_distribution.csv", index=False)

    # ---- hypothetical stress scenarios ---------------------------------------------------------------
    with log_stage("portfolio:scenarios"):
        sd = yaml.safe_load((ROOT / "configs" / "scenario_definitions.yaml").read_text())
        assert sd["label"] == "hypothetical"
        res = []
        for sname, s in sd["scenarios"].items():
            sc = base if sname == "baseline" else fz.score(shock(raw, s))
            dec = fz.decide(sc.pd.values, sc.affordability_status.values, sc.ood_flag.values)
            frame = sc.assign(decision=dec, term_stratum=book.term_stratum.values, census_region=book.census_region.values,
                              band_baseline=book.band.values)
            frame["ead_amt"] = frame.loan_amnt * frame.ead_share
            frame["el"] = frame.pd * fz.lgd * frame.ead_amt
            for dim in ["all", "term_stratum", "census_region", "band_baseline"]:
                groups = [("all", frame)] if dim == "all" else list(frame.groupby(dim))
                for k, g in groups:
                    app = g.decision == "approve"
                    res.append({"scenario": sname, "label": "hypothetical", "segment_dimension": dim, "segment": k, "loans": len(g),
                                **{ch: s[ch] for ch in s}, "mean_pd": g.pd.mean(), "lgd": fz.lgd, "mean_ead_share": g.ead_share.mean(),
                                "exposure": g.loan_amnt.sum(), "expected_loss": g.el.sum(), "expected_loss_rate": g.el.sum() / g.loan_amnt.sum(),
                                "approval_rate": app.mean(), "refer_rate": (g.decision == "refer").mean(), "decline_rate": (g.decision == "decline").mean(),
                                "approved_book_el_rate": g.el[app].sum() / g.loan_amnt[app].sum() if app.any() else np.nan,
                                "unaffordable_share": (g.affordability_status == "unaffordable").mean(),
                                "reading": "model sensitivity to a feature shock, not a forecast"})
        scen = pd.DataFrame(res)
        b0 = scen[(scen.scenario == "baseline")].set_index(["segment_dimension", "segment"])
        for col in ["mean_pd", "expected_loss_rate", "approval_rate"]:
            scen[f"{col}_change_vs_baseline"] = scen[col].values - b0.loc[list(zip(scen.segment_dimension, scen.segment)), col].values
        scen.to_csv(REPORTS / "scenario_results.csv", index=False)

    # ---- margin-of-safety policy on test ------------------------------------------------------------
    with log_stage("portfolio:policy"):
        y, p, amt = book.default_12m.values, book.pd.values, book.loan_amnt.values
        ead_amt = amt * book.ead_share.values
        mult = cfg["economics"]["margin_of_safety"]["severe_pd_multiplier"]
        counts = bootstrap_counts(len(y), cfg["evaluation"]["bootstrap_resamples"], seed)
        trade = []
        for m in cfg["economics"]["margin_of_safety"]["grid"]:
            d = fz.decide(p, book.affordability_status.values, book.ood_flag.values, m)
            app = d == "approve"
            st = decision_stats(y, ~app, amt, p, fz.margin, fz.lgd)
            boots = pd.DataFrame([decision_stats(y, ~app, amt, p, fz.margin, fz.lgd, w) for w in counts])
            n_app, d_app = int(app.sum()), int(y[app].sum())
            lo, hi = wilson(d_app, n_app, z) if n_app else (np.nan, np.nan)
            ps = np.minimum(p * mult, 1)
            trade.append({"margin_of_safety": m, "chosen_before_test": m == fz.m, "approve_pd_max": fz.be / (1 + m),
                          "approval_rate": app.mean(), "refer_rate": (d == "refer").mean(), "decline_rate": (d == "decline").mean(),
                          "approved_loans": n_app, "approved_defaults": d_app, "bad_rate_approved": d_app / n_app if n_app else np.nan,
                          "bad_rate_approved_lo": lo, "bad_rate_approved_hi": hi,
                          "approved_el_rate": float((p * fz.lgd * ead_amt)[app].sum() / amt[app].sum()) if n_app else np.nan,
                          "realised_profit_per_unit": st["realised_profit_per_unit"],
                          "realised_profit_lo": float(boots.realised_profit_per_unit.quantile(a)),
                          "realised_profit_hi": float(boots.realised_profit_per_unit.quantile(1 - a)),
                          "expected_profit_per_unit_base": st["expected_profit_per_unit"],
                          "expected_profit_per_unit_severe": float(np.sum(amt * app * ((1 - ps) * fz.margin - ps * fz.lgd)) / amt.sum()),
                          "realised_profit_on_approved_exposure": float(np.sum(amt * app * ((1 - y) * fz.margin - y * fz.lgd)) / amt[app].sum()) if n_app else np.nan,
                          "ood_referrals": int(((policy_decisions(p, book.affordability_status.values, fz.be, m) == "approve") & book.ood_flag.values).sum())})
        trade = pd.DataFrame(trade)
        trade["severe_budget_met"] = trade.expected_profit_per_unit_severe >= 0
        trade.to_csv(REPORTS / "policy_tradeoff.csv", index=False)
        fr = []
        prev = pd.read_csv(REPORTS / "fairness_audit.csv")
        prev = prev[prev.model == champ].set_index(["dimension", "group"])
        for dim in c9a["fairness"]["groups"]:
            for k, g in book.groupby(dim):
                if len(g) < 100:
                    continue
                app = g.decision == "approve"
                n_app, d_app = int(app.sum()), int(g.default_12m[app].sum())
                lo, hi = wilson(d_app, n_app, z) if n_app else (np.nan, np.nan)
                fr.append({"dimension": dim, "group": k, "protected_attribute": False, "loans": len(g), "defaults": int(g.default_12m.sum()),
                           "approve_rate": app.mean(), "refer_rate": (g.decision == "refer").mean(), "decline_rate": (g.decision == "decline").mean(),
                           "bad_rate_approved": d_app / n_app if n_app else np.nan, "bad_rate_approved_lo": lo, "bad_rate_approved_hi": hi,
                           "recall_of_defaults": float((~app & (g.default_12m == 1)).sum() / max(g.default_12m.sum(), 1)),
                           "ood_flag_rate": g.ood_flag.mean(),
                           "score_cutoff_approval_ratio": float(prev.loc[(dim, k), "approval_ratio_to_highest"]) if (dim, k) in prev.index else np.nan})
        pf = pd.DataFrame(fr)
        pf["policy_approval_ratio_to_highest"] = pf.approve_rate / pf.groupby("dimension").approve_rate.transform("max")
        pf["tolerance"] = c9a["fairness"]["approval_ratio_min"]
        pf["flag"] = pf.policy_approval_ratio_to_highest < pf.tolerance
        pf["gap_widened_by_policy"] = pf.policy_approval_ratio_to_highest < pf.score_cutoff_approval_ratio
        pf.to_csv(REPORTS / "policy_fairness.csv", index=False)

    write_json(T / "portfolio_summary.json", {"rho_estimated_vintage": rho_est, "margin_of_safety": fz.m,
                                              "decision_shares": book.decision.value_counts(normalize=True).to_dict()})
    pd.set_option("display.width", 250)
    print(pd.DataFrame(summ).T.to_string())
    print(pd.DataFrame(conc).round(4).to_string(index=False))
    print(rho_df.round(5).to_string(index=False))
    print(pd.DataFrame(dist)[["book", "rho_source", "rho", "expected_loss_rate_sim", "loss_rate_p95", "loss_rate_p99", "loss_rate_p99.9"]].round(4).to_string(index=False))
    print(scen[scen.segment_dimension == "all"][["scenario", "mean_pd", "mean_ead_share", "expected_loss_rate", "approval_rate", "refer_rate", "decline_rate",
                                                 "approved_book_el_rate", "unaffordable_share", "approval_rate_change_vs_baseline"]].round(4).to_string(index=False))
    print(trade[["margin_of_safety", "chosen_before_test", "approval_rate", "refer_rate", "decline_rate", "bad_rate_approved", "approved_el_rate",
                 "realised_profit_per_unit", "realised_profit_lo", "realised_profit_hi", "expected_profit_per_unit_severe", "severe_budget_met"]].round(4).to_string(index=False))
    print(pf[["dimension", "group", "loans", "approve_rate", "refer_rate", "bad_rate_approved", "policy_approval_ratio_to_highest",
              "score_cutoff_approval_ratio", "flag", "gap_widened_by_policy"]].round(4).to_string(index=False))


if __name__ == "__main__":
    from src.portfolio import run as _run
    _run()
