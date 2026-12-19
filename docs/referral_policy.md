# Referral policy

`refer` is a first-class decision, not a fallback. **Service levels and membership below are
ASSUMPTIONS for a research prototype.** A real lender must set them.

| Referral reason (configs/default.yaml → referral) | Trigger | Queue |
|---|---|---|
| near_cutoff | break-even / (1 + m) < PD ≤ break-even (m = margin of safety) | credit_committee |
| affordability_stretched | debt-to-income after the loan above 36% (and ≤ 43%), or payment-to-income above 15% | credit_committee |
| policy_rule | affordability not assessable, or a key input missing (a missing key input lowers the PD, Phase 9) | credit_committee |
| outside_training_population | out-of-distribution flag (range, missingness, unseen category, isolation forest) | model_risk_committee |
| uncalibrated_stratum | no calibrator for the applicant's stratum (cannot occur with the pooled champion calibrator) | model_risk_committee |
| stale_bureau | bureau report older than `bureau_max_age_days`. **Not active: the limit is an open decision** | data_quality_review |
| tier_b_policy, sicr_review | not applicable: no Tier B data and no re-scoring data | — |

* **Committee membership:** at least two people, one independent of credit origination.
  Vacant in this project.
* **Service level:** resolved within 5 business days. The due date is set on each referral.
* **Who may override:** the `committee` or `admin` roles only, through
  `POST /referrals/{id}/resolve`, with a pseudonymous reviewer ID and a written rationale of at
  least 20 characters. No model output ever resolves a referral.
* **Override definition:** the final decision differs from the score-only recommendation
  (approve if PD ≤ break-even, else decline).
* **Log:** an append-only `decision_log`. Database triggers abort any update or delete; a
  correction is a new row (`correction: true`).
* **Monitoring:** referral volume by reason, time to resolution, and override rate and direction
  by reason (`docs/monitoring.md`).
* **Escalation:** past the due date, to the approver.
