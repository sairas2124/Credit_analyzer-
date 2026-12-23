# KistaSathi plan (branch `nepal/v1`, from `upgrade/v2`)

KistaSathi is a Nepal credit analyzer, home loans first, with an instalment tracker. It runs on
**rules and calculations only**: there is no ML default prediction. The US PD model, its bundles,
`src/`, `configs/default.yaml` and `reports/` are not changed.

Status key: [x] done, [~] partial (reason in BLOCKED.md or below), [ ] not done.

## What is reused from the repo
| Repo piece | Reused how |
|---|---|
| `api/` FastAPI app | Same app-factory pattern, the same 422 error cleaner (`clean_errors`), the HTTP exception handler and the allow-listed operational log (`api/services/audit_log.py`). KistaSathi runs as its own app (`kista.app:app`, port 8100) because the US app returns 503 on every route when its model bundle is absent |
| `api/services/security.py` (never served open) | Same rule: without auth settings every protected route returns 503 |
| Referral queue + append-only `decision_log` (`api/services/referrals.py`) | Same event model (`decision`, `referral_opened`, `referral_resolved`, `override`, `override_outcome`) on a Postgres table whose triggers refuse UPDATE and DELETE |
| What-if (`/predict/what-if`) | Same before/after shape, applied to rule outcomes (`/k/applications/{id}/what-if`) |
| `frontend/` React + Vite app | New route tree `/k/*` with its own theme; reuses the Vite setup, ErrorBanner, typed fetch client pattern and Vitest + RTL |

## How this fits CLAUDE.md
* Rule 1 (real data only) is about the modelling data. KistaSathi stores only what a bank officer
  enters. The **example data** asked for is labelled `example` (a column and an on-screen badge),
  is never used in `reports/`, and is treated like the labelled UI stubs accepted at the Phase 10B
  gate. **If you want CLAUDE.md to say this explicitly, that is your edit to make.**
* Rule 6: no caste, religion, gender or surname field is stored or used. District is used only
  for the hazard check (tested).
* Rule 14: every NRB value carries `verified: false` and shows "unverified" on screen.

## Checklist
### 0. Setup
- [x] Branch `nepal/v1` from `upgrade/v2`
- [x] This plan; `docs/nepal/BLOCKED.md`

### 1. Database and auth
- [ ] Postgres schema `kista` with migrations (`DATABASE_URL`; Neon or a bank's own server)
- [ ] `DATABASE_URL` read from `.env`, never printed or committed
- [ ] Better Auth JWT verification (EdDSA, JWKS); works with Neon Auth or self-hosted Better Auth
- [ ] Roles `manager` and `borrower` in an app table, enforced in the API
- [ ] Borrower sees only their own loans
- [ ] Consent record required before any borrower data is entered
- [ ] Append-only decision log (triggers)
- [ ] Self-hosted Better Auth server for local and bank-server use (`auth-server/`)

### 2. Calculations with unit tests
- [ ] NRB config, one file, versioned by effective date; each value has source, date, verified:false
- [ ] EMI and amortization schedule
- [ ] LTV, DTI (70% home/property, 50% other non-business instalment)
- [ ] First-home rules: max Rs 3 crore, 40 years, LTV 80%, 3000 sq ft; other home LTV 70%
- [ ] Rental income excluded for first-home eligibility
- [ ] Provision by overdue (≤1m 1%, 1–3m 5%, 3–6m 25%, 6–12m 50%, >1y 100%)
- [ ] Vehicle LTV (private/EV 60%, large public EV 80%)
- [ ] Working capital (≤ Rs 2 crore, manufacturing 4 crore, = 20% of annual sales)
- [ ] Blacklist and single-obligor limits = null (not confirmed) → shown as "not set"
- [ ] Rate rise absorbed without raising the instalment → flag
- [ ] BS/AD dates; Rs with lakh/crore

### A. Basic
- [ ] Borrower and loan form; income split incl. remittance; declared or verified
- [ ] Missing / conflicting information list
- [ ] EMI schedule
- [ ] LTV, DTI, eligibility
- [ ] CIB and blacklist entry
- [ ] Loan classification and provision
- [ ] Approve / Refer / Decline with plain-language reasons
- [ ] Dated rulebook: which rules applied; which files a rule change affects

### B. Manager tools
- [ ] Maximum safe loan + alternative offers (lower amount, longer term, more collateral)
- [ ] Stress test (rate, income, remittance, property value)
- [ ] Instalment-trap rate
- [ ] Realisable collateral value (haircut, auction time, cost)
- [ ] Top 1–3 documents to check next
- [ ] Loan term vs age, contract, visa or lease end
- [ ] Business loan: DSCR, ratios, cash flow, working capital
- [ ] Printable credit memo
- [ ] Overrides with reason and later outcome

### C. Borrower
- [ ] Balance, schedule, principal/interest split
- [ ] Prepayment savings
- [ ] Reminders, red alert
- [ ] Payment confirmation (no money moves in the app)

### D. Monitoring (flags never decide)
- [ ] Overdue dashboard
- [ ] Early warning
- [ ] Concentration by sector and collateral
- [ ] CSV statement analysis and income cross-check
- [ ] Hidden debt
- [ ] Evergreening (new loan before repayment, quarter-end)
- [ ] Use of loan money
- [ ] Guarantor / collateral network view
- [ ] Flood, landslide and seasonal income check (manual hazard entry)

### Design and screens
- [ ] Palette: olive #556B2F, maroon #7B1E2B, beige #F7F3E8, white cards, text #1A1A1A, amber #8A5A00
- [ ] Status always text + icon
- [ ] Mobile first; Nepali/English switch; BS and AD dates; Rs lakh/crore
- [ ] Screens: login, terms and consent, manager dashboard, new application, analysis result,
      memo, monitoring, rulebook, borrower home, schedule, alerts

### Finish
- [ ] Role tests
- [ ] README section and run steps
- [ ] Commit after each step (no push)
