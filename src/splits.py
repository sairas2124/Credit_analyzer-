"""Phase 2: chronological splits by issue month, plus a seeded random split for comparison.

Rule (configs/default.yaml `splits`): order in-population loans by issue month; each split
boundary is the month whose cumulative loan share is nearest the cumulative target
(train, train+validation, train+validation+calibration); the `gap_months` months after each
boundary belong to no split (dropped and counted). Whole months only, so no issue month
appears in two sets. The random split assigns the same population (gap loans included) to
the four sets with the same target shares and a fixed seed; it exists only as the
comparison the brief asks for and never drives a decision.
"""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
from scipy.stats import norm

from src.target import TARGET_PARQUET, ym_index
from src.utils import REPORTS, ROOT, load_config, log_stage, log_test_access, write_json

SPLITS = ["train", "validation", "calibration", "test"]
SPLITS_PARQUET = ROOT / "data" / "processed" / "splits.parquet"


def idx_to_ym(i: int) -> str:
    return f"{i // 12}-{i % 12 + 1:02d}"


def boundaries(monthly: pd.Series, shares: dict[str, float], gap: int) -> dict[str, dict[str, str]]:
    """Month ranges for each split from loans-per-month counts (index = month idx, sorted)."""
    cum = monthly.cumsum() / monthly.sum()
    months = list(monthly.index)
    targets = np.cumsum([shares[s] for s in SPLITS])[:-1]
    ends = [int((cum - t).abs().idxmin()) for t in targets]
    out, start = {}, months[0]
    for s, end in zip(SPLITS, ends + [months[-1]]):
        out[s] = {"first": idx_to_ym(start), "last": idx_to_ym(end)}
        start = end + 1 + gap
    return out


def assign(month_idx: pd.Series, dates: dict[str, dict[str, str]]) -> pd.Series:
    """Map each issue month to its split name, or 'gap'."""
    out = pd.Series("gap", index=month_idx.index, dtype=object)
    for s in SPLITS:
        lo, hi = ym_index(dates[s]["first"]), ym_index(dates[s]["last"])
        out[(month_idx >= lo) & (month_idx <= hi)] = s
    return out


def wilson(k: int, n: int, z: float) -> tuple[float, float]:
    if n == 0:
        return (np.nan, np.nan)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (c - h, c + h)


def summarise(df: pd.DataFrame, col: str, scheme: str, z: float) -> pd.DataFrame:
    rows = []
    for s, g in df.groupby(col, sort=False):
        k, n = int(g.default_12m.sum()), len(g)
        lo, hi = wilson(k, n, z)
        rows.append({"scheme": scheme, "split": s, "first_issue_month": idx_to_ym(int(g.issue_month_idx.min())),
                     "last_issue_month": idx_to_ym(int(g.issue_month_idx.max())),
                     "n_months": g.issue_month_idx.nunique(), "loans": n, "share_of_population": round(n / len(df), 4),
                     "defaults": k, "default_rate": round(k / n, 5), "rate_ci95_low": round(lo, 5),
                     "rate_ci95_high": round(hi, 5)})
    order = {s: i for i, s in enumerate(SPLITS + ["gap"])}
    return pd.DataFrame(rows).sort_values("split", key=lambda s: s.map(order))


def plot_monthly(df: pd.DataFrame, dates: dict[str, dict[str, str]]) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    m = df.groupby("issue_month_idx").agg(loans=("id", "size"), d=("default_12m", "sum"))
    m["rate"] = m.d / m.loans
    x = pd.to_datetime([idx_to_ym(int(i)) + "-01" for i in m.index])
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(11, 6.5), sharex=True, height_ratios=[2, 1])
    a1.plot(x, m.rate * 100, color="#1f4e79", lw=1.4)
    a2.bar(x, m.loans / 1000, width=25, color="#9aa5b1")
    shade = {"train": "#ffffff", "validation": "#e8f0f8", "calibration": "#f4ecdf", "test": "#f8e3e3"}
    label_y = {"train": 0.97, "validation": 0.97, "calibration": 0.90, "test": 0.97}
    for s in SPLITS:
        lo = pd.Timestamp(dates[s]["first"] + "-01")
        hi = pd.Timestamp(dates[s]["last"] + "-01") + pd.offsets.MonthEnd(0)
        for a in (a1, a2):
            a.axvspan(lo, hi, color=shade[s], zorder=0)
        a1.text(lo, label_y[s], f" {s}", transform=a1.get_xaxis_transform(), va="top", fontsize=8, color="#444")
    a1.set_ylabel("12-month default rate (%)")
    a1.set_title("12-month default rate stays level to the last cohort (2018-03): no immature-cohort fall-off")
    a2.set_ylabel("Loans issued (thousands)")
    a2.set_xlabel("Issue month")
    fig.tight_layout()
    out = REPORTS / "figures" / "default_rate_by_issue_month.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=130)
    plt.close(fig)


def build() -> dict[str, Any]:
    cfg = load_config()
    sc = cfg["splits"]
    z = float(norm.ppf(0.5 + sc["interval_level"] / 2))
    with log_stage("splits:build"):
        t = pd.read_parquet(TARGET_PARQUET)
        df = t[t.population_status == "in_population"].sort_values("id").reset_index(drop=True)
        monthly = df.groupby("issue_month_idx").size().sort_index()
        dates = boundaries(monthly, {s: sc[s] for s in SPLITS}, sc["gap_months"])
        df["split_oot"] = assign(df.issue_month_idx, dates)

        rng = np.random.default_rng(cfg["seeds"]["global"])
        df["split_random"] = rng.choice(SPLITS, size=len(df), p=[sc[s] for s in SPLITS])

        summ = pd.concat([summarise(df, "split_oot", "out_of_time", z),
                          summarise(df, "split_random", "random", z)])
        summ["meets_min_defaults"] = np.where(summ.split.isin(["validation", "calibration", "test"]),
                                              summ.defaults >= sc["min_defaults_per_eval_set"], np.nan)
        summ.to_csv(REPORTS / "split_summary.csv", index=False)
        write_json(REPORTS / "tables" / "split_dates.json",
                   {"rule": "boundary = month with cumulative share nearest the cumulative target; "
                            f"{sc['gap_months']} gap month(s) after each boundary", "dates": dates})
        df[["id", "issue_month_idx", "default_12m", "split_oot", "split_random"]].to_parquet(SPLITS_PARQUET, index=False)
        plot_monthly(df, dates)
        log_test_access(2, "split_counts", "loan and default counts with Wilson interval for the test months; "
                                           "no features, no model")
    print(dates)
    print(summ.to_string(index=False))
    return dates


if __name__ == "__main__":
    build()
