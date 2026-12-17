"""Phase 1 target: 12-month default flag, population filters and their counts.

Definition (configs/default.yaml `target`, fixed before outcomes were computed):
  default_12m = 1 if the loan reached 90+ DPD or was charged off within `horizon_months`
  of its issue month. The file has no delinquency or charge-off date, so the 90+ DPD month
  is approximated as (last payment month, or issue month if never paid) + default_lag_months.
  A loan already charged off (or in LendingClub's 'Default' status) by the snapshot is
  capped at the snapshot month, because it must have defaulted by then.

Population: issue month inside the observation window (so every loan has a full 12-month
horizon before the snapshot), excluding the 'Does not meet the credit policy' loans.
Loans issued after the window are immature (outcome unknown): dropped and counted.
"""
from __future__ import annotations

from typing import Any

import duckdb
import numpy as np
import pandas as pd

from src.data_loader import interim_path
from src.utils import REPORTS, ROOT, load_config, log_stage, write_json

T = REPORTS / "tables"
TARGET_PARQUET = ROOT / "data" / "interim" / "target_base.parquet"


def month_index(s: pd.Series, fmt: str = "%b-%Y") -> pd.Series:
    """'Mar-2018' -> integer months since year 0 (NaN stays NaN). Month arithmetic stays exact."""
    d = pd.to_datetime(s, format=fmt, errors="coerce")
    return d.dt.year * 12 + d.dt.month - 1


def ym_index(ym: str) -> int:
    """'2018-03' -> the same integer month index."""
    y, m = ym.split("-")
    return int(y) * 12 + int(m) - 1


def label_frame(df: pd.DataFrame, tcfg: dict[str, Any], lag: int | None = None) -> pd.DataFrame:
    """Add population_status, default_month_idx and default_12m to a loan frame.

    Needs columns: issue_d, last_pymnt_d, loan_status (LendingClub text formats).
    Pure function of its inputs and the target config, so it is unit-testable.
    """
    lag = tcfg["default_lag_months"] if lag is None else lag
    horizon = tcfg["horizon_months"]
    snap = ym_index(tcfg["snapshot_month"])
    first = ym_index(tcfg["observation_window"]["first_issue_month"])
    last = ym_index(tcfg["observation_window"]["last_issue_month"])

    out = df.copy()
    issue = month_index(out["issue_d"])
    lastpay = month_index(out["last_pymnt_d"])
    status = out["loan_status"].astype(str)

    # Anchor: last payment month, never earlier than issue; issue month if never paid
    anchor = np.fmax(lastpay.fillna(issue), issue)
    dflt = anchor + lag
    already_defaulted = status.isin(["Charged Off", "Default"])
    dflt = np.where(already_defaulted, np.fmin(dflt, snap), dflt)
    is_default_status = status.isin(tcfg["default_statuses"])

    pop = np.select(
        [status.str.startswith(tcfg["exclude_statuses_prefix"]),
         issue.isna(),
         issue < first,
         issue > last],
        ["excluded_credit_policy", "excluded_no_issue_date", "excluded_before_window",
         "excluded_immature"],
        default="in_population",
    )
    out["issue_month_idx"] = issue
    out["population_status"] = pop
    out["default_month_idx"] = np.where(is_default_status, dflt, np.nan)
    hit = is_default_status & (dflt <= issue + horizon) & (dflt <= snap)
    out["default_12m"] = np.where(pop == "in_population", hit.astype(float), np.nan)
    return out


def _load() -> pd.DataFrame:
    p = interim_path(load_config(), "hf_lc_accepted")
    return duckdb.sql(
        f"""SELECT TRY_CAST(id AS BIGINT) AS id, issue_d, last_pymnt_d, loan_status,
                   TRY_CAST(trim(replace(term, 'months', '')) AS INT) AS term_months
            FROM '{p}' WHERE loan_amnt IS NOT NULL"""
    ).df()


