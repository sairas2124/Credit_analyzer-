# Gate report — Phase 8A: Loss, timing and reliability (2026-12-18)

**Status: GATE PASSED by user on 2026-12-18.** Open questions unanswered; defaults kept: no macro series; lifetime PD stays assumption_based (constant hazard x 1.85).

You gave no module list at the Phase 8 gate, so every module the data supports was run.
Settings were fixed in `configs/default.yaml` → `phase8a` before any 8A result. Everything is
fitted on train and judged on validation and calibration; **the test set is untouched**. A test
checks the 8A outputs for test IDs and the code for test access.

`make phase8a` rebuilds the phase in about 3 minutes. 5 new tests; **71/71 pass**.

## Modules and evidence
| Module | Ran? | Evidence | Against its baseline on validation |
|---|---|---|---|
| Loss and exposure | yes | `lgd_metrics.csv`, `ead_metrics.csv`, `tables/expected_loss_*.csv`, `loss_model_notes.md` | **LGD misses** flat LGD; **EAD beats** its baseline |
| Time to default | yes (partial) | `survival_metrics.csv`, `time_dependent_metrics.csv`, `tables/cox_*.csv` | **Misses** the classifier at 12 months; **beats** its constant-hazard extension at 24 months |
| Uncertainty and OOD | yes | `ood_flags.csv`, `reliability_by_flag.csv`, `subgroup_metrics.csv`, `tables/pd_interval_coverage.csv` | Flag **weakly informative**; PD interval coverage **borderline** |
| Macro context | **skipped** | — | Needs an external series you would choose and approve |
| Tier B alternative data | **skipped** | — | No alternative data in the dataset |

### Loss and exposure (`reports/loss_model_notes.md`)
* **LGD** (two-part, because 24.6% of train defaults recover nothing) **fails the flat
  baseline**.
  * Validation MAE is 0.0610 against 0.0600 (+0.0010 [+0.0008, +0.0013]); R² −0.004.
  * Whether anything is recovered is barely predictable at application: AUC 0.59, against 0.71
    on train.
  * **Explained miss.** Recovery depends on post-default collections that application data
    cannot see. The flat LGD of 0.905 is kept.
* **EAD beats its baseline**, modestly: validation MAE −0.0006 [−0.0008, −0.0004], R² 0.18.
* **Expected loss** (PD × flat LGD × EAD) compared with realised 12-month loss:
  * Validation: **3.36%** of exposure against **3.39% [3.32, 3.46]**.
  * Calibration: 3.25% against 3.33% [3.23, 3.43].
  * By vintage, realised minus expected runs from −0.31 to +0.22 percentage points, with
    expected loss below realised in 8 of 12 months.

### Time to default (`survival_metrics.csv`, `time_dependent_metrics.csv`)
* **Events in train:** 1,116,432 loans, with 194,680 defaults, 569,745 prepayments (the
  competing event) and 352,007 censored over the full follow-up.
* **Models.** Cause-specific Cox on the scorecard's 18 WoE features (statsmodels, 300k-row
  sample) and gradient-boosted Cox (XGBoost). **The random survival forest was not run:** its
  only Python implementation would downgrade scikit-learn and pandas and change every earlier
  result.
* **Proportional hazards:** 13 of 18 covariates violate it at p < 0.01, but every correlation
  with time is ≤ 0.08. Loan term is the strongest (`tables/cox_ph_test.csv`).
* **Validation** (no loan is censored before 24 months, so all censoring weights are 1; checked
  in code):

| Horizon | Model | AUC | ΔAUC vs classifier [95%] | Mean predicted vs observed |
|---|---|---|---|---|
| 12 months | classifier (champion) | **0.698** | — | 3.92% vs 3.83% |
| 12 months | XGBoost-Cox | 0.690 | −0.008 [−0.010, −0.006] | 3.16% vs 3.83% |
| 12 months | Cox (scorecard features) | 0.655 | −0.043 [−0.047, −0.039] | 3.16% vs 3.83% |
| 24 months | classifier, constant-hazard extension | 0.684 | — | **7.60% vs 11.23%** |
| 24 months | **XGBoost-Cox** | **0.694** | **+0.009 [+0.008, +0.011]** | 10.23% vs 11.23% |
| 24 months | Cox (scorecard features) | 0.668 | −0.017 [−0.019, −0.014] | 10.18% vs 11.23% |

