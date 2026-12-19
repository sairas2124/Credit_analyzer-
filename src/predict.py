"""Phase 10: score applicants from a serving bundle (no training data, no reports needed at runtime).

Decision rule = reports/policy_rule.md with every line live:
  1 decline   PD > break-even, or affordability unaffordable
  2 refer     break-even/(1+m) < PD <= break-even                         near_cutoff
  3 refer     affordability stretched / not_assessable                     affordability_stretched / policy_rule
  4 refer     out-of-distribution flag                                     outside_training_population
  5 refer     a key input missing (Phase 9: missing values LOWER the PD)   policy_rule
  6 approve
Tier B does not exist in this project: feature_tier is always "A" with a tier_b_unavailable warning,
and that absence never changes the PD and never refers by itself.
"""
from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
import xgboost as xgb

from src.affordability import affordability
from src.feature_engineering import make_features
from src.preprocessing import transform
from src.reliability import rule_flags
from src.utils import ROOT

NEAR = "near_cutoff"


def _booster(raw: bytes) -> xgb.Booster:
    b = xgb.Booster()
    b.load_model(bytearray(raw))
    return b


def _dm(X: pd.DataFrame) -> xgb.DMatrix:
    names = [c.replace("<", "lt").replace("[", "(").replace("]", ")") for c in X.columns]
    return xgb.DMatrix(X.values, feature_names=names)


