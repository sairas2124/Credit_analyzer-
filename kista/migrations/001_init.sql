-- KistaSathi schema. No caste, religion, gender or surname column exists anywhere: rules cannot use them.
-- District is stored only for the hazard check. Money is NPR with 2 decimals.
CREATE SCHEMA IF NOT EXISTS kista;
SET search_path = kista;

-- People who can log in. id = the auth subject (Better Auth / Neon Auth user id).
CREATE TABLE app_user (
  id           text PRIMARY KEY,
  role         text NOT NULL CHECK (role IN ('manager', 'borrower')),
  display_name text NOT NULL,
  created_at   timestamptz NOT NULL DEFAULT now()
);

-- Identities seen in verified tokens (sub, email), so a manager can link a borrower login by email.
CREATE TABLE auth_identity (
  sub        text PRIMARY KEY,
  email      text,
  first_seen timestamptz NOT NULL DEFAULT now()
);

-- Consent is recorded BEFORE any borrower data is entered: borrower.consent_id is NOT NULL.
CREATE TABLE consent (
  id            bigserial PRIMARY KEY,
  terms_version text NOT NULL,
  purposes      text[] NOT NULL,
  given_by_name text NOT NULL,
  method        text NOT NULL CHECK (method IN ('signed_paper', 'in_app')),
  recorded_by   text NOT NULL REFERENCES app_user(id),
  recorded_at   timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE borrower (
  id             bigserial PRIMARY KEY,
  consent_id     bigint NOT NULL UNIQUE REFERENCES consent(id),
  user_id        text UNIQUE REFERENCES app_user(id),
  full_name      text NOT NULL,
  date_of_birth  date,
  district       text,              -- hazard checks only
  occupation     text,
  sector         text,
  employment_end date,              -- contract end
  visa_end       date,              -- for remittance earners abroad
  lease_end      date,              -- for business premises / rental income
  is_example     boolean NOT NULL DEFAULT false,
  created_by     text NOT NULL REFERENCES app_user(id),
  created_at     timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE application (
  id              bigserial PRIMARY KEY,
  borrower_id     bigint NOT NULL REFERENCES borrower(id),
  product         text NOT NULL CHECK (product IN ('home_first', 'home_other', 'vehicle', 'working_capital', 'business_term', 'personal')),
  amount          numeric(16,2) NOT NULL CHECK (amount > 0),
  annual_rate_pct numeric(6,3) NOT NULL CHECK (annual_rate_pct >= 0 AND annual_rate_pct < 100),
  term_months     int NOT NULL CHECK (term_months > 0),
  purpose         text,
  property_value  numeric(16,2),
  floor_area_sqft numeric(10,2),
  vehicle_kind    text CHECK (vehicle_kind IN ('private', 'private_ev', 'large_public_ev', 'other_public')),
  vehicle_value   numeric(16,2),
  annual_sales    numeric(16,2),
  is_manufacturing boolean NOT NULL DEFAULT false,
  business        jsonb NOT NULL DEFAULT '{}'::jsonb,
  application_date date NOT NULL DEFAULT current_date,
  is_example      boolean NOT NULL DEFAULT false,
  created_by      text NOT NULL REFERENCES app_user(id),
  created_at      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE income (
  id             bigserial PRIMARY KEY,
  application_id bigint NOT NULL REFERENCES application(id) ON DELETE CASCADE,
  kind           text NOT NULL CHECK (kind IN ('salary', 'business', 'remittance', 'rental', 'agriculture', 'pension', 'other')),
  monthly_amount numeric(16,2) NOT NULL CHECK (monthly_amount >= 0),
  basis          text NOT NULL CHECK (basis IN ('declared', 'verified')),
  evidence       text,
  seasonal_months int[]            -- months (1-12) the income arrives, for seasonal checks
);

CREATE TABLE obligation (
  id                  bigserial PRIMARY KEY,
  application_id      bigint NOT NULL REFERENCES application(id) ON DELETE CASCADE,
  lender              text,
  kind                text NOT NULL CHECK (kind IN ('home_property', 'other_installment', 'business', 'credit_card')),
  monthly_installment numeric(16,2) NOT NULL CHECK (monthly_installment >= 0),
  outstanding         numeric(16,2),
  source              text NOT NULL CHECK (source IN ('declared', 'cib', 'statement')),
  opened_on           date
);

CREATE TABLE collateral (
  id               bigserial PRIMARY KEY,
  application_id   bigint NOT NULL REFERENCES application(id) ON DELETE CASCADE,
  kind             text NOT NULL CHECK (kind IN ('land', 'house_land', 'apartment', 'vehicle', 'fixed_deposit', 'other')),
  market_value     numeric(16,2) NOT NULL CHECK (market_value >= 0),
  valuation_date   date,
  valuer           text,
  district         text,
  plot_ref         text              -- land plot / registration number, for the network view
);

CREATE TABLE guarantee (
  id                  bigserial PRIMARY KEY,
  application_id      bigint NOT NULL REFERENCES application(id) ON DELETE CASCADE,
  guarantor_name      text NOT NULL,
  guarantor_borrower_id bigint REFERENCES borrower(id),
  amount              numeric(16,2)
);

CREATE TABLE cib_check (
  id               bigserial PRIMARY KEY,
  application_id   bigint NOT NULL REFERENCES application(id) ON DELETE CASCADE,
  checked_on       date NOT NULL,
  report_ref       text,
  cib_status       text NOT NULL CHECK (cib_status IN ('clear', 'adverse', 'not_found', 'not_checked')),
  blacklist_status text NOT NULL CHECK (blacklist_status IN ('not_listed', 'listed', 'not_checked')),
  notes            text,
  entered_by       text NOT NULL REFERENCES app_user(id),
  entered_at       timestamptz NOT NULL DEFAULT now()
);

-- Statement analysis keeps a monthly summary only; the uploaded CSV rows are not stored.
CREATE TABLE statement_summary (
  id             bigserial PRIMARY KEY,
  application_id bigint NOT NULL REFERENCES application(id) ON DELETE CASCADE,
  uploaded_at    timestamptz NOT NULL DEFAULT now(),
  n_rows         int NOT NULL,
  summary        jsonb NOT NULL
);

CREATE TABLE loan (
  id              bigserial PRIMARY KEY,
  application_id  bigint UNIQUE REFERENCES application(id),
  borrower_id     bigint NOT NULL REFERENCES borrower(id),
  product         text NOT NULL,
  sector          text,
  principal       numeric(16,2) NOT NULL CHECK (principal > 0),
  annual_rate_pct numeric(6,3) NOT NULL,
  term_months     int NOT NULL,
  disbursed_on    date NOT NULL,
  first_due_date  date NOT NULL,
  status          text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'closed')),
  closed_on       date,
  is_example      boolean NOT NULL DEFAULT false,
  created_by      text NOT NULL REFERENCES app_user(id),
  created_at      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE rate_change (
  id             bigserial PRIMARY KEY,
  loan_id        bigint NOT NULL REFERENCES loan(id),
  effective_date date NOT NULL,
  new_rate_pct   numeric(6,3) NOT NULL,
  new_instalment numeric(16,2) NOT NULL,   -- the instalment the bank set after the change
  entered_by     text NOT NULL REFERENCES app_user(id),
  entered_at     timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE loan_use (
  id               bigserial PRIMARY KEY,
  loan_id          bigint NOT NULL REFERENCES loan(id),
  declared_purpose text NOT NULL,
  amount           numeric(16,2) NOT NULL,
  evidence         text,
  verified         boolean NOT NULL DEFAULT false,
  entered_by       text NOT NULL REFERENCES app_user(id),
  entered_at       timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE hazard_entry (
  id          bigserial PRIMARY KEY,
  district    text NOT NULL,
  hazard      text NOT NULL CHECK (hazard IN ('flood', 'landslide', 'other')),
  level       text NOT NULL CHECK (level IN ('low', 'medium', 'high')),
  months      int[] NOT NULL,
  source_note text NOT NULL,
  entered_by  text NOT NULL REFERENCES app_user(id),
  entered_at  timestamptz NOT NULL DEFAULT now()
);

-- Payment confirmations: no money moves in the app. Append-only events per instalment.
CREATE TABLE payment_event (
  seq            bigserial PRIMARY KEY,
  loan_id        bigint NOT NULL REFERENCES loan(id),
  instalment_no  int NOT NULL CHECK (instalment_no > 0),
  event          text NOT NULL CHECK (event IN ('borrower_confirmed', 'manager_verified', 'manager_rejected')),
  amount         numeric(16,2) NOT NULL CHECK (amount >= 0),
  paid_on        date NOT NULL,
  reference      text,
  actor          text NOT NULL REFERENCES app_user(id),
  ts             timestamptz NOT NULL DEFAULT now()
);

-- Decisions, referrals and overrides: append-only, same event model as api/services/referrals.py.
CREATE TABLE decision_log (
  seq            bigserial PRIMARY KEY,
  ts             timestamptz NOT NULL DEFAULT now(),
  event          text NOT NULL CHECK (event IN ('decision', 'referral_opened', 'referral_resolved', 'override', 'override_outcome')),
  application_id bigint NOT NULL REFERENCES application(id),
  rule_version   text,
  outcome        text CHECK (outcome IN ('approve', 'refer', 'decline')),
  reasons        jsonb,
  rules_applied  jsonb,
  ref_seq        bigint REFERENCES decision_log(seq),   -- the row an override / outcome refers to
  later_outcome  text CHECK (later_outcome IN ('performing', 'overdue', 'restructured', 'closed_repaid', 'written_off')),
  rationale      text,
  actor          text NOT NULL REFERENCES app_user(id)
);

CREATE FUNCTION refuse_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN RAISE EXCEPTION '% is append-only', TG_TABLE_NAME; END $$;
CREATE TRIGGER decision_log_append_only BEFORE UPDATE OR DELETE ON decision_log FOR EACH ROW EXECUTE FUNCTION refuse_change();
CREATE TRIGGER payment_event_append_only BEFORE UPDATE OR DELETE ON payment_event FOR EACH ROW EXECUTE FUNCTION refuse_change();
CREATE TRIGGER consent_append_only BEFORE UPDATE OR DELETE ON consent FOR EACH ROW EXECUTE FUNCTION refuse_change();

CREATE INDEX ON application (borrower_id);
CREATE INDEX ON loan (borrower_id);
CREATE INDEX ON decision_log (application_id);
CREATE INDEX ON payment_event (loan_id);
