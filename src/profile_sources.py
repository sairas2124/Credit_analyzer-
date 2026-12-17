"""Phase 0 profiling of each candidate source. Writes counts to reports/tables/.

Nothing here is modelling: it reads the interim Parquet (through `datasets` for the
load check, DuckDB for the counts) and records rows, columns, types, missingness,
date range and target distribution, so every Phase 0 figure has a file behind it.
"""
from __future__ import annotations

from typing import Any

import duckdb
import pandas as pd

from src.data_loader import interim_path, load_with_datasets
from src.utils import REPORTS, load_config, log_stage, write_json

TABLES = REPORTS / "tables"


def _cols(con: duckdb.DuckDBPyConnection, path: str) -> pd.DataFrame:
    """Column name, DuckDB type, null count and distinct count for every column."""
    desc = con.execute(f"DESCRIBE SELECT * FROM '{path}'").fetchdf()[["column_name", "column_type"]]
    exprs = ", ".join(
        f'count(*) - count("{c}") AS "n__{c}", approx_count_distinct("{c}") AS "d__{c}"'
        for c in desc.column_name
    )
    row = con.execute(f"SELECT count(*) AS n, {exprs} FROM '{path}'").fetchdf().iloc[0]
    desc["n_null"] = [int(row[f"n__{c}"]) for c in desc.column_name]
    desc["null_share"] = (desc.n_null / int(row["n"])).round(4)
    desc["approx_distinct"] = [int(row[f"d__{c}"]) for c in desc.column_name]
    return desc


def datasets_smoke(key: str) -> dict[str, Any]:
    """Prove the Parquet loads through `datasets`, streaming first, then in full."""
    from datasets import load_dataset

    first = next(iter(load_dataset("parquet", data_files=str(interim_path(load_config(), key)),
                                   split="train", streaming=True)))
    ds = load_with_datasets(key)
    return {"streaming_first_row_keys": len(first), "datasets_num_rows": ds.num_rows}


def profile_zenodo() -> None:
    key = "zenodo_lc_granting"
    p = str(interim_path(load_config(), key))
    con = duckdb.connect()
    with log_stage(f"profile:{key}"):
        cols = _cols(con, p)
        cols.to_csv(TABLES / f"columns_{key}.csv", index=False)
        target = con.execute(f"SELECT \"Default\" AS default_flag, count(*) n FROM '{p}' GROUP BY 1 ORDER BY 1").fetchdf()
        # issue_d is text like 'Dec-2015'; parse to a month to get the real span
        by_month = con.execute(
            f"""SELECT strptime(issue_d, '%b-%Y')::DATE AS issue_month, count(*) n,
                       sum("Default") defaults, avg("Default") default_rate
                FROM '{p}' GROUP BY 1 ORDER BY 1"""
        ).fetchdf()
        by_month.to_csv(TABLES / f"by_issue_month_{key}.csv", index=False)
        dup_ids = con.execute(f"SELECT count(*) - count(DISTINCT id) FROM '{p}'").fetchone()[0]
        out = {
            "rows": int(cols.attrs.get("n", 0)) or int(target.n.sum()),
            "columns": len(cols),
            "target_counts": {str(int(r.default_flag)): int(r.n) for r in target.itertuples()},
            "default_rate": round(float(target.loc[target.default_flag == 1, "n"].sum() / target.n.sum()), 5),
            "issue_month_min": str(by_month.issue_month.min()),
            "issue_month_max": str(by_month.issue_month.max()),
            "n_issue_months": len(by_month),
            "duplicate_ids": int(dup_ids),
            **datasets_smoke(key),
        }
    write_json(TABLES / f"profile_{key}.json", out)
    print(out)


