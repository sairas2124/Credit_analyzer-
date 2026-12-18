# Margin-of-safety policy rule (defined in Phase 7, 2026-12-18)

**A research framework, not a validated lending policy.** No lender, investor or regulator
has reviewed or endorsed it. Any real use needs legal and regulatory review.

## The rule
For an applicant with calibrated 12-month PD `p`, and with break-even PD
`BE = margin / (margin + LGD)`, the rule takes the first line that applies:

| Order | Condition | Decision | Reason |
|---|---|---|---|
| 1 | `p > BE`, or affordability is `unaffordable` | **decline** | PD above break-even / payment unaffordable |
| 2 | `BE / (1 + m) < p ≤ BE` | **refer** | `near_cutoff` |
| 3 | affordability is `stretched` or `not_assessable` | **refer** | `affordability_stretched` / `policy_rule` |
| 4 | out-of-distribution flag | **refer** | `outside_training_population`. **Not available yet**: the flag is built in Phase 8A, so it is not applied in these results |
| 5 | otherwise | **approve** | — |

## Inputs (`configs/default.yaml` → `economics`; values in `reports/tables/economics.json`)
| Input | Value | Status |
|---|---|---|
| margin (12-month net margin per unit of exposure) | 0.04 | **ASSUMPTION**, placeholder, not estimated |
| LGD | 0.905 | **Estimated**: portfolio mean on train defaults, `1 − net recoveries / principal outstanding at default` (`tables/lgd_estimate.csv`; range by issue year 0.87–0.95). Excludes unpaid interest. The NRB 45% minimum does not bind |
| BE | 4.23% (score 577) | Derived |
| Severe scenario | every PD × 2.0 | **HYPOTHETICAL**. The data contain no full recession; the worst 12-month cohort window in train ran at 1.22× the train default rate |
| Loss budget | expected profit of the approved book under the severe scenario ≥ 0 | **ASSUMPTION** (capital preservation: no expected loss in the severe case) |

## How m is set
`m` is the smallest value in the configured grid for which the approved book on the
**calibration split** (2017-05 → 2017-08, never test) meets the loss budget. Results are in
`reports/tables/margin_of_safety.csv` and `margin_of_safety_tradeoff.csv`.

| Model | m (severe × 2.0) | Approve if PD ≤ | Approve / refer / decline on the calibration split | Bad rate among approved |
|---|---|---|---|---|
| xgb_monotone | 0.1 | 3.85% | 54.4% / 10.7% / 34.9% | 2.03% |
| xgb_unconstrained | 0.1 | 3.85% | 54.8% / 10.4% / 34.8% | 2.01% |
| scorecard | 0.3 | 3.26% | 44.1% / 20.6% / 35.4% | 2.05% |

The champion's `m` is copied into `economics.margin_of_safety.value` after the Phase 8
selection, before the test set opens. Policy fairness and test-set evaluation are Phase 9A.

## Sensitivity (`tables/margin_of_safety.csv`)
With PD × 1.22 or × 1.5 the budget is met at m = 0 for every model. With PD × 3.0 it needs
m = 1.0 (XGBoost; about 29–30% approved) or m = 1.5 (scorecard; 14% approved). The rule
prefers fewer approvals with a sound risk-adjusted return over volume.