def term_assumption_check(lab: pd.DataFrame, tcfg: dict[str, Any]) -> pd.DataFrame:
    """Lifetime default on fully matured cohorts vs constant-hazard extension of the 12m rate.

    A cohort (issue year x term) is matured when issue + term + lag <= snapshot, so its
    whole contractual life is observed. Lifetime default = default status reached by the
    snapshot (any time). Constant hazard predicts 1 - (1 - r12) ** (term / 12).
    """
    snap = ym_index(tcfg["snapshot_month"])
    d = lab[lab.population_status == "in_population"].copy()
    d = d[d.issue_month_idx + d.term_months + tcfg["default_lag_months"] <= snap]
    d["lifetime_default"] = d.default_month_idx.notna() & (d.default_month_idx <= snap)
    d["issue_year"] = (d.issue_month_idx // 12).astype(int)
    g = d.groupby(["term_months", "issue_year"]).agg(
        loans=("id", "size"), defaults_12m=("default_12m", "sum"),
        lifetime_defaults=("lifetime_default", "sum")).reset_index()
    g["rate_12m"] = g.defaults_12m / g.loans
    g["lifetime_rate_observed"] = g.lifetime_defaults / g.loans
    g["lifetime_rate_constant_hazard"] = 1 - (1 - g.rate_12m) ** (g.term_months / 12)
    g["observed_over_constant_hazard"] = g.lifetime_rate_observed / g.lifetime_rate_constant_hazard
    return g.round(4)


def snapshot_evidence(cfg: dict[str, Any]) -> dict[str, Any]:
    """Latest months of the servicing date columns: the basis for target.snapshot_month."""
    p = interim_path(cfg, "hf_lc_accepted")
    out = {}
    for c in ["last_pymnt_d", "next_pymnt_d", "last_credit_pull_d"]:
        top = duckdb.sql(f"""SELECT strftime(strptime({c}, '%b-%Y'), '%Y-%m') AS month, count(*) AS n
                             FROM '{p}' WHERE {c} IS NOT NULL GROUP BY 1 ORDER BY 1 DESC LIMIT 3""").df()
        out[c] = top.to_dict(orient="records")
    out["snapshot_month_config"] = cfg["target"]["snapshot_month"]
    return out


def build() -> None:
    cfg = load_config()
    tcfg = cfg["target"]
    with log_stage("target:build"):
        write_json(T / "snapshot_evidence.json", snapshot_evidence(cfg))
        raw = _load()
        lab = label_frame(raw, tcfg)

        pop_counts = lab.population_status.value_counts().to_dict()
        inpop = lab[lab.population_status == "in_population"]
        counts = {
            "loans_in_file": int(len(lab)),
            "population_status_counts": {k: int(v) for k, v in pop_counts.items()},
            "in_population": int(len(inpop)),
            "defaults_12m": int(inpop.default_12m.sum()),
            "default_rate_12m": round(float(inpop.default_12m.mean()), 5),
            "first_issue_month": tcfg["observation_window"]["first_issue_month"],
            "last_issue_month": tcfg["observation_window"]["last_issue_month"],
            "history_years_in_window": round(
                (ym_index(tcfg["observation_window"]["last_issue_month"])
                 - ym_index(tcfg["observation_window"]["first_issue_month"]) + 1) / 12, 2),
            "status_by_label": inpop.groupby(["loan_status", "default_12m"]).size()
                                    .rename("n").reset_index().to_dict(orient="records"),
        }
        write_json(T / "target_counts.json", counts)

        bm = inpop.groupby("issue_month_idx").agg(loans=("id", "size"), defaults_12m=("default_12m", "sum"))
        bm["default_rate_12m"] = (bm.defaults_12m / bm.loans).round(5)
        bm.index = [f"{i // 12}-{i % 12 + 1:02d}" for i in bm.index.astype(int)]
        bm.rename_axis("issue_month").to_csv(T / "target_by_issue_month.csv")

        sens = []
        for k in tcfg["default_lag_sensitivity"]:
            lk = label_frame(raw, tcfg, lag=k)
            ip = lk[lk.population_status == "in_population"]
            sens.append({"default_lag_months": k, "in_population": len(ip),
                         "defaults_12m": int(ip.default_12m.sum()),
                         "default_rate_12m": round(float(ip.default_12m.mean()), 5),
                         "used": k == tcfg["default_lag_months"]})
        pd.DataFrame(sens).to_csv(T / "target_lag_sensitivity.csv", index=False)

        ta = term_assumption_check(lab, tcfg)
        ta.to_csv(T / "term_assumption_check.csv", index=False)
        tac = cfg["regulatory_mode"]["modes"]["nepal_nfrs9"]["term_assumption"]
        elig = ta[ta.loans >= tac["multiplier_min_cohort_loans"]]
        worst = float(elig.observed_over_constant_hazard.max())
        write_json(T / "term_assumption_multiplier.json", {
            "rule": tac["multiplier_rule"], "eligible_cohorts": int(len(elig)),
            "max_ratio": round(worst, 4), "multiplier": float(np.ceil(worst * 20) / 20),
            "binding_cohort": elig.loc[elig.observed_over_constant_hazard.idxmax(),
                                       ["term_months", "issue_year"]].astype(int).to_dict()})

        # Independent check against the Zenodo reference target (ever charged off vs fully paid)
        z = duckdb.sql(f"""SELECT id, "Default" AS zenodo_default
                           FROM '{interim_path(cfg, "zenodo_lc_granting")}'""").df()
        x = inpop.merge(z, on="id", how="left")
        x["zenodo_default"] = x.zenodo_default.map({0: "0_fully_paid", 1: "1_charged_off"}).fillna("not_in_zenodo")
        xt = x.groupby(["zenodo_default", "default_12m"]).size().rename("n").reset_index()
        xt.to_csv(T / "target_vs_zenodo.csv", index=False)

        lab.loc[:, ["id", "issue_month_idx", "term_months", "loan_status", "population_status",
                    "default_month_idx", "default_12m"]].to_parquet(TARGET_PARQUET, index=False)

    print({k: v for k, v in counts.items() if k != "status_by_label"})
    print(pd.DataFrame(counts["status_by_label"]).to_string(index=False))
    print(pd.DataFrame(sens).to_string(index=False))
    print(xt.to_string(index=False))
    print(ta.to_string(index=False))


if __name__ == "__main__":
    build()