**Which wins and why.**
* **At 12 months the classifier wins.** It is trained for exactly that target and calibrated.
* **At 24 months XGBoost-Cox wins.** A constant hazard understates risk in the second year, as
  Phase 1 found (hence the 1.85 lifetime multiplier).
* **The classifier stays the PD**, because the selection rule covers the 12-month PD.
  XGBoost-Cox is evidence for replacing the constant-hazard lifetime assumption. That would
  need a dated addendum and a Phase 9 test comparison.

### Uncertainty and reliability
* **OOD flag** (`ood_flags.csv`, `reliability_by_flag.csv`). Components: range, missingness,
  unseen category and isolation forest; the threshold was set on validation for a 2% total rate.
  * Rates: 2.0% of validation, 2.25% of calibration and 1.35% of train.
  * Flagged loans default at **4.27% [3.76, 4.85]** against 3.82% for unflagged ones, and their
    AUC is 0.694 against 0.699. On the held-out calibration split, AUC is 0.661 against 0.702
    and the slope is 0.81 against 1.01.
  * **The intervals overlap, so the flag is only weakly informative.** It is kept as a referral
    trigger for governance, not because it predicts worse outcomes.
* **PD interval** (binned Wilson from the calibration split; `tables/pd_interval_coverage.csv`):
  * **Coverage on validation is 0.90 against nominal 0.95**: 18 of 20 bins.
  * This is at the edge of the ±0.05 tolerance, on only 20 bins. **Publishable by the rule,
    but borderline.**
* **Subgroups** (`subgroup_metrics.csv`; champion, challenger and benchmark):
  * The champion's AUC is 0.69–0.71 across vintages, terms and census regions.
  * **Weakest group: the lowest income fifth (Q1), AUC 0.659 [0.646, 0.672], slope 0.87.**
  * Missing income: 61 loans, too few to measure.

## Pass conditions
| Condition | Result |
|---|---|
| Each module that ran matches or beats its baseline, or the miss is explained | **Met**: LGD miss explained (flat kept); EAD beats; survival misses at 12 months (explained: the classifier targets it) and beats at 24 months; OOD flag weakly informative, stated |
| Test set untouched | **Met**, enforced by a test |
| A challenger is adopted only by a dated addendum to selection_rule.md | **Met**: none adopted. Tier A stays |
| Evidence files | `lgd_metrics.csv`, `ead_metrics.csv`, `survival_metrics.csv`, `ood_flags.csv`, `subgroup_metrics.csv` present. `macro_ablation.csv` and `tier_a_vs_ab.csv` were **not produced** (modules skipped; `extension_plan.csv` gives the reasons) |

## What would make this result wrong?
1. **Recovery data may be incomplete** for later cohorts, biasing LGD up.
2. **Survival levels are uncalibrated.** 12-month CIF is 3.16% against 3.83%, the same drift
   Phase 7 corrected for the classifier. AUC comparisons are fair; level comparisons favour the
   calibrated classifier at 12 months.
3. **The 24-month win compares a model built for timing with a crude extension.** It shows the
   constant hazard is wrong, not that XGBoost-Cox is a validated lifetime PD.
4. **PD interval coverage was measured on 20 bins.** Measured that way, 0.90 against 0.95 is
   not precise.
5. **The OOD threshold was set on validation.** The held-out calibration split gives a similar
   rate (2.25%), but the performance gap there rests on 151 flagged defaults.

## Open questions for you
1. **Macro context:** add an external macro series (for example, US unemployment by month)?
   That needs your approval to download, and a choice of source.
2. **Lifetime PD:** keep the constant-hazard × 1.85 assumption (labelled `assumption_based`),
   or adopt XGBoost-Cox for the term structure by a dated addendum, to be tested in Phase 9?
