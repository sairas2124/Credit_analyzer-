# Target definition — fixed in Phase 1 (2026-12-17)

Set in `configs/default.yaml` → `target` before any outcome was computed. Changes after
this phase need a logged, user-approved reason (CLAUDE.md rule 3). Code: `src/target.py`;
tests: `tests/test_target.py`.

## Definition
**`default_12m = 1`** if the loan reached **90+ days past due or was charged off within 12
months of its issue month**. Otherwise 0, provided the loan was observed for the full 12
months.

* **Default statuses:** `Charged Off`, `Default`, `Late (31-120 days)`. `In Grace Period`
  and `Late (16-30 days)` are not defaults.
* **Default month (approximated):** the file has no delinquency or charge-off date, so it
  is (last payment month, or issue month if never paid) + **4 months**. *Assumption:* the
  missed instalment falls due in the month after the last payment, and 90 DPD is reached
  about three months later. Loans already `Charged Off` or `Default` at the snapshot are
  capped at the snapshot month, because they defaulted by then.
* **Horizon:** 12 months (`horizon_months`), as `nepal_nfrs9` requires for `pd_12m`. The PD is
  modelled directly at 12 months, not converted from another window. Its default timing is
  approximated, and is labelled so.
* **Snapshot:** 2019-03. Evidence: the latest `last_pymnt_d` is 2019-03 (853,003 loans) and
  `next_pymnt_d` is 2019-04 for 912,221 loans (`reports/tables/snapshot_evidence.json`).

## Observation window and population (`reports/tables/target_counts.json`)
| Step | Loans |
|---|---|
| Loans in file | 2,260,668 |
| Excluded: "Does not meet the credit policy" (2007–2010, different underwriting policy) | 2,749 |
| Excluded: immature (issued after 2018-03, so the 12-month outcome is unknown at the snapshot) | 387,378 |
| **In population** (issued 2007-06 to 2018-03) | **1,870,541** |
| **12-month defaults** | **65,647 (rate 0.03510)** |

**Unresolved loans.** For a 12-month target, "unresolved" means a loan whose 12-month
outcome is not yet known, which is the 387,378 immature loans; they are dropped and
counted. Loans that are still `Current` but were observed for 12 months *are* resolved for
this target (no default within 12 months), so they stay in. Dropping them would recreate the
vintage bias found in Phase 0.

**Immature-cohort check.** The 12-month default rate shows no fall-off at the end of the
window. The last three months are 2018-01 0.03599, 2018-02 0.03680 and 2018-03 0.03964
(`reports/tables/target_by_issue_month.csv`). Phase 2 plots this in full.

Label by status inside the population: Charged Off 65,506 defaults / 198,569 not (charged
off after month 12); Late 31–120 140 / 16,258; Default 1 / 36; Fully Paid, Current, In Grace
and Late 16–30 all 0.

## Sensitivity to the timing assumption (`reports/tables/target_lag_sensitivity.csv`)
| Lag (months) | 12-month defaults | Rate |
|---|---|---|
| 1 (first missed payment) | 102,002 | 0.05453 |
| **4 (used)** | **65,647** | **0.03510** |
| 6 | 43,592 | 0.02330 |

The level of `pd_12m` depends strongly on this assumption: a factor of about 2.3 between lag
1 and lag 6. Rank-ordering metrics (AUC, KS) are less exposed than calibration level. Every
`pd_12m` figure must carry this caveat. The lag was set from the 90-DPD convention, not
chosen from these results.

## Independent check against the Zenodo target (`reports/tables/target_vs_zenodo.csv`)
| Zenodo label | default_12m = 0 | default_12m = 1 |
|---|---|---|
| 0 (fully paid) | 1,047,220 | **0** |
| 1 (charged off, any time) | 198,540 | 65,473 |
| not in Zenodo (current, late or immature-excluded) | 559,134 | 174 |

No loan Zenodo calls fully paid is a 12-month default here. The 174 defaults outside
Zenodo are loans in `Late (31-120)` or `Default` status, which Zenodo leaves out by design.

## Lifetime PD and term assumption (`reports/tables/term_assumption_check.csv`)
`nepal_nfrs9` asks for a lifetime PD or a documented conservative term assumption. No
validated survival model exists yet (Phase 8A), so:

**PD_lifetime (assumption_based) = min(1, 1.85 × [1 − (1 − pd_12m)^(term/12)])**, where term is
the contractual 36 or 60 months.

On fully matured cohorts (issue + term + lag ≤ snapshot), plain constant hazard
**under-states** observed lifetime default. The ratio observed / constant-hazard is
1.16–1.84 across the 12 cohorts with at least 1,000 loans, and 3.06 for the 251-loan 2007
cohort. Constant hazard alone is therefore not conservative. The multiplier 1.85 is the
largest ratio among cohorts with ≥ 1,000 loans (36-month, 2014: 1.838), rounded up to 0.05
(`reports/tables/term_assumption_multiplier.json`; a test keeps the config equal to it). It
is an assumption fitted on 2007–2015 cohorts, labelled `assumption_based` everywhere, and
never called an empirically validated lifetime PD.

## NFRS 9 history check (section 11(a): at least 5 years)
The window covers 10.83 years of issue months (`history_years_in_window`). The 2.5% PD floor
applies. The history is US LendingClub's, not a Nepali bank's.

## What would make this target wrong
* If LendingClub's last payment date is not close to the start of the final delinquency
  (partial payments, hardship plans), default months are placed too late and some 12-month
  defaults are labelled 0.
* `Fully Paid` loans that were 90+ DPD inside 12 months and then cured are labelled 0. There
  is no payment history to detect them.
* If the snapshot were earlier than 2019-03 for some records, the latest cohorts would not
  have a full horizon. The Phase 2 vintage plot is the check.
