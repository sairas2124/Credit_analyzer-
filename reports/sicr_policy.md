# SICR policy — Phase 1 (2026-12-17)

This project keeps three things apart.

| | What it is | Data it needs | Built here? |
|---|---|---|---|
| **1. Application PD** | `pd_12m`, scored once at intake from information known at the application (`reports/feature_availability.csv`, use = `candidate_model_input`) | Application and bureau data at issue | **Yes**: this is the core Tier A model |
| **2. PD reassessment** | Re-scoring an existing borrower with information that arrived after origination | A separate availability register for post-origination inputs, with dated refreshes | **No.** The file holds one later bureau snapshot per loan (`last_fico_range_*`, `last_credit_pull_d`), but it is taken at a single uncontrolled date and is outcome-contaminated (leakage-scan AUC 0.84). That is not a usable re-scoring history |
| **3. SICR monitoring** | Compare current lifetime risk with lifetime risk at origination | Lifetime PD at origination and at the reporting date | **No**: documented only |

## Where SICR applies
Periodic re-scoring and portfolio monitoring, **never raw application intake**. At intake
the API returns `sicr_flag: not_assessed`, because the relative trigger needs the PD at
origination.

## Triggers when re-scoring exists (`regulatory_mode.modes.nepal_nfrs9.sicr`)
* Absolute: lifetime PD ≥ 5%.
* Relative: lifetime PD increase ≥ 100% versus origination.
* Combination: `any`. The NRB text lists these as separate indicators with no combination
  rule stated, so a human must confirm the rule.
* Both triggers need a lifetime PD. Here that PD is **assumption-based** (see
  `target_definition.md`: 1.85 × constant-hazard extension of `pd_12m` over the contractual
  term), so any SICR result built on it inherits that label.

## Not claimed
No IFRS 9 or NFRS 9 compliance. No staging and no provision. `compliance_claim` stays `none`.
A named human must check every parameter against the current NRB text, including the
amendment notice, before `verified_by_human` can become true.
