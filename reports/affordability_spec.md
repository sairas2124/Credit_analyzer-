# Affordability specification — Phase 4 (2026-12-17)

Affordability ("can the borrower carry this payment?") is a **separate output from PD**
("how likely is default?"). Neither replaces the other. Code: `src/affordability.py`;
thresholds: `configs/default.yaml` → `affordability` (all **assumptions**).

## Fields
| Field | Definition | Inputs |
|---|---|---|
| `payment_to_income_pct` | 100 × installment / (annual_inc / 12) | installment (the payment if the loan originates), annual_inc |
| `dti_after_loan_pct` | dti + payment_to_income_pct | LendingClub `dti` **excludes the mortgage and the requested loan** (dictionary), so the new payment is added; the result still excludes any mortgage payment |
| `affordability_status` | `unaffordable` if dti_after_loan > 43; else `stretched` if dti_after_loan > 36 or payment_to_income > 15; else `ok`; `not_assessable` if income ≤ 0 or dti missing | — |

The 36 / 43 / 15 thresholds are common underwriting conventions, used here as
**assumptions**. They were not checked against any regulator's rulebook in this project.
Confirm or replace them before any real use.

## Why installment is used here but not in the PD
Installment is computed from LendingClub's interest rate, which carries the lender's own
risk model. The Tier A PD therefore uses rate-free ratios (`loan_to_income`,
`principal_per_month_to_income`). Affordability is assessed once the offered rate is known,
so the actual payment is the right input there.

## Evidence on train only (`reports/tables/affordability_train.csv`)
| Status | Loans | Share | 12-month default rate |
|---|---|---|---|
| ok | 884,590 | 0.7923 | 0.02848 |
| stretched | 162,851 | 0.1459 | 0.04674 |
| unaffordable | 68,889 | 0.0617 | 0.05725 |
| not_assessable | 102 | 0.0001 | 0.01961 (2 defaults; too few to read) |

Default risk rises with status, so the status carries risk information. Phase 9 counts
applicants with a **low PD but a stretched or unaffordable payment**, to show that the two
measures differ.

## Not observed (never imputed or invented)
Liquidity and savings, living expenses, income stability over time, the mortgage payment
and household size. The status therefore cannot judge repayment ability fully, and the API
must never present it as doing so.
