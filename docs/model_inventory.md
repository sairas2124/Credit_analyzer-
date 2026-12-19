# Model inventory

| Field | v1.0.0 | v0.9.0 |
|---|---|---|
| Model ID | xgb_monotone_core_seed42 | xgb_unconstrained_core_seed42 |
| Purpose | 12-month PD for personal-loan applications (research) | rollback drill only |
| Owner | repository owner (one-person project) | same |
| Regulatory mode | nepal_nfrs9 outputs, structure only; compliance_claim none | — |
| Data lineage | LendingClub accepted loans 2007–2018 (HF mirror; SHA-256 in `models/model_registry.json`) → `reports/provenance.json` → train split 2007-06..2016-06 | same |
| Status | champion_pending_validation (no named validator; `validation_signoff.md` pending) | drill_only, never approved |
| Limitations | test calibration slope below 0.9; one lender and period; approved loans only; no protected attributes, so fairness is not measurable; missing key inputs routed to refer | not for use |
| Review date | before any use, and at the latest 2027-06-19 | — |