class Predictor:
    def __init__(self, version: str | None = None, bundle_dir: Path | None = None) -> None:
        bundle_dir = bundle_dir or ROOT / "models" / "bundles"
        version = version or (bundle_dir / "ACTIVE").read_text().strip()
        self.b = joblib.load(bundle_dir / version / "bundle.joblib")
        self.version = self.b["version"]
        self.cfg = self.b["config"]
        self.booster = _booster(self.b["booster_ubj"])
        self.ead = _booster(self.b["ead_share_model_ubj"])
        self.schema = self.b["feature_schema"]
        fl = self.b["feature_lists"]
        self.inputs = fl["numeric"] + fl["categorical"]
        self.categorical = fl["categorical"]
        e = self.b["economics"]
        self.lgd = self.b["lgd"]
        self.be = e["break_even_pd"]
        self.m = self.cfg["economics"]["margin_of_safety"]["value"]
        self.approve_max = self.be / (1 + self.m)
        self.key_inputs = self.cfg["api"]["key_inputs"]
        # empty means "no such event" for these (Phase 4 missing indicators), not an imputed value
        out_cols = list(self.b["pipeline"].get_feature_names_out()) if hasattr(self.b["pipeline"], "get_feature_names_out") else []
        self.structural_missing = {c.split("missingindicator_")[-1] for c in out_cols if "missingindicator_" in c}

    # ------------------------------------------------------------------ frame building
    def to_raw(self, recs: list[dict[str, Any]]) -> pd.DataFrame:
        rows = []
        for r in recs:
            d = {k: r.get(k) for k in self.schema if k not in ("application_month", "bureau_report_date")}
            d["issue_d"] = pd.Period(r["application_month"], "M").strftime("%b-%Y")
            d["earliest_cr_line"] = None if r.get("earliest_cr_line") is None else pd.Period(r["earliest_cr_line"], "M").strftime("%b-%Y")
            d["term"] = f" {int(r['term'])} months"
            rows.append(d)
        df = pd.DataFrame(rows)
        for c in df.columns:
            if c in self.categorical or c in ("issue_d", "earliest_cr_line", "term"):
                df[c] = df[c].astype("string")
            else:
                df[c] = pd.to_numeric(df[c], errors="coerce").astype(float)
        return df

    def _feats(self, recs):
        f = make_features(self.to_raw(recs), self.cfg)
        X = transform(self.b["pipeline"], f, self.cfg, "core").astype(np.float32)
        return f, X

    def pd_only(self, recs: list[dict[str, Any]]) -> np.ndarray:
        f, X = self._feats(recs)
        p, _ = self.b["calibrator"].predict(self.booster.predict(_dm(X)))
        return p

    def score(self, p: np.ndarray) -> np.ndarray:
        s = self.cfg["score"]
        factor = s["pdo"] / np.log(2)
        return s["base_score"] - factor * np.log(s["base_odds"]) + factor * np.log((1 - p) / p)

    # ------------------------------------------------------------------ main entry
    def predict(self, recs: list[dict[str, Any]], mode: str | None = None, explain: bool = False) -> list[dict[str, Any]]:
        mode = mode or self.cfg["regulatory_mode"]["active"]
        f, X = self._feats(recs)
        dm = _dm(X)
        p_raw = self.booster.predict(dm)
        pdc, cal_status = self.b["calibrator"].predict(p_raw)
        contrib = self.booster.predict(dm, pred_contribs=True)[:, :-1]
        owner = self._owner(list(X.columns))
        G = np.zeros((len(owner), len(self.inputs)), dtype=np.float32)
        for j, o in enumerate(owner):
            G[j, self.inputs.index(o)] = 1
        S = contrib @ G
        ead_share = np.clip(self.ead.predict(dm), 0, 1)
        aff = affordability(f.reset_index(drop=True), self.cfg["affordability"])
        flags = rule_flags(f, self.b["ood"])
        iso = self.b["ood"]["iforest"].score_samples(X.values) < self.b["ood"]["iforest_threshold"]
        ood = flags[["flag_out_of_range", "flag_missing", "flag_unseen_category"]].any(axis=1).values | iso
        scores = self.score(pdc)
        out = []
        for i, r in enumerate(recs):
            missing_key = [k for k in self.key_inputs if r.get(k) is None]
            imputed = [k for k, s in self.schema.items() if not s.get("required") and r.get(k) is None
                       and k not in ("bureau_report_date",) and k not in self.structural_missing]
            out_of_range = [k for k, s in self.schema.items() if "train_p001" in s and r.get(k) is not None
                            and not (s["train_p001"] <= float(r[k]) <= s["train_p999"])]
            p = float(pdc[i])
            a_status = aff.affordability_status.iat[i]
            reasons_ref = []
            if p > self.be or a_status == "unaffordable":
                decision = "decline"
            else:
                if p > self.approve_max:
                    reasons_ref.append(NEAR)
                if a_status == "stretched":
                    reasons_ref.append("affordability_stretched")
                if a_status == "not_assessable":
                    reasons_ref.append("policy_rule")
                if ood[i]:
                    reasons_ref.append("outside_training_population")
                if missing_key and "policy_rule" not in reasons_ref:
                    reasons_ref.append("policy_rule")
                if cal_status[i] != "calibrated":
                    reasons_ref.append("uncalibrated_stratum")
                decision = "refer" if reasons_ref else "approve"
            band = "High" if p > self.b["bands"]["High"] else "Medium" if p > self.b["bands"]["Medium"] else "Low"
            reasons = self._reasons(S[i], f.iloc[i])
            warnings = ["tier_b_unavailable: no Tier B model exists in this project; the Tier A score is returned unchanged"]
            warnings += [f"imputed:{k}" for k in imputed]
            warnings += [f"out_of_training_range:{k}" for k in out_of_range]
            warnings += [f"missing_key_input:{k}" for k in missing_key]
            if reasons["counterintuitive"]:
                warnings.append("reason_direction_review: " + ",".join(reasons["counterintuitive"]))
            res = {
                "model_version": self.version, "pd": p, "pd_raw_model": float(p_raw[i]), "score": float(scores[i]), "band": band,
                "decision": decision,
                "referral_reason": reasons_ref[0] if decision == "refer" else None,
                "referral_reasons_all": reasons_ref if decision == "refer" else [],
                "committee_queue": self.cfg["referral"]["queues"][reasons_ref[0]] if decision == "refer" else None,
                "reasons_raise": reasons["raise"], "reasons_lower": reasons["lower"], "applicant_sentence": reasons["sentence"],
                "affordability_status": a_status,
                "payment_to_income_pct": None if pd.isna(aff.payment_to_income_pct.iat[i]) else float(aff.payment_to_income_pct.iat[i]),
                "reliability": "review" if ood[i] else "normal",
                "calibration_status": str(cal_status[i]),
                "feature_tier": "A",
                "data_staleness_warning": self._staleness(r),
                "sicr_flag": "not_assessed",
                "expected_loss": self._el(p, float(ead_share[i]), float(r["loan_amnt"])),
                "regulatory": self._regulatory(mode, p, float(ead_share[i]), r),
                "warnings": warnings,
                "pd_interval": None,
            }
            if explain:
                res["shap_log_odds"] = {k: float(v) for k, v in zip(self.inputs, S[i])}
                res["shap_base_log_odds"] = float(self.booster.predict(dm, pred_contribs=True)[i, -1])
            out.append(res)
        return out

    # ------------------------------------------------------------------ helpers
    def _owner(self, cols: list[str]) -> list[str]:
        out = []
        for c in cols:
            if c in self.inputs:
                out.append(c)
            elif c.startswith("missingindicator_"):
                out.append(c[len("missingindicator_"):])
            else:
                out.append(next(k for k in self.categorical if c.startswith(k + "_")))
        return out

    def _fmt(self, v: Any, unit: str) -> str:
        if v is None or (not isinstance(v, str) and pd.isna(v)):
            return "not reported"
        fmt = {"usd": lambda x: f"${float(x):,.0f}", "pct": lambda x: f"{float(x):.0f}%", "ratio": lambda x: f"{100 * float(x):.0f}%",
               "months": lambda x: f"{float(x):.0f} months", "count": lambda x: f"{float(x):.0f}"}
        return fmt[unit](v) if unit in fmt else str(v)

    def _reasons(self, s: np.ndarray, row: pd.Series) -> dict[str, Any]:
        codes = self.b["reason_codes"]
        n_up, n_down = self.cfg["phase9"]["reasons_raise"], self.cfg["phase9"]["reasons_lower"]
        order = np.argsort(-s)
        up = [self.inputs[j] for j in order[:n_up] if s[j] > 0]
        down = [self.inputs[j] for j in order[::-1][:n_down] if s[j] < 0]

        def item(k, raised):
            c = codes[k]               # a feature without wording raises: it must never reach output
            v = self._fmt(row[k], c["unit"])
            verb = "raised" if raised else "lowered"
            text = f"{c['label']} not reported {verb} the estimated risk." if v == "not reported" else f"{c['label']} of {v} {verb} the estimated risk."
            return {"feature": k, "group": c["group"], "text": text, "shap_log_odds": float(s[self.inputs.index(k)])}
        main = [codes[k]["label"].lower() for k in up[:2]]
        return {"raise": [item(k, True) for k in up], "lower": [item(k, False) for k in down],
                "sentence": "The factors that most raised the estimated risk were " + " and ".join(main) + "." if main
                else "No factor raised the estimated risk above average.",
                "counterintuitive": [k for k in up if k in self.b["contrary_direction_features"]]}

    def _staleness(self, r: dict[str, Any]) -> str | None:
        max_age = self.cfg["regulatory_mode"]["governance"]["bureau_max_age_days"]
        if r.get("bureau_report_date") is None:
            return "not_assessed: no bureau_report_date supplied"
        if max_age is None:
            return "not_assessed: bureau_max_age_days not set (open governance decision)"
        app = pd.Period(r["application_month"], "M").to_timestamp(how="end").date()
        age = (app - date.fromisoformat(str(r["bureau_report_date"]))).days
        return f"stale: bureau report {age} days old (limit {max_age})" if age > max_age else None

    def _el(self, p: float, ead_share: float, amt: float) -> dict[str, Any]:
        return {"amount": p * self.lgd * ead_share * amt, "pd_12m": p, "lgd": self.lgd, "ead_share": ead_share, "ead_amount": ead_share * amt,
                "assumptions": "12-month PD x flat LGD (train recoveries, undiscounted, principal only) x modelled EAD share; "
                               "not a provision; realised loss not validated on the test set"}

    def _regulatory(self, mode: str, p: float, ead_share: float, r: dict[str, Any]) -> dict[str, Any]:
        rm = self.cfg["regulatory_mode"]
        mc = rm["modes"][mode]
        term = int(r["term"])
        ta = rm["modes"]["nepal_nfrs9"]["term_assumption"]
        life = min(1.0, ta["multiplier"] * (1 - (1 - p) ** (term / 12)))
        common = {"mode": mode, "compliance_claim": rm["compliance_claim"], "verified_by_human": rm["verified_by_human"]}
        lgd = {"value": self.lgd, "flag": "estimated_from_recoveries (flat; LendingClub train defaults)"}
        ead = {"value": ead_share * float(r["loan_amnt"]), "basis": "modelled share of principal outstanding at default"}
        if mode == "nepal_nfrs9":
            floor = mc["pd"]["floor"]
            return {**common, "status": "partial: parameters not checked by a named human against the current NRB text",
                    "pd_12m": {"raw": p, "floored": max(p, floor), "floor": floor, "floor_binds": p < floor},
                    "pd_lifetime_or_term_assumption": {"value": life, "label": "assumption_based", "term_months": term,
                                                       "method": f"min(1, {ta['multiplier']} x constant-hazard extension of pd_12m)"},
                    "lgd": lgd, "ead": ead, "sicr_flag": "not_assessed", "history_years_behind_pd": 9}
        if mode == "basel_irb":
            return {**common, "status": "partial: pd_floor and LGD basis not supplied by the user", "pd_12m": p,
                    "pd_floor": mc["pd_floor"], "lgd": {**lgd, "downturn": mc["lgd"]["downturn"]}, "ead": ead, "maturity_months": term}
        if mode == "ifrs9":
            return {**common, "status": "partial: entity SICR policy not supplied", "pd_12m": p,
                    "pd_lifetime": {"value": life, "label": "assumption_based"}, "lgd": lgd, "ead": ead, "stage": "not_assessed_at_intake"}
        return {**common, "status": "partial: reasonable-and-supportable forecast period not supplied",
                "pd_lifetime_over_contractual_term": {"value": life, "label": "assumption_based", "term_months": term},
                "lgd": lgd, "ead": ead, "forecast_months": mc["forecast"]["reasonable_and_supportable_months"]}
