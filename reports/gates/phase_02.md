# Gate report — Phase 2: Splits (2026-12-17)

**Status: GATE PASSED by user on 2026-12-17.** 12-month embargo question unanswered: brief default (one-month gap) kept.

## What was done
* Split the 1,870,541 in-population loans by whole issue months into train / validation /
  calibration-and-threshold / test, with one gap month after each boundary (`src/splits.py`).
  The rule: each boundary is the month whose cumulative loan share is nearest 0.60 / 0.75 / 0.85.
* Built a seeded random split of the same population for comparison only.
* Plotted the 12-month default rate and loan volume by issue month, with the splits shaded.
* Computed PSI for all 99 eligible features (92 candidate inputs + 7 lender-pricing), train
  versus each later set. Bins were fitted on train only (`src/stability.py`). Value-only PSI
  is reported alongside, to separate value drift from missingness changes.
* 7 new tests (`tests/test_splits.py`); 26/26 pass (`reports/test_log.txt`).
  `make splits test` rebuilds the phase.

## Evidence (`reports/split_summary.csv`, `reports/tables/split_dates.json`)
| Split (out-of-time) | Issue months | Loans | Share | Defaults | Default rate [95% Wilson] |
|---|---|---|---|---|---|
| train | 2007-06 → 2016-06 (109) | 1,116,432 | 0.597 | 36,754 | 0.03292 [0.03259, 0.03325] |
| *gap* | 2016-07, 2017-04, 2017-09 | 104,092 | 0.056 | 4,261 | (dropped) |
| validation | 2016-08 → 2017-03 (8) | 264,749 | 0.142 | 10,129 | 0.03826 [0.03753, 0.03900] |
| calibration | 2017-05 → 2017-08 (4) | 158,756 | 0.085 | 6,024 | 0.03795 [0.03702, 0.03890] |
| test | 2017-10 → 2018-03 (6) | 226,512 | 0.121 | 8,479 | 0.03743 [0.03666, 0.03822] |

The random comparison split gives 0.03504–0.03522 in every set, because it mixes all years.

`reports/figures/default_rate_by_issue_month.png`: no fall-off at the end of the window.
The rate rises from about 2.5% (early 2014) to about 4% (mid-2016) just before validation;
2007–2009 months are noisy because volumes are tiny.

`reports/tables/psi_features.csv` (99 features):
| Driver | Count | Features |
|---|---|---|
| stable (PSI < 0.10) | 32 | incl. loan_amnt, term, purpose, annual_inc, dti, emp_length, home_ownership, earliest_cr_line, delinquency counts |
| missingness only | 41 | bureau fields LendingClub added in 2012–2016 (e.g. 14 fields 77% missing in train, 0% later) |
| absent in train (≥ 99% missing) | 16 | joint and secondary-applicant fields |
| value drift | 10 | **shifted:** int_rate (0.80 on validation), application_type (0.54 on test), initial_list_status (0.34); **watch:** sub_grade, revol_util, fico_range_low/high (0.12 on test), bc_util, percent_bc_gt_75, bc_open_to_buy |

## Pass conditions
| Condition | Result |
|---|---|
| No date overlap | **Met**: whole months; test checks no month is in two sets and a gap month separates each pair |
| ≥ 500 defaults in each evaluation set | **Met**: 10,129 / 6,024 / 8,479 |
| Immature cohorts trimmed | **Met**: trimmed in Phase 1 (issue ≤ 2018-03); the figure confirms no end-of-window fall-off |
| Split summary, default rate by month, feature stability | **Met** |

## Test-set access before Phase 9 (`reports/test_access_log.csv`)
The brief's Phase 2 gate needs test-set loan and default counts and feature PSI, so those
aggregates were read. No model has seen the test set. Each run appends a row (6 rows from
development reruns). Two earlier runs of `src/splits.py`, made before the logger existed,
read the same counts and are not in the file. The Phase 9 test-open log, which must have
exactly one entry, is separate and does not exist yet.

## Deviations
* **Test share 12.1%, not 15%.** The three gap months take 5.6%, and whole-month boundaries
  were kept rather than splitting a month.

## Decisions made / alternatives rejected
* **Nearest-cumulative-share boundaries** rather than fixed calendar dates: the rule is
  stated, so the dates follow from it.
* **One-month gap** (the brief's value), **not a 12-month gap.** Consequence: train labels
  are realised up to 2017-06, inside the validation window. A model trained on these rows
  could not have been built on 2016-08. The out-of-time result therefore measures
  generalisation to *later borrowers*, not a fully realistic deployment simulation. A
  12-month embargo would cost about 12% of the population; available as a Phase 8 backtest
  variant if you want it.
* **Value-only PSI added.** Plain PSI floored at ε turns a vanishing missing bin into PSI ≈ 0.4,
  which would have labelled 41 stable-valued features "shifted".

## What would make this result wrong?
1. **The default-rate rise (3.29% train → 3.74–3.83% later) is real drift.** A model fitted on
   train will under-predict PD in later periods until recalibrated. That is why Phase 7
   calibrates on the 2017-05 → 2017-08 set, not on train.
2. **Era features.** 57 features change missingness between train and later sets (35 of them are ≥ 50% missing in train). A
   tree can learn "missing = old era = lower default rate", which is not a borrower signal.
   Phase 3/4 must decide: drop them, restrict them, or keep them with missing indicators
   and prove the indicators are stable.
3. **Lender-pricing drift.** int_rate shifts sharply (0.80), so the with-grade-and-rate
   comparison set will be less stable than the core set.

## Open questions
* Do you want a 12-month-embargo variant added to the Phase 8 backtests? (Default: no;
  the brief's one-month gap is used.)
