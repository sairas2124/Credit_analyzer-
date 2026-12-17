"""Phase 1 time-of-availability decisions for every raw column.

Writes:
  reports/feature_availability.csv   one row per column: group, availability, use, reason
  reports/leakage_scan.csv           univariate AUC + alarm + explanation/decision
  reports/tables/null_share_by_year.csv   missingness by issue year (process-change evidence)
  reports/tables/bureau_timestamp_test.csv  evidence the bureau block was pulled at issue

The file has no per-field timestamps. Evidence used instead: LendingClub's data dictionary
wording (schema_table.csv), the bureau timestamp test below, and the leakage scan.
`use` values:
  candidate_model_input  known at application; may enter Tier A (Phase 3/4 still screen it)
  lender_pricing_set     known at decision but produced by LendingClub's own risk process;
                         only in the comparison feature set "with lender grade and rate"
  time_key / target / target_timing_only / lgd_ead_target_only   non-feature roles
  audit_and_stratum_only geographic proxy: fairness/proxy audit and calibration strata only
  excluded               never a model input
"""
from __future__ import annotations

import duckdb
import pandas as pd

from src.data_loader import interim_path
from src.target import TARGET_PARQUET
from src.utils import REPORTS, load_config, log_stage

T = REPORTS / "tables"

# ---- decision table -------------------------------------------------------------------
APP_LOAN = ["loan_amnt", "term", "purpose", "application_type"]
APP_BORROWER = ["emp_length", "home_ownership", "annual_inc", "annual_inc_joint", "dti", "dti_joint"]
APP_BUREAU = """earliest_cr_line fico_range_low fico_range_high delinq_2yrs inq_last_6mths
mths_since_last_delinq mths_since_last_record open_acc pub_rec revol_bal revol_util total_acc
collections_12_mths_ex_med mths_since_last_major_derog acc_now_delinq tot_coll_amt tot_cur_bal
open_acc_6m open_act_il open_il_12m open_il_24m mths_since_rcnt_il total_bal_il il_util open_rv_12m
open_rv_24m max_bal_bc all_util total_rev_hi_lim inq_fi total_cu_tl inq_last_12m acc_open_past_24mths
avg_cur_bal bc_open_to_buy bc_util chargeoff_within_12_mths delinq_amnt mo_sin_old_il_acct
mo_sin_old_rev_tl_op mo_sin_rcnt_rev_tl_op mo_sin_rcnt_tl mort_acc mths_since_recent_bc
mths_since_recent_bc_dlq mths_since_recent_inq mths_since_recent_revol_delinq num_accts_ever_120_pd
num_actv_bc_tl num_actv_rev_tl num_bc_sats num_bc_tl num_il_tl num_op_rev_tl num_rev_accts
num_rev_tl_bal_gt_0 num_sats num_tl_120dpd_2m num_tl_30dpd num_tl_90g_dpd_24m num_tl_op_past_12m
pct_tl_nvr_dlq percent_bc_gt_75 pub_rec_bankruptcies tax_liens tot_hi_cred_lim total_bal_ex_mort
total_bc_limit total_il_high_credit_limit revol_bal_joint sec_app_fico_range_low
sec_app_fico_range_high sec_app_earliest_cr_line sec_app_inq_last_6mths sec_app_mort_acc
sec_app_open_acc sec_app_revol_util sec_app_open_act_il sec_app_num_rev_accts
sec_app_chargeoff_within_12_mths sec_app_collections_12_mths_ex_med
sec_app_mths_since_last_major_derog""".split()
LENDER = ["grade", "sub_grade", "int_rate", "installment", "verification_status",
          "verification_status_joint", "initial_list_status"]
POST = """pymnt_plan out_prncp out_prncp_inv total_pymnt total_pymnt_inv total_rec_int total_rec_late_fee
last_pymnt_amnt next_pymnt_d last_credit_pull_d last_fico_range_high last_fico_range_low hardship_flag
hardship_type hardship_reason hardship_status deferral_term hardship_amount hardship_start_date
hardship_end_date payment_plan_start_date hardship_length hardship_dpd hardship_loan_status
orig_projected_additional_accrued_interest hardship_payoff_balance_amount
hardship_last_payment_amount debt_settlement_flag debt_settlement_flag_date settlement_status
settlement_date settlement_amount settlement_percentage settlement_term funded_amnt_inv""".split()

DECISIONS: dict[str, tuple[str, str, str, str]] = {}  # column -> (group, availability, use, reason)
for c in APP_LOAN:
    DECISIONS[c] = ("application_loan", "at_application", "candidate_model_input",
                    "chosen by the applicant on the application")
