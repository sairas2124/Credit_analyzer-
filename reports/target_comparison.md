# Target comparison for the transfer check (Phase 9, description only)

There is **no independent second dataset**: no other lender, product or country. The only other
source opened is `zenodo_lc_granting`, a derivative of the **same LendingClub loans**. So no
real transfer test exists, and the row below measures **target-definition shift only**. It was
never used for tuning.

| | This project | zenodo_lc_granting |
|---|---|---|
| Lender, product | LendingClub personal loans | the same loans |
| Population on the test months | all 226,512 test loans | only the 56,483 resolved by its extraction date (biased toward early defaults and early payoffs) |
| Target | 90+ DPD or charge-off within 12 months of issue | `Default` over the life of the loan (charged off) |
| Horizon | 12 months | lifetime |
| Features that map | all model inputs (same loans) | — |

Results (`reports/transfer_tests.csv`): on the 56,483 shared test loans, the champion's AUC is
0.687 [0.681, 0.694] against the 12-month target and 0.688 [0.682, 0.694] against the lifetime
target. The two labels agree on 94.1% of loans. Mean PD is 4.4%, against 14.7% (12-month) and
20.7% (lifetime) default on this resolved-only subset, so **levels are not comparable**:
the subset over-represents defaults.

Reading: ranking carries over from a 12-month target to a lifetime target on the same
borrowers. **Nothing here says the model generalises to another lender, product, period or
country (Nepal included).**
