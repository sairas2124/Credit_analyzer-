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

## Checklist (status on 2026-12-23)
Evidence: `reports/nepal/test_log.txt` (API, rule and role tests), `reports/nepal/frontend_test_log.txt`
(UI tests), `reports/nepal/e2e_log.txt` (browser tests on the real local stack).

### 0. Setup
- [x] Branch `nepal/v1` from `upgrade/v2`
- [x] This plan; `docs/nepal/BLOCKED.md`

### 1. Database and auth
- [x] Postgres schema `kista` with migrations: running on Neon since 2026-12-23 (BLOCKED #1); the tests use local Postgres
- [x] `DATABASE_URL` read from `.env`, never printed, logged or committed (`kista/db.py`, `Database.__repr__` hides it)
- [~] Better Auth JWT verification (EdDSA, JWKS): tested with the self-hosted Better Auth server, whose users are stored on Neon; **Neon Auth itself is not used or tested** (BLOCKED #2)
- [x] Roles `manager` and `borrower` in `kista.app_user`, enforced in the API (role tests)
- [x] Borrower sees only their own loans (404 for others; API and browser tests)
- [x] Consent recorded before any borrower data (`borrower.consent_id` NOT NULL; API refuses otherwise)
- [x] Append-only `decision_log`, `payment_event`, `consent` (triggers; tested)
- [x] Self-hosted Better Auth server for local and bank-server use (`auth-server/`)

### 2. Calculations with unit tests
- [x] NRB config, one file, versioned by effective date; each value has source, date, `verified: false`, shown "unverified"
- [x] EMI and amortization schedule (incl. rate changes)
- [x] LTV, DTI (70% home/property, 50% other non-business instalment)
- [x] First-home rules: max Rs 3 crore, 40 years, LTV 80%, 3,000 sq ft; other home LTV 70%
- [x] Rental income excluded for first-home eligibility
- [x] Provision by overdue (1 month counted as 30 days: assumption, shown on screen)
- [x] Vehicle LTV (private/EV 60%, large public EV 80%; other public: not set, refers)
- [x] Working capital (≤ Rs 2 crore, manufacturing 4 crore, = 20% of annual sales)
- [x] Blacklist and single-obligor limits = null, shown "not set"; a blacklisted entry refers to a manager
- [x] Rate rise absorbed without raising the instalment: flagged (extra months or negative amortization)
- [~] BS/AD dates: shown everywhere; BS is blank after BS 2100 (about AD 2044), the converter's limit (BLOCKED #4)
- [x] Rs with lakh/crore

### A. Basic
- [x] Borrower and loan form; income split incl. remittance; declared or verified
- [x] Missing / conflicting information list
- [x] EMI schedule
- [x] LTV, DTI, eligibility
- [x] CIB and blacklist entry
- [x] Loan classification and provision
- [x] Approve / Refer / Decline with plain-language reasons (English and Nepali)
- [x] Dated rulebook: rules applied per decision; which files a rule change affects (`/rulebook/impact`)

### B. Manager tools
- [x] Maximum safe loan + alternative offers (lower amount, longer term, more collateral)
- [x] Stress test (rate, income, remittance, property value); shown, never decides
- [x] Instalment-trap rate (DTI-breach rate and interest-exceeds-instalment rate)
- [x] Realisable collateral value (haircut, auction time, cost; bank-policy placeholders)
- [x] Top 1–3 documents to check next
- [x] Loan term vs age, contract, visa or lease end
- [x] Business loan: DSCR, current ratio, debt/equity, margin, cash flow, working capital
- [x] Printable credit memo (browser print)
- [~] Overrides with reason and later outcome: done; the later outcome is entered by hand, not linked to loan performance automatically

### C. Borrower
- [x] Balance, schedule, principal/interest split
- [x] Prepayment savings (keep instalment / keep end date; fee not included)
- [~] Reminders and red alert: in the app only; no SMS or email (BLOCKED #7)
- [x] Payment confirmation by the borrower, verified by a manager; no money moves in the app

### D. Monitoring (flags never decide)
- [x] Overdue dashboard with provision by class
- [x] Early warning (overdue, late pattern, partial, rate rise absorbed, visa end, hazard season, statement gap, hidden debt, loan use)
- [x] Concentration by sector, collateral and loan type (shares, HHI)
- [x] CSV statement analysis and income cross-check (summary kept, rows discarded)
- [x] Hidden debt (recurring debits not matching declared instalments)
- [~] Evergreening (new loan while overdue, repaid soon after a new loan, BS quarter end): done; "repaid from the new loan" uses timing only, not the money trail
- [x] Use of loan money (entries with evidence; verified share)
- [~] Guarantor / collateral network: links and flags (mutual guarantee, shared plot) as a table; no drawn graph
- [~] Flood, landslide and seasonal income check: manual hazard entry and overlap flags; no month-by-month cash-flow check

### Design and screens
- [x] Palette: olive #556B2F, maroon #7B1E2B, beige #F7F3E8, white cards, text #1A1A1A, amber #8A5A00
- [x] Status always text + icon (UI test)
- [~] Mobile first; Nepali/English switch: done; **Nepali text is a draft** needing review by a native speaker in banking (BLOCKED #5)
- [x] BS and AD dates; Rs lakh/crore
- [x] Screens: login, terms and consent, manager dashboard, new application, analysis result,
      memo, monitoring, rulebook, borrower home, schedule, alerts

### Finish
- [x] Role tests (API: borrower refused on every manager route, 404 on other loans; browser: borrower sees only own loan)
- [x] README section and run steps (`docs/nepal/README.md`; pointer in `README.md`)
- [~] Commit after each step: done for setup, 1, 2, A+B, C+D, UI, end-to-end; the UI for A–D was built in one step after their APIs, not interleaved
- [x] Not pushed
