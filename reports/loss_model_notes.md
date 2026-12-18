# Loss model notes (Phase 8A, 2026-12-18)

**Not a provision.** IFRS 9 and CECL require lifetime, forward-looking, discounted estimates
and governance that this project does not have. Nothing here is an accounting figure.

## Targets
Post-default columns are used **only as targets** (Phase 1 `lgd_ead_target_only`). They come from
train defaults (`default_12m = 1`; 36,754 loans).

| Component | Definition | Train mean |
|---|---|---|
| EAD share | `(funded_amnt − total_rec_prncp) / funded_amnt`: principal still outstanding at default | 0.907 |
| LGD | `1 − (recoveries − collection_recovery_fee) / (funded_amnt − total_rec_prncp)`, clipped to [0, 1] | 0.905 |
| Realised 12-month loss | for a 12-month default, `EAD amount − net recoveries`; otherwise 0 | — |

## Method
Inputs are the **application-time** Phase 4 features only, so LGD and EAD are known at
application, like PD. All models use fixed XGBoost settings (`configs/default.yaml` →
`phase8a.loss`), are fitted on train defaults, and are judged on validation defaults
(10,129) and calibration defaults (6,024).

* **LGD, two-part model,** because 24.6% of train defaults recover nothing:
  `P(no recovery) × 1 + (1 − P(no recovery)) × E[LGD | some recovery]`.
* **EAD share:** a regression on the same inputs. Baseline: the train mean by term.
* **Expected loss** = calibrated PD (champion `xgb_monotone`) × LGD × EAD share × loan amount.

## Results (`reports/lgd_metrics.csv`, `reports/ead_metrics.csv`, `tables/expected_loss_*.csv`)
**LGD: the model does NOT beat the flat baseline.**
* On validation its MAE is 0.0610 against 0.0600 for flat LGD (difference +0.0010
  [+0.0008, +0.0013]), and its R² is −0.004.
* Whether anything is recovered is barely predictable at application: AUC 0.59 on
  validation, 0.57 on calibration, against 0.71 on train, which is overfitting.
* **Decision: use the flat train-mean LGD (0.905).** Recovery depends on collection and
  debt-sale processes after default, which application data cannot see.

**EAD: the model beats the by-term baseline, modestly.**
* Validation MAE 0.0399 against 0.0405 (−0.0006 [−0.0008, −0.0004]); R² 0.18.
* Calibration split: −0.0003 [−0.0006, −0.0001].

**Expected loss against realised 12-month loss, as a share of exposure (95% interval):**

| Split | Expected loss | Realised loss |
|---|---|---|
| Validation | 3.36% [3.34, 3.37] | 3.39% [3.32, 3.46] |
| Calibration | 3.25% [3.23, 3.26] | 3.33% [3.23, 3.43] |

* By issue month (12 vintages), realised minus expected ranges from −0.31 to +0.22
  percentage points. Expected loss is below realised in 8 of 12 months.

## Assumptions and limits
1. **Recoveries may be incomplete** for loans charged off late in the window; that biases
   LGD up for the latest cohorts. The snapshot is 2019-03.
2. **LGD is undiscounted and excludes unpaid interest and fees.** It is a principal-loss ratio.
3. **The default month is approximate** (last payment + 4 months, Phase 1), so EAD is
   principal outstanding at the last payment, not at a measured default date.
4. **Approved loans only.** These are LendingClub's loans, so LGD for a different lender's
   collections process would differ.
5. **The NRB 45% minimum LGD** applies only when LGD cannot be computed. Here it can, and the
   estimate (0.905) is far above the minimum.