for c in APP_BORROWER:
    DECISIONS[c] = ("application_borrower", "at_application", "candidate_model_input",
                    "stated by the applicant or computed by LendingClub at application")
for c in APP_BUREAU:
    DECISIONS[c] = ("application_bureau", "at_application", "candidate_model_input",
                    "credit-report attribute; bureau_timestamp_test shows the block is dated at issue, not the snapshot")
for c in LENDER:
    DECISIONS[c] = ("lender_decision", "at_decision_by_lender", "lender_pricing_set",
                    "output of LendingClub's own underwriting/pricing (installment is a function of int_rate); "
                    "carries the lender's old model, so only in the with-grade-and-rate comparison set")
for c in POST:
    DECISIONS[c] = ("post_origination", "after_origination", "excluded",
                    "servicing, payment, hardship, settlement, later credit pull or investor funding")
DECISIONS.update({
    "id": ("identifier", "not_a_feature", "excluded", "row identifier; join key only"),
    "member_id": ("identifier", "not_a_feature", "excluded", "identifier (empty in this file)"),
    "url": ("identifier", "not_a_feature", "excluded", "contains the loan id"),
    "issue_d": ("time", "at_issue", "time_key", "issue month: split and cohort key, never a feature"),
    "loan_status": ("target", "at_snapshot", "target", "outcome at snapshot; source of default_12m"),
    "last_pymnt_d": ("post_origination", "after_origination", "target_timing_only",
                     "approximates the default month in src/target.py; never a feature"),
    "total_rec_prncp": ("post_origination", "after_origination", "lgd_ead_target_only",
                        "EAD target (funded minus principal repaid) in Phase 8A only"),
    "recoveries": ("post_origination", "after_origination", "lgd_ead_target_only", "LGD target in Phase 8A only"),
    "collection_recovery_fee": ("post_origination", "after_origination", "lgd_ead_target_only",
                                "LGD target (net recovery) in Phase 8A only"),
    "funded_amnt": ("lender_decision", "at_issue", "lgd_ead_target_only",
                    "amount LendingClub funded; exposure base for EAD; loan_amnt is the application value"),
    "policy_code": ("platform", "at_issue", "excluded", "constant (all 1) in this file"),
    "disbursement_method": ("platform", "at_issue", "excluded",
                            "constant 'Cash' until 2015; 'DirectPay' appears from 2016 (tables/disbursement_method_by_year.csv): a process change, not a borrower signal"),
    "addr_state": ("geographic_proxy", "at_application", "audit_and_stratum_only",
                   "uncontrolled geography = proxy-prone (CLAUDE.md rule 6); used for proxy audit and calibration-by-region assessment only"),
    "zip_code": ("geographic_proxy", "at_application", "excluded",
                 "3-digit zip: finer than a coarse region, proxy-prone; excluded"),
    "emp_title": ("free_text", "at_application", "excluded", "free text, surname-like/proxy rule"),
    "title": ("free_text", "at_application", "excluded", "free text loan title"),
    "desc": ("free_text", "at_application", "excluded", "free text description (may contain personal details)"),
})

PROTECTED_TOKENS = {"sex", "gender", "race", "racial", "color", "colour", "religion", "religious",
                    "national", "nationality", "origin", "marital", "married", "age", "birth", "dob",
                    "caste", "ethnic", "ethnicity", "surname", "name"}


def null_share_by_year(cfg: dict) -> pd.DataFrame:
    p = interim_path(cfg, "hf_lc_accepted")
    cols = duckdb.sql(f"SELECT column_name FROM (DESCRIBE SELECT * FROM '{p}')").df().column_name
    exprs = ", ".join(f'round(avg((r."{c}" IS NULL)::INT), 3) AS "{c}"' for c in cols)
    src = (f"FROM '{p}' r JOIN '{TARGET_PARQUET}' t ON TRY_CAST(r.id AS BIGINT) = t.id "
           f"WHERE t.population_status = 'in_population'")
    df = duckdb.sql(f"SELECT year(strptime(r.issue_d, '%b-%Y')) AS issue_year, {exprs} {src} GROUP BY 1 ORDER BY 1"
                    ).df().set_index("issue_year").T
    df["all_years"] = duckdb.sql(f"SELECT {exprs} {src}").df().T.iloc[:, 0]
    df.index.name = "column"
    return df


