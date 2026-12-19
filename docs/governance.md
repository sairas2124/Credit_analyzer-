# Governance

**This is a one-person research project.** The "validator" is a separate automated pass
(`validation/validate.py`, which imports nothing from `src/`), not a separate team. No lawyer,
regulator, lender or investor has reviewed any part of it. `compliance_claim` is `none` and stays
`none`. **Any real lending use needs legal and regulatory review first.**

## Roles
| Role | Who in this project | Responsibilities |
|---|---|---|
| Developer | the repository owner, with Claude Code | builds phases, answers validator findings, never approves their own model |
| Validator | `validation/validate.py` (automated); a named human is still required | recomputes headline numbers from saved artifacts; lists findings by severity |
| Approver | **vacant**: a named human | signs `reports/validation_signoff.md`; sets `approver` in `models/model_registry.json` |
| API roles | `analyst` (read referrals and reports), `committee` (resolve referrals), `admin` (all) | set through `API_KEYS` (see `.env.example`) |

## Review checklist (before any bundle is activated)
1. `make test` green, including the API contract tests and the log canary.
2. `python -m validation.validate`: every check matches, and every finding has a reply.
3. A registry entry exists with version, data hash, config hash, commit, metrics, findings and status.
4. The gate reports for every phase are present in `reports/gates/`.
5. The rollback drill has passed (`reports/rollback_drill.md`).
6. A named approver has signed `validation_signoff.md`. **Until then the model is not validated.**
7. No protected attribute or proxy is among the inputs (`reports/feature_availability.csv`; test `test_no_protected_or_geographic_field_accepted`).

## Escalation path
Monitoring alarm (`docs/monitoring.md`) → developer investigates within 5 business days →
recalibrate, or retrain as a challenger (never automatic) → validator pass → approver decision →
registry update → change-control row. A referral the committee cannot settle goes to the approver.

## Change log
Every change to data, features, model, config or code is a row in `docs/change_control_log.csv`.
Git history is the detailed record.
