# EDA findings — Phase 3 (2026-12-17), training split only

**Rows read:** out-of-time `train` only: 1,116,432 loans issued 2007-06 → 2016-06, 36,754 12-month
defaults (rate 0.03292). The loader asserts `split_oot == 'train'` (`src/eda.py`), and a test checks
the row count against `split_summary.csv`. No validation, calibration or test rows were read.
Code: `src/eda.py`. Decisions are recorded in `configs/default.yaml` → `features` for Phase 4.

Each finding below gives its evidence, then the decision it drives.

---

### 1. Size, types, duplicates (`tables/eda_overview.json`)
99 eligible columns: 87 float, 9 text, 3 integer. 0 duplicate feature rows, and 0 duplicate ids
(Phase 0). Loans per year grow from 251 (2007) to 421,095 (2015). 2015–2016 make up 58% of
train.
**→ Decision:** no de-duplication needed. Train is dominated by 2014–2016, so older years
contribute little; the "train from 2013" sensitivity (decision 4) costs few rows.

### 2. Target balance (`eda_overview.json`)
3.29% default in train, against 3.74–3.83% in the later sets (Phase 2).
**→ Decision:** no resampling and no class weights by default (rule 7). Calibrate on the
calibration set (Phase 7), because the base rate moves upward after train.

### 3. Missingness follows the calendar (`figures/eda_missing_by_year.png`, `tables/eda_missingness.csv`)
* 16 joint and secondary-applicant fields: ≥ 99.6% missing in train. Joint applications only
  appear in train's last months.
* 14 bureau fields switch on in December 2015 (77.3–80.4% missing in train). For example,
  `open_acc_6m` is 94.9% missing in 2015 and 0.0% in 2016; `il_util` is 95.6% and 13.5%.
* 34 fields are 2–10% missing in train, almost all a bureau block that switches on in 2012–2013
  (missing only in 2007–2012 rows).
* Missing-versus-present default rates for the Dec-2015 block (3.10% versus 3.95%) mostly reflect
  the era: present rows are 2016 loans, and 2016 had a higher base rate.

**→ Decisions:**
* **Exclude the 30 era-limited fields** (16 joint/secondary + 14 Dec-2015) from the Tier A core.
  A model cannot learn their effect from about 7 months of train, and their missingness in train
  encodes the date.
* **Keep the 2012/2013 block**, impute it, and add **no missing indicator** for it. The brief's
  rule: a column that starts being filled later is a process change, not a signal.

### 4. Structural missingness (`eda_missingness.csv`, `within_year_gap_missing_minus_present`)
`mths_since_last_delinq` (50.6% missing), `mths_since_last_record` (84.0%), `mths_since_recent_inq`
(14.1%) and the other months-since fields are missing when the event never happened. Within the
same year, missing-versus-present default gaps are small: +0.09 pp (last delinquency), −0.41 pp
(last record), −1.40 pp (recent inquiry).
**→ Decisions:**
* Keep the 8 structural-missing fields with an imputed value **plus a missing indicator**
  (indicator = "no such event").
* Weakness: before 2012 some of these fields were not collected at all, so the indicator also
  mixes in "not collected" for those rows. Phase 5 runs a **train-from-2013-01 sensitivity** to
  measure whether this matters.

### 5. Coding change in 2007–2008 (`tables/eda_sentinel_coding_by_year.csv`)
Share of non-missing `mths_since_last_record` equal to 0: 95.1% (2007), 77.8% (2008), 1.4% (2009),
0.0% (2010–2016). `mths_since_last_delinq`: 64.1% / 31.3% / 0.1% / ≈ 0. Meanwhile `delinq_2yrs = 0`
stays at 79–90% every year, so borrowers did not change. The sentinel did: "no event" was stored
as 0 until 2008, and as missing afterwards.
**→ Decision:** for loans issued ≤ 2008, recode `mths_since_last_record` and
`mths_since_last_delinq` values of 0 to missing (1,813 loans affected at most).

### 6. Impossible and sentinel values (`tables/eda_impossible_values.json`, `eda_outliers.csv`)
29 loans with income ≤ 0. DTI: 1 negative, 68 above 100 (max 999, a sentinel), 33 missing. 4,345
loans with revolving utilisation above 100% (max 892%; over-limit is possible). Income up to
$9.57M.
**→ Decisions:**
* Income ≤ 0, DTI < 0 and DTI > 100 become missing.
* Revolving utilisation above 100% is kept, because over-limit accounts are a real state.
* All numeric features are capped at train p0.5 / p99.5, fitted inside the pipeline.

