# Credit-risk PD system: one-page summary

**Problem.** Estimate, at application time, the probability that a personal-loan applicant
defaults within 12 months. Turn it into an approve / refer / decline recommendation with
plain-language reasons, and say honestly how far the result can be trusted. Nepal is the design
focus, but no Nepali data exists in this project, so every number is from US data.

**Data.** LendingClub accepted loans, 2007–2018: 2,260,668 rows,
of which 1,870,541 are in the matured population.
Default means 90+ days past due or charged off within 12 months. Splits are out-of-time; the test
set covers 2017-10 to 2018-03 (226,512 loans,
8,479 defaults) and was opened once.

**Method.**
* Application-time features only: every column decided in `reports/feature_availability.csv`.
  Protected attributes and geography are excluded.
* XGBoost with monotone constraints, tuned on expanding time folds, with Platt calibration.
* A logistic WoE scorecard as the benchmark; LightGBM as the challenger.
* The model was selected by a rule written before any results existed.
* The cut-off comes from economics (break-even PD
  4.23%; the margin is an assumption) plus a
  margin of safety.
* Served through a FastAPI service and a React app, with an append-only referral log.

**Headline results (test set, 95% bootstrap intervals).**
* **AUC:** champion 0.702
  [0.696, 0.707],
  against 0.663 for the scorecard. The
  champion is ahead by
  0.039
  [0.035, 0.043].
* **Challenger:** a statistical tie with LightGBM.
* **Policy:**
  * approves 51.3% of
    applicants and refers 11.9%
  * approved loans default at
    1.97%, against
    3.74% overall
* **Known weakness:** calibration slope
  0.887. The model over-predicts in the
  riskiest bins, and monitoring would trigger recalibration.

**Limits.**
* Only approved loans are observed.
* One lender and one period.
* The economics are assumptions.
* There are no protected attributes, so fairness cannot be measured.
* No named human has validated the model.
* `compliance_claim: none`.

**Next steps.**
* Recalibrate on the newest matured cohort.
* Have a named validator review the model.
* Test on a second lender's data, ideally Nepali.
* Address the income-band approval gap with legal review.
