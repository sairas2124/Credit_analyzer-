# Interview notes: questions a credit-risk interviewer would ask

Every answer comes from this project's saved results (`reports/`). Numbers are rendered by
`make report`.

**Why not judge the model by accuracy?**
Defaults are about 3.7% of test loans, so predicting
"no default" for everyone is almost always right and useless. Selection used out-of-time
ranking, calibration, stability, fairness and business value, under a rule dated before results
(`reports/selection_rule.md`).

**How did you stop leakage?**
* Every column has an availability decision (`reports/feature_availability.csv`). Anything from
  repayment, collections or later credit pulls is excluded.
* All fitting used earlier data only.
* The test set was opened once, with the opening logged: one `test_open` entry in
  `reports/test_access_log.csv`.

**Does XGBoost actually beat a scorecard?**
Yes, but modestly. Test AUC is 0.702 against
0.663; the paired difference is
0.039
[0.035, 0.043].
Against LightGBM the difference is
-0.0007
[-0.0023, 0.0009],
which is a tie.

**What did the monotone constraints cost?**
On test, the unconstrained XGBoost has AUC
0.706, against
0.702 for the constrained champion.
The constraint was kept so that, for example, a higher debt-to-income ratio never lowers the risk.

**Is the PD well calibrated?**
Overall, mostly: mean PD is 3.92% against
an observed 3.74%. But the slope is
0.887
[0.858, 0.912]:
the model over-predicts for the riskiest applicants, and the slope falls across the test
months. The calibrator is Platt, chosen by validation log loss
(`reports/tables/calibration_choice.json`).

**How is the cut-off set?**
Break-even PD = margin / (margin + LGD). The margin is
4% (an assumption), and LGD is
0.905, estimated from recoveries. That gives
4.23%. A margin of safety of
0.1, chosen before the test, sends near-cutoff cases to
referral instead of approval.

**What happens when an input is missing?**
The stress tests showed that a missing income, DTI or inquiry count *lowers* the PD (through
imputation). So the API refers such applicants instead of approving them.

**Can you explain a single decision?**
Yes: TreeSHAP contributions grouped to the inputs, with wording for every input. But in
23.4% of
declined or referred applicants, at least one reason points against the expected direction. Those
cases are flagged for analyst review.

**Is the model fair?**
It cannot be measured: the data holds no protected attributes. On the audit groups:
* Regions are within the 0.80 approval-ratio heuristic.
* The lowest income fifth is approved at
  0.45
  times the top fifth's rate. This is disclosed and flagged for legal review.
* The inputs predict region with macro AUC
  0.646, so proxies exist.

**How do you know the model is still working?**
Monthly signals with warning and action levels: drift, calibration slope, band default rates,
AUC and KS drop, approval rate and OOD rate. On the test months, the calibration slope and
High-band default rate raise alarms that point to recalibration. Nothing retrains automatically.

**What would you do with more time?**
* Recalibrate on the newest cohort.
* Have a named validator review the model.
* Find a second lender's data, ideally from Nepal, for a transfer test.
* Reject inference, if rejected applications could be obtained.
