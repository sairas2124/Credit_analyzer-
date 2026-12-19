"""Phase 10: render README.md, MODEL_CARD.md and docs/monitoring.md from templates in docs/templates/.

Every number in those documents comes from a placeholder that reads a file under reports/ (or the
config), so no figure is typed by hand. tests/test_docs.py fails when a template holds a bare
decimal or percentage, or when a rendered document is out of date.

Placeholders:
  {{j:<file.json>:<dotted.path>:<fmt>}}             JSON value
  {{c:<file.csv>:<col=val&col=val>:<column>:<fmt>}}  CSV cell (filter must match exactly one row)
  {{y:<dotted.config.path>:<fmt>}}                  configs/default.yaml value
  {{t:<table name>}}                                generated table (see TABLES)
fmt: a Python format spec, or pct0 / pct1 / pct2 (x100 with that many decimals, plus %), or raw.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pandas as pd

from src.utils import ROOT, load_config

TPL = ROOT / "docs" / "templates"
OUT = {"README.md.tmpl": ROOT / "README.md", "MODEL_CARD.md.tmpl": ROOT / "MODEL_CARD.md", "monitoring.md.tmpl": ROOT / "docs" / "monitoring.md",
       "one_pager.md.tmpl": ROOT / "docs" / "one_pager.md", "interview_notes.md.tmpl": ROOT / "docs" / "interview_notes.md"}
PAT = re.compile(r"\{\{(.+?)\}\}")


def fmt(v, f: str) -> str:
    if f == "raw":
        return str(v)
    if f.startswith("pct"):
        return f"{100 * float(v):.{int(f[3:])}f}%"
    return format(float(v) if not isinstance(v, str) else v, f)


def dotted(obj, path: str):
    for k in path.split("."):
        obj = obj[int(k)] if isinstance(obj, list) else obj[k]
    return obj


def csv_cell(file: str, flt: str, col: str):
    df = pd.read_csv(ROOT / file)
    for cond in flt.split("&"):
        k, v = cond.split("=", 1)
        s = df[k]
        df = df[(s.astype(str) == v) | (pd.to_numeric(s, errors="coerce") == pd.to_numeric(pd.Series([v]), errors="coerce").iat[0])]
    if len(df) != 1:
        raise ValueError(f"{file} [{flt}] matched {len(df)} rows")
    return df.iloc[0][col]


def t_test_models() -> str:
    m = pd.read_csv(ROOT / "reports" / "final_test_metrics.csv")
    rows = ["| Model | Role | AUC [95%] | KS | Calibration slope [95%] | Mean PD vs observed | Approval at break-even |", "|---|---|---|---|---|---|---|"]
    for _, r in m.sort_values("auc", ascending=False).iterrows():
        rows.append(f"| {r.model} | {r.role} | {r.auc:.3f} [{r.auc_lo:.3f}, {r.auc_hi:.3f}] | {r.ks:.3f} | {r.cal_slope:.3f} [{r.cal_slope_lo:.3f}, {r.cal_slope_hi:.3f}] "
                    f"| {100 * r.mean_pd:.2f}% vs {100 * r.observed_rate:.2f}% | {100 * r.cutoff_approval_rate:.1f}% |")
    return "\n".join(rows)


def t_splits() -> str:
    s = pd.read_csv(ROOT / "reports" / "split_summary.csv")
    s = s[s.scheme == "out_of_time"]
    rows = ["| Split | Issue months | Loans | Defaults | Default rate [95%] |", "|---|---|---|---|---|"]
    for _, r in s.iterrows():
        rows.append(f"| {r.split} | {r.first_issue_month} to {r.last_issue_month} | {int(r.loans):,} | {int(r.defaults):,} "
                    f"| {100 * r.default_rate:.2f}% [{100 * r.rate_ci95_low:.2f}, {100 * r.rate_ci95_high:.2f}] |")
    return "\n".join(rows)


def t_backtests() -> str:
    b = pd.read_csv(ROOT / "reports" / "backtest_metrics.csv")
    p = b.pivot_table(index="model", columns="window", values="auc")
    p["mean"] = p.mean(axis=1)
    p = p.sort_values("mean", ascending=False)
    head = "| Model | " + " | ".join(p.columns) + " |\n|---|" + "---|" * len(p.columns)
    return head + "\n" + "\n".join(f"| {i} | " + " | ".join(f"{v:.3f}" for v in r) + " |" for i, r in p.iterrows())


def t_monitoring() -> str:
    cfg = load_config()["monitoring"]
    rows = ["| Signal | Metric | Warning | Action | Action taken (human decision) |", "|---|---|---|---|---|",
            f"| Population / feature drift | PSI vs reference | ≥ {cfg['psi']['warn']} | ≥ {cfg['psi']['action']} | investigate |",
            f"| Calibration | slope on matured cohort (≥ {cfg['min_defaults_for_slope']} defaults) | outside {cfg['calibration_slope']['warn_outside']} | outside {cfg['calibration_slope']['action_outside']} | recalibrate |",
            f"| Default rate by band (matured cohorts only) | observed vs binomial interval of mean PD | outside {cfg['band_default_rate']['warn_level']} interval | outside {cfg['band_default_rate']['action_level']} interval | investigate, then recalibrate |",
            f"| Discrimination | AUC drop vs reference | ≥ {cfg['auc_drop']['warn']} | ≥ {cfg['auc_drop']['action']} | retrain as challenger |",
            f"| Discrimination | KS drop vs reference | ≥ {cfg['ks_drop']['warn']} | ≥ {cfg['ks_drop']['action']} | retrain as challenger |",
            f"| Approval rate | change vs reference (pp) | ≥ {cfg['approval_rate_change_pp']['warn']} | ≥ {cfg['approval_rate_change_pp']['action']} | investigate |",
            f"| Out-of-distribution flag rate | multiple of reference rate | ≥ {cfg['ood_rate_multiple']['warn']} | ≥ {cfg['ood_rate_multiple']['action']} | investigate |",
            f"| Referrals | override rate | ≥ {cfg['referral_override_rate']['warn']} | ≥ {cfg['referral_override_rate']['action']} | review referral policy |",
            "| Referrals | volume by reason; time to resolution vs due date | trend review | past due | escalate to approver |",
            "| Stale bureau share | monthly share of stale reports | not set | not set | open decision: bureau_max_age_days |"]
    return "\n".join(rows)


def t_monitoring_demo() -> str:
    d = pd.read_csv(ROOT / "reports" / "monitoring_demo.csv")
    d = d[d.signal.isin(["calibration", "discrimination", "band default rate", "approval rate", "out-of-distribution rate"])]
    lv = d.groupby(["period", "signal"])["level"].agg(lambda s: "action" if (s == "action").any() else "warning" if (s == "warning").any() else s.iloc[0]).unstack()
    head = "| Issue month | " + " | ".join(lv.columns) + " |\n|---|" + "---|" * len(lv.columns)
    return head + "\n" + "\n".join(f"| {i} | " + " | ".join(r) + " |" for i, r in lv.iterrows())


TABLES = {"test_models": t_test_models, "splits": t_splits, "backtests": t_backtests, "monitoring": t_monitoring, "monitoring_demo": t_monitoring_demo}


def render_text(text: str) -> str:
    cfg = load_config()
    cache: dict[str, object] = {}

    def sub(m: re.Match) -> str:
        parts = m.group(1).strip().split(":")
        kind = parts[0]
        if kind == "t":
            return TABLES[parts[1]]()
        if kind == "j":
            f = parts[1]
            cache.setdefault(f, json.loads((ROOT / f).read_text()))
            return fmt(dotted(cache[f], parts[2]), parts[3])
        if kind == "c":
            return fmt(csv_cell(parts[1], parts[2], parts[3]), parts[4])
        if kind == "y":
            return fmt(dotted(cfg, parts[1]), parts[2])
        raise ValueError(m.group(0))
    return PAT.sub(sub, text)


def render() -> dict[Path, str]:
    return {out: render_text((TPL / name).read_text()) for name, out in OUT.items()}


if __name__ == "__main__":
    for path, text in render().items():
        path.write_text(text)
        print("rendered", path.relative_to(ROOT))
