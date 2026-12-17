# Gate report — Phase 3: EDA (2026-12-17)

**Status: GATE PASSED by user on 2026-12-17.**

## What was done
* Explored the out-of-time training split only (1,116,432 loans, 36,754 defaults), covering:
  size, types, duplicates, target balance, missingness by year, coding changes, impossible
  values, outliers, distributions, Spearman redundancy, and default rate by band for income,
  loan amount, interest rate, credit-history length, DTI, FICO, utilisation and inquiries, plus
  six categoricals (`src/eda.py`).
* Wrote 11 findings, each with a decision (`reports/eda_findings.md`), and recorded the
  decisions in `configs/default.yaml` → `features`.
* 3 new tests (`tests/test_eda.py`); 29/29 pass. `make eda test` rebuilds the phase.

## Evidence
| File | Key numbers |
|---|---|
| `tables/eda_overview.json` | 1,116,432 rows, 36,754 defaults (0.03292), 99 columns, 0 duplicate feature rows |
| `figures/eda_missing_by_year.png`, `tables/eda_missingness.csv` | 16 joint/secondary fields ≥ 99.6% missing; 14 Dec-2015 bureau fields 77–80% missing; 34 fields 2–10% missing (2012/2013 block) |
| `tables/eda_sentinel_coding_by_year.csv` | zero share of `mths_since_last_record` 95.1% (2007) → 0.0% (2010+): "no event" coded 0 until 2008 |
| `tables/eda_impossible_values.json` | income ≤ 0: 29; DTI < 0: 1; DTI > 100: 68; revol_util > 100: 4,345 |
| `figures/eda_default_by_band.png`, `tables/eda_band_direction.csv` | FICO 4.50 → 1.72%; DTI 2.57 → 5.29%; income 4.45 → 2.41%; history 4.36 → 2.58%; loan_amnt non-monotone (ρ +0.32) |
| `figures/eda_default_by_category.png` | 60-month 4.17% vs 36-month 2.93%; Verified 4.09% vs Not Verified 2.31% |
| `tables/eda_redundant_pairs.csv` | 7 pairs with \|ρ\| ≥ 0.90 |
| `figures/eda_distributions.png` | heavy right tails in income, DTI, utilisation |

## Pass conditions
| Condition | Result |
|---|---|
| No validation or test rows used | **Met**: loader filters and asserts `train`; a test checks row and default counts equal the train split |
| Every finding has a decision | **Met**: 11 findings, 11 decision blocks; decisions in config |
| Every chart ends with the decision it drives | **Met**: each figure is referenced by a finding → decision in `eda_findings.md` |

## Decisions made / alternatives rejected
* **Excluded 30 era-limited fields** rather than imputing them. Rejected: keeping them with
  missing indicators, which would teach the model the calendar.
* **No missing indicators for the 2012/2013 block** (a process change); **indicators for 8
  structural fields** ("no event").
* **Recode the 2007–2008 zero sentinel** rather than dropping 2007–2008 (only 1,813 loans, but
  dropping a period to fix a coding issue hides it).
* **Rate-free affordability ratios in the PD.** Rejected: installment-to-income in the core,
  because installment embeds LendingClub's rate.
* **Core = 58 raw Tier A inputs**, plus the derived features to come in Phase 4.

## What would make this result wrong?
1. **Sample-period dominance.** 58% of train is 2015–2016, so "train" mostly describes the
   2015–2016 book. The band shapes could differ in other periods. The Phase 8 vintage
   backtests check this.
2. **Structural-missing indicators carry some era for pre-2012 rows.** The train-from-2013
   sensitivity in Phase 5 measures it.
3. **Band charts are univariate.** For example, the income effect partly overlaps FICO and
   DTI. Expected signs are for the marginal effect. Phase 4's table and the monotone
   constraints must be checked against the multivariate model (SHAP, Phase 9).
4. **Spearman on a 200k-row sample.** Pairs near 0.90 could flip with another sample. Only
   pairs at ≥ 0.928 drove drops.

## Open questions
None blocking.
