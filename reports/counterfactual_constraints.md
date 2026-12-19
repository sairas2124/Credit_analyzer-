# Counterfactual constraints (Phase 9, fixed 2026-12-18/19 before the counterfactual run)

Search: an exhaustive grid in `src/audit.py` → `counterfactuals`, run on 1,000 test applicants
sampled from those declined or referred **whose PD is above the approve threshold**
(break-even / (1 + m) = 0.0385). The model is the frozen champion with its Phase 7
calibrator.

## Wording rule
Every counterfactual reads: **"A change like this would lower the model's estimate: …"**
It is never a promise of approval, and changing one thing in real life may not have the
modelled effect. **Counterfactuals are not adverse-action reasons**; those come from reason
codes (`reports/reason_codes.csv`).

## Immutable (never changed)
* Credit score.
* Every history and delinquency field: delinquencies, public records, bankruptcies,
  collections, the age of accounts, months since any event, inquiries and accounts opened
  recently.
* Income.
* Employment length and home ownership.
* Loan purpose: changing the stated purpose to get approval would be gaming.
* Application type.
* Anything protected (none in the data) and geography (not a model input).

## Actionable, and how far each can move
| Change | Grid | Linked features updated together |
|---|---|---|
| Lower loan amount | −10% to −50% in steps of 10; floor $1,000 | Loan-to-income and monthly principal-to-income (recomputed) |
| 60 → 36-month term | 60-month loans only | Monthly principal-to-income (recomputed) |
| Pay down revolving balances | 25%, 50%, 75% or 100% of the revolving balance | Revolving utilisation and bankcard utilisation scaled by the same share; the amount paid comes off non-mortgage balance; revolving-balance-to-income and debt-to-income ratios recomputed |
| Lower debt-to-income | −2, −5 or −10 points (floor 0) | Debt-to-income only. Which debts are repaid is unobserved |

* **At most 3 features** change.
* **Cost** = steps moved. A 10% loan cut, the term switch, a 25% paydown and each
  debt-to-income step each cost 1. The cheapest change wins; ties go to the lowest resulting PD.
* **Plausibility:** after the change, every numeric input must lie inside the train
  [0.1%, 99.9%] range and no category may be unseen (the Phase 8A OOD rules). A change that
  meets the target only outside that range is counted separately as "met only outside the range".
* **Not modelled:** paying down revolving debt also lowers minimum payments. Debt-to-income is
  moved only by its own grid, so its link to the paydown is approximate.
* **Affordability:** counterfactuals act on PD only. An applicant referred for affordability
  alone (PD already at or below the target) is outside the search, and the number of such
  applicants is reported.

## Results
`reports/counterfactuals.csv` (one row per applicant) and `tables/counterfactual_summary.csv`
(validity, sparsity and plausibility, by region, income fifth and decision).
