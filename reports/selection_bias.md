# Selection bias and reject inference — Phase 1 (2026-12-17)

## Who is missing
1. **Applicants LendingClub declined.** The file holds issued loans only. Their repayment
   outcomes are unobserved and cannot be inferred from this data.
2. **Approved but unfunded listings.** Investors fund LendingClub loans, so a listing that
   failed to fund is also absent.
3. **Loans under the old credit policy** (2,749, 2007–2010): excluded by our definition.
4. **Immature loans** (387,378 issued after 2018-03): excluded because their 12-month
   outcome is unknown. This is a time cut, not a selection on risk.

## How it can bias the model
* The model learns default risk **conditional on passing LendingClub's approval rules**.
  Ranges LendingClub rarely approved (for example very low FICO or very high DTI) are thin or
  absent, so PD there is extrapolation, and trees extrapolate flat.
* LendingClub's own approval rules changed over 2007–2018, so the observed population shifts
  over time for policy reasons, not only borrower reasons. The PSI checks in Phase 2 will
  show part of this.
* Scoring a broader applicant pool (for example a Nepali bank's applicants) with this model
  is outside the population it was trained on, and nothing here measures how well that would
  work.

## Rejected-application data
The upstream Kaggle dataset also holds rejected applications. LendingClub's dictionary
(`RejectStats` sheet) lists 9 columns for them, none of them repayment outcomes. The file
was **not downloaded** (Kaggle login required), so no feature comparison was run. If you
supply it, Phase 9 can compare rejected versus accepted applicants on the shared columns,
and any reject-inference method (augmentation, parceling) would run only as a labelled
sensitivity analysis. Inferred outcomes are assumptions: they never enter the champion's
training data and are never presented as ground truth.

## Consequence
Every result applies to **approved, funded LendingClub loans issued 2007-06 to 2018-03**.
The model card and dashboard repeat this limitation.