### 7. Default rate by band, the expected signs (`figures/eda_default_by_band.png`, `tables/eda_band_direction.csv`)
Rate in the lowest → highest of 10 equal-frequency bands (Spearman of band order vs rate):

| Feature | Lowest band | Highest band | ρ | Expected sign |
|---|---|---|---|---|
| annual_inc | 4.45% | 2.41% | −0.99 | − |
| credit_history_months | 4.36% | 2.58% | −1.00 | − |
| fico_range_low | 4.50% | 1.72% | −1.00 | − |
| dti | 2.57% | 5.29% | +0.96 | + |
| inq_last_6mths (3 bands) | 2.97% | 5.74% | +1.00 | + |
| revol_util | 3.22% | 3.94% | +0.77 | + (dip in bands 2–4) |
| loan_amnt | 3.42% | 3.92% | +0.32 | none (non-monotone; only the top band stands out) |
| int_rate (lender set) | 0.68% | 8.39% | +1.00 | + |

**→ Decisions:**
* These signs seed the Phase 4 expected-direction table and the monotone constraints for
  income, history, FICO, DTI, inquiries and utilisation.
* **No constraint on loan_amnt.** Loan size alone is weak, so Phase 4 builds loan-to-income
  instead.
* `int_rate` is the strongest single ranker but stays in the lender set only (Phase 1).

### 8. Categories (`figures/eda_default_by_category.png`, `tables/eda_default_by_category.csv`)
* **term:** 60-month loans default at 4.17% against 2.93% for 36-month.
* **grade** rises A 0.81% → G 13.78% (lender set).
* **verification_status:** Verified 4.09% against Not Verified 2.31%. LendingClub verifies the
  applicants it judges riskier, so this is its process, not borrower honesty.
* **purpose:** from credit_card 2.32% to small_business 6.63%. educational (326 loans) and
  renewable_energy (709) are thin.
* **home_ownership:** OTHER / NONE / ANY hold 144 / 45 / 3 loans.
* **emp_length:** missing is 5.4% of loans at 4.42%, the highest of any level.

**→ Decisions:**
* Keep term, purpose, home_ownership and emp_length.
* Merge OTHER/NONE/ANY into OTHER, and merge purpose levels under 1,000 train loans into "other".
* Treat emp_length missing as its own level, since it is informative.
* Confirms `verification_status` stays out of the core (lender set).

### 9. Redundant pairs (`tables/eda_redundant_pairs.csv`, |Spearman| ≥ 0.90, seeded 200k-row sample)
fico_range_low/high 1.000; open_acc/num_sats 0.998; num_actv_rev_tl/num_rev_tl_bal_gt_0 0.990;
tot_cur_bal/tot_hi_cred_lim 0.977; loan_amnt/installment 0.961; total_bal_il/total_il_high_credit_limit
0.958; tot_cur_bal/avg_cur_bal 0.928.
**→ Decisions:**
* Drop fico_range_high, num_sats, num_rev_tl_bal_gt_0, tot_hi_cred_lim and avg_cur_bal.
* installment stays in the lender set only (it embeds the rate).
* total_bal_il is already excluded (Dec-2015 block).
* Correlated groups are kept together when SHAP importance is ranked (Phase 9).

### 10. Distributions (`figures/eda_distributions.png`)
Income is heavy-tailed (shown on a log scale). DTI, utilisation and balances have long right
tails.
**→ Decision:** the p0.5/p99.5 caps above. The WoE scorecard bins absorb the remaining skew.
Trees need no transform.

### 11. Affordability inputs (module due Phase 4)
annual_inc, dti, loan_amnt, term and revol_bal are present. Installment exists but embeds
LendingClub's rate.
**→ Decision:**
* The **Tier A PD** uses rate-free ratios: loan-to-income, and (loan_amnt / term) / monthly income.
* The **affordability output** (separate from the PD, computed when the rate is known) may use
  the actual installment.
* Liquidity, expenses and income stability are not observed.

---

## Counts after the Phase 3 decisions (applied in Phase 4)
92 candidate inputs − 29 era-limited (the 30th, `verification_status_joint`, is already in the lender
set) − 5 redundant = **58 core Tier A raw inputs**, before derived features. The 7-column lender set
is kept for the with-grade-and-rate comparison.