def profile_hf() -> None:
    key = "hf_lc_accepted"
    p = str(interim_path(load_config(), key))
    con = duckdb.connect()
    with log_stage(f"profile:{key}"):
        cols = _cols(con, p)
        cols.to_csv(TABLES / f"columns_{key}.csv", index=False)
        # Footer rows ("Total amount funded in policy code ...") have no loan_amnt
        footer = con.execute(f"SELECT count(*) FROM '{p}' WHERE loan_amnt IS NULL").fetchone()[0]
        status = con.execute(
            f"SELECT loan_status, count(*) n FROM '{p}' WHERE loan_amnt IS NOT NULL GROUP BY 1 ORDER BY 2 DESC"
        ).fetchdf()
        status.to_csv(TABLES / f"loan_status_{key}.csv", index=False)
        term = con.execute(f"SELECT term, count(*) n FROM '{p}' WHERE loan_amnt IS NOT NULL GROUP BY 1 ORDER BY 2 DESC").fetchdf()
        span = con.execute(
            f"""SELECT min(strptime(issue_d, '%b-%Y'))::DATE, max(strptime(issue_d, '%b-%Y'))::DATE,
                       min(strptime(last_pymnt_d, '%b-%Y'))::DATE, max(strptime(last_pymnt_d, '%b-%Y'))::DATE
                FROM '{p}' WHERE loan_amnt IS NOT NULL"""
        ).fetchone()
        dup_ids = con.execute(f"SELECT count(*) - count(DISTINCT id) FROM '{p}' WHERE loan_amnt IS NOT NULL").fetchone()[0]
        # Immature-cohort evidence: share of each issue year resolved by the snapshot
        con.execute(
            f"""SELECT year(strptime(issue_d,'%b-%Y')) AS issue_year, count(*) AS n,
                  sum((loan_status LIKE '%Fully Paid%' OR loan_status LIKE '%Charged Off%')::INT) AS resolved,
                  round(avg((loan_status LIKE '%Fully Paid%' OR loan_status LIKE '%Charged Off%')::INT), 3) AS resolved_share,
                  round(sum((loan_status LIKE '%Charged Off%')::INT)
                        / sum((loan_status LIKE '%Fully Paid%' OR loan_status LIKE '%Charged Off%')::INT), 3)
                        AS chargeoff_rate_among_resolved
                FROM '{p}' WHERE loan_amnt IS NOT NULL GROUP BY 1 ORDER BY 1"""
        ).fetchdf().to_csv(TABLES / f"resolution_by_issue_year_{key}.csv", index=False)
        out = {
            "rows_in_file": int(con.execute(f"SELECT count(*) FROM '{p}'").fetchone()[0]),
            "footer_rows_without_loan_amnt": int(footer),
            "loan_rows": int(status.n.sum()),
            "columns": len(cols),
            "loan_status_counts": dict(zip(status.loan_status.astype(str), status.n.astype(int))),
            "term_counts": dict(zip(term.term.astype(str), term.n.astype(int))),
            "issue_month_min": str(span[0]), "issue_month_max": str(span[1]),
            "last_pymnt_month_min": str(span[2]), "last_pymnt_month_max": str(span[3]),
            "duplicate_ids": int(dup_ids),
            **datasets_smoke(key),
        }
    write_json(TABLES / f"profile_{key}.json", out)
    print(out)


def id_overlap() -> None:
    """Do the two files describe the same loans? Match on id and compare fields."""
    cfg = load_config()
    z, h = interim_path(cfg, "zenodo_lc_granting"), interim_path(cfg, "hf_lc_accepted")
    con = duckdb.connect()
    with log_stage("profile:id_overlap"):
        r = con.execute(
            f"""WITH hz AS (SELECT TRY_CAST(id AS BIGINT) id, loan_amnt, annual_inc, loan_status, issue_d, term
                            FROM '{h}' WHERE loan_amnt IS NOT NULL)
                SELECT count(*) AS zenodo_rows,
                       count(hz.id) AS matched_in_hf,
                       sum(CASE WHEN hz.id IS NOT NULL AND z.loan_amnt = hz.loan_amnt THEN 1 ELSE 0 END) AS loan_amnt_equal,
                       sum(CASE WHEN hz.id IS NOT NULL AND z.issue_d = hz.issue_d THEN 1 ELSE 0 END) AS issue_d_equal,
                       sum(CASE WHEN hz.id IS NOT NULL AND z.revenue = hz.annual_inc THEN 1 ELSE 0 END) AS income_equal,
                       sum(CASE WHEN z."Default" = 1 AND hz.loan_status LIKE '%Charged Off%' THEN 1 ELSE 0 END) AS default1_and_charged_off,
                       sum(CASE WHEN z."Default" = 1 AND hz.loan_status = 'Default' THEN 1 ELSE 0 END) AS default1_and_status_default,
                       sum(CASE WHEN z."Default" = 0 AND hz.loan_status LIKE '%Fully Paid%' THEN 1 ELSE 0 END) AS default0_and_fully_paid,
                       sum(CASE WHEN hz.term LIKE '%36%' THEN 1 ELSE 0 END) AS matched_term_36,
                       sum(CASE WHEN hz.term LIKE '%60%' THEN 1 ELSE 0 END) AS matched_term_60
                FROM '{z}' z LEFT JOIN hz ON z.id = hz.id"""
        ).fetchdf().iloc[0]
        status_x = con.execute(
            f"""SELECT z."Default" AS zenodo_default, hz.loan_status, count(*) n
                FROM '{z}' z LEFT JOIN (SELECT TRY_CAST(id AS BIGINT) id, loan_status FROM '{h}') hz ON z.id = hz.id
                GROUP BY 1, 2 ORDER BY 1, 3 DESC"""
        ).fetchdf()
        status_x.to_csv(TABLES / "zenodo_vs_hf_status_crosstab.csv", index=False)
    out = {k: int(v) for k, v in r.items()}
    write_json(TABLES / "zenodo_vs_hf_id_overlap.json", out)
    print(out)
    print(status_x.to_string(index=False))


if __name__ == "__main__":
    profile_zenodo()
    profile_hf()
    id_overlap()