def bureau_timestamp_test(cfg: dict) -> pd.DataFrame:
    """Months since oldest revolving account vs account age at issue and at the snapshot."""
    p = interim_path(cfg, "hf_lc_accepted")
    snap = cfg["target"]["snapshot_month"] + "-01"
    return duckdb.sql(
        f"""WITH t AS (SELECT year(strptime(issue_d,'%b-%Y')) issue_year,
              date_diff('month', strptime(earliest_cr_line,'%b-%Y'), strptime(issue_d,'%b-%Y')) age_at_issue,
              date_diff('month', strptime(earliest_cr_line,'%b-%Y'), DATE '{snap}') age_at_snapshot,
              mo_sin_old_rev_tl_op m FROM '{p}' WHERE loan_amnt IS NOT NULL AND mo_sin_old_rev_tl_op IS NOT NULL)
            SELECT issue_year, count(*) n,
              median(m - age_at_issue) median_diff_vs_issue,
              median(m - age_at_snapshot) median_diff_vs_snapshot,
              round(avg((abs(m - age_at_issue) <= 1)::INT), 3) share_within_1m_of_issue_age,
              round(avg((abs(m - age_at_snapshot) <= 1)::INT), 3) share_within_1m_of_snapshot_age
            FROM t GROUP BY 1 ORDER BY 1"""
    ).df()


def build() -> None:
    cfg = load_config()
    alarm = cfg["target"]["leakage_auc_alarm"]
    with log_stage("availability:build"):
        schema = pd.read_csv(REPORTS / "schema_table.csv")
        schema = schema[schema.source_key == "hf_lc_accepted"].set_index("column_name")
        missing = sorted(set(schema.index) - set(DECISIONS))
        extra = sorted(set(DECISIONS) - set(schema.index))
        if missing or extra:
            raise RuntimeError(f"unclassified columns {missing}; unknown columns {extra}")

        nsy = null_share_by_year(cfg)
        nsy.to_csv(T / "null_share_by_year.csv")
        duckdb.sql(f"""SELECT year(strptime(issue_d,'%b-%Y')) AS issue_year, disbursement_method, count(*) AS n
                       FROM '{interim_path(cfg, "hf_lc_accepted")}' WHERE loan_amnt IS NOT NULL
                       GROUP BY ALL ORDER BY 1, 2""").df().to_csv(T / "disbursement_method_by_year.csv", index=False)
        bt = bureau_timestamp_test(cfg)
        bt.to_csv(T / "bureau_timestamp_test.csv", index=False)
        auc = pd.read_csv(T / "leakage_univariate_auc.csv").set_index("column")

        rows = []
        for c in schema.index:
            g, av, use, why = DECISIONS[c]
            yrs = nsy.loc[c].drop("all_years")
            filled = yrs[yrs < 0.5]
            toks = set(c.lower().split("_"))
            rows.append({
                "column": c, "group": g, "availability": av, "use": use, "reason": why,
                "meaning": schema.loc[c, "meaning"], "dtype": schema.loc[c, "column_type"],
                "null_share_in_population": float(nsy.loc[c, "all_years"]),
                "first_issue_year_mostly_filled": int(filled.index.min()) if len(filled) else None,
                "univariate_auc": auc.loc[c, "univariate_auc"],
                "protected_name_match": ",".join(sorted(toks & PROTECTED_TOKENS)) or "",
            })
        fa = pd.DataFrame(rows)
        fa.to_csv(REPORTS / "feature_availability.csv", index=False)

        # Leakage scan with a decision for every alarm
        ls = auc.reset_index().merge(fa[["column", "group", "use"]], on="column")
        model_uses = {"candidate_model_input", "lender_pricing_set"}
        ls["alarm"] = ls.univariate_auc > alarm
        ls["model_input_with_alarm"] = ls.alarm & ls.use.isin(model_uses)
        ls["decision"] = [
            ("DROPPED from all model inputs: post-origination value explains the outcome"
             if a and u not in model_uses else
             "INVESTIGATE: model-eligible column above alarm" if a else "")
            for a, u in zip(ls.alarm, ls.use)]
        ls.to_csv(REPORTS / "leakage_scan.csv", index=False)

    print(fa.groupby(["use"]).size().to_string())
    print("protected-name matches:", fa[fa.protected_name_match != ""][["column", "protected_name_match"]].to_dict("records"))
    print("alarms:", ls[ls.alarm][["column", "univariate_auc", "use"]].to_string(index=False))
    print("model inputs above alarm:", int(ls.model_input_with_alarm.sum()))
    print("max AUC among candidate_model_input:",
          ls[ls.use == "candidate_model_input"].sort_values("univariate_auc").tail(3)[["column", "univariate_auc"]].to_string(index=False))
    late = fa[(fa.use == "candidate_model_input") & (fa.first_issue_year_mostly_filled.fillna(9999) > 2008)]
    print("candidate inputs first mostly filled after 2008:\n",
          late[["column", "first_issue_year_mostly_filled", "null_share_in_population"]].to_string(index=False))
    print(bt.to_string(index=False))


if __name__ == "__main__":
    build()
