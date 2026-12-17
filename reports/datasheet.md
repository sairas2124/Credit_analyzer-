# Datasheet — LendingClub accepted loans 2007–2018 (Phase 0, 2026-12-17)

Figures trace to `reports/dataset_counts.json`, `reports/provenance.json` and
`reports/tables/`.

## Source
* **Raw file:** `accepted_2007_to_2018Q4.csv` from Hugging Face `codesignal/lending-club-loan-accepted`
  (SHA-256 `3eae03c2…e1d36a`, equal to the repo's published LFS hash).
* **Upstream:** Kaggle `wordsforthewise/lending-club` (Nathan George), version 3, last updated
  2019-04-10, built from files LendingClub published on its website.
* **Reference subset:** Zenodo doi:10.5281/zenodo.11295916 (Ariza-Garzón, Sanz-Guerrero,
  Arroyo Gallardo, Lending Club), CC BY 4.0, 1,347,681 resolved loans, every id verified
  present in the raw file.
* **Data dictionary:** `LCDataDictionary.xlsx` (copy on HF `AAq8/Lending_club`; repo states no license).

## License
HF tag CC0-1.0; Kaggle label "CC0: Public Domain"; Zenodo subset CC BY 4.0. The Kaggle
uploader notes that LendingClub displays terms of service on download. **Those terms were
not read; the rights chain at LendingClub is unverified.** Not legal advice.

## Collection
LendingClub, a US peer-to-peer lender, recorded application data at origination, a
credit-bureau extract (FICO range, tradeline counts), and servicing data through the
snapshot. Servicing fields (payments, recoveries, hardship, settlement, last credit pull)
were updated after origination.

## Period
Issue months 2007-06 to 2018-12 (139 months). Latest `last_pymnt_d` 2019-03, so the snapshot
is **inferred** to be about March 2019 (no snapshot date is documented).

## Size and target
2,260,701 file rows = 2,260,668 loans + 33 footer/summary lines. Loan status: Fully Paid
1,076,751; Current 878,317; Charged Off 268,559; Late 31–120 days 21,467; In Grace Period
8,436; Late 16–30 days 4,349; "Does not meet the credit policy" Fully Paid 1,988 / Charged
Off 761; Default 40. Terms: 36 months 1,609,754; 60 months 650,914. No duplicate ids.

## Known biases and limits
1. **Approved loans only.** Applicants LendingClub declined are not in this file, so the
   model cannot be validated on them. (Upstream Kaggle also hosts rejected applications with
   a few columns; not downloaded — Kaggle requires login.)
2. **Resolution depends on vintage.** Share of loans resolved by the snapshot falls from
   ~100 % (2007–2013) to 67.5 % (2016), 38.2 % (2017) and 11.4 % (2018)
   (`reports/tables/resolution_by_issue_year_hf_lc_accepted.csv`). Filtering to resolved loans
   biases recent cohorts toward early outcomes.
3. **One lender, one country, one period.** US P2P borrowers, 2007–2018 credit cycle. Nothing
   here is evidence about Nepali borrowers or banks.
4. **Platform policy changes** over time (e.g. the "does not meet the credit policy" group).
5. **Month-level time key.** `issue_d` is month only; no application timestamp.
6. **No protected attributes** (no sex, race, age, marital status, religion, national
   origin). Fairness gaps cannot be measured directly.
7. **Proxy-prone and free-text fields:** `addr_state` (51 values), `zip_code` (3-digit masked,
   ~983 values), `emp_title` (~542k values, free text), `title`, `desc` (free text; 91 % empty
   in the Zenodo subset), `url`. Excluded or coarsened by default under the protected-attribute rule.
8. **Lender grade and rate** (`grade`, `sub_grade`, `int_rate`) carry LendingClub's own model;
   Phase 1 handles them as a separate feature set.
