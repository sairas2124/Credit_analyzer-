# Dataset selection — Phase 0 (2026-12-17)

Every fact below was read this session from a page, API response or file; the evidence
file is named in each row. Pages were re-checked rather than trusting the 2026-12-16 screen.

## 1. Order of attempts

1. **Hugging Face Hub search** (`huggingface_hub.list_datasets`, 9 queries: lending club,
   lendingclub, credit risk, loan default, home credit, credit default, loan, heloc, credit
   scoring) returned 147 distinct datasets. Cards and file lists were opened for the six
   largest credible candidates.
2. **Upstream source:** Zenodo record 11295916, read through the Zenodo REST API
   (`reports/sources/zenodo_11295916.json`).
3. Both finalists were downloaded, hashed, converted to Parquet and **loaded through
   `datasets`** (streaming first, then in full: `reports/tables/profile_*.json`).

## 2. Candidates screened

| Candidate | What the page/file showed this session | Verdict |
|---|---|---|
| `codesignal/lending-club-loan-accepted` (HF) | **New since the 12-16 screen.** One file `accepted_2007_to_2018Q4.csv`, 1,675,133,810 bytes; card is only `license: cc0-1.0`. File = 2,260,701 rows × 151 columns incl. 33 footer rows (`reports/tables/profile_hf_lc_accepted.json`). Published LFS SHA-256 equals our download's SHA-256 (`reports/provenance.json`). | **Finalist (recommended primary)** |
| Zenodo 11295916 "Lending Club loan dataset for granting models" | CC BY 4.0; v0.1; `isVersionOf` Kaggle wordsforthewise/lending-club. 1,347,681 rows × 15 columns, resolved loans only, lender grade/rate removed by the authors (`reports/tables/profile_zenodo_lc_granting.json`). Published MD5 matched. | **Finalist (fallback / reference)** |
| `mohameddhameem/home-credit-default-risk` (HF) | Apache-2.0 tag, but card has no prose; contains an `application_train_dated` table whose dates are not explained. The original Home Credit data has no calendar dates. | Rejected: unexplained date column, unclear provenance |
| `jlh/home-credit` (HF) | Card lists features only; no license, no source statement. | Rejected: provenance |
| `mstz/heloc` (HF) | License `cc` (no version); size tag `1M<n<10M` vs a 642 KB file; no date column. | Rejected as primary (no dates, ambiguous license) |
| `ghty123/lending_club_loan_dataset`, `AAq8/Lending_club` (HF) | No license, empty or missing card. | Rejected: no license |
| `TheFinAI/en-lendingclub`, `daishen/cra-lendingclub` (HF) | 10K–100K / 1K–10K size tags; LLM benchmark style. | Rejected: too small, reformatted |
| Give Me Some Credit, German Credit | Not opened this session. | Deferred: candidates for transfer test / CI fixture only |

## 3. Cross-check between the two finalists (`reports/tables/zenodo_vs_hf_id_overlap.json`)

* All **1,347,681** Zenodo loan ids are present in the HF file.
* `loan_amnt` and `issue_d` are equal on all 1,347,681 matched rows.
* Income equal on 1,322,498 rows; the other 25,183 are joint applications where Zenodo's
  `revenue` equals the HF `annual_inc_joint` (documented by Zenodo as group income).
* Zenodo `Default=1` ↔ HF `Charged Off` (268,488) or `Does not meet the credit policy.
  Status:Charged Off` (761); `Default=0` ↔ `Fully Paid` (1,076,448) or the policy variant
  (1,984) (`reports/tables/zenodo_vs_hf_status_crosstab.csv`). LendingClub's own
  `Default` status (40 loans) is **not** in Zenodo's default class.

**Conclusion:** the two files describe the same LendingClub loans. The HF file is the
upstream superset; Zenodo is a documented, citable subset of it.

## 4. The five dataset tests

| Test | HF full file | Zenodo subset |
|---|---|---|
| 1. Real borrower-level lending data, documented target | Met — `loan_status` defined in LendingClub's dictionary | Met — target documented on record |
| 2. ≥100,000 rows and ≥5,000 defaults (preferred tier) | Met — 1,076,751 Fully Paid, 268,559 Charged Off (+1,988 / 761 policy variants) among 2,260,668 loans | Met — 1,347,681 loans, 269,249 defaults |
| 3. Application / origination date | **Partial** — `issue_d` is the *issue month* (month granularity); no application timestamp | **Partial** — same `issue_d` |
| 4. License permitting intended use, read from source page | **Deviation** — HF tag CC0; upstream Kaggle label "CC0: Public Domain", but the Kaggle description says LendingClub shows a terms-of-service popup on download; those terms were **not read** | **Deviation (smaller)** — CC BY 4.0 stated by the record authors; same upstream LendingClub terms unread |
| 5. Columns separable into known-at-application vs after | Met — dictionary covers 150/151 columns; payment, recovery, hardship, settlement fields clearly post-origination | Met — authors already kept only application-time variables |

**Tier: preferred** for both (counts above, from `reports/dataset_counts.json`).

## 5. Why the HF full file is recommended over Zenodo alone

| Need | HF full file | Zenodo only |
|---|---|---|
| 12-month PD (required by `nepal_nfrs9`) | Possible: `term`, `issue_d`, `last_pymnt_d` let Phase 1 build a 12-month outcome (default timing approximated — no charge-off date column) | **Not possible**: outcome is "ever charged off" over a 36- or 60-month term, and `term` is absent |
| Immature cohorts | Current loans are present, so cohorts can be trimmed honestly | Only resolved loans kept: 2018 loans are 11.4 % resolved, so recent vintages over-represent early outcomes (`reports/tables/resolution_by_issue_year_hf_lc_accepted.csv`) |
| Credit-history features (delinquencies, inquiries, utilization, history length) | Present | Absent (FICO only) |
| LGD / EAD / survival modules | Possible (`recoveries`, `total_rec_prncp`, `last_pymnt_d`) | Skipped |
| License clarity | Weaker | Stronger |
| Pre-vetted leakage removal | No — Phase 1 must classify 151 columns | Yes |

**Recommendation:** use the HF file as the raw source, use the Zenodo record as the
citable reference and as an independent check on Phase 1's target, and keep the Zenodo
15-column set as a "lean" comparison feature set. This needs the user's decision on the
license deviation (see gate report).

## 6. Deviations stated

* No application timestamp: issue month is the time key; the one-month split gap absorbs
  application-to-issue lag. Out-of-time claims are at month granularity.
* License chain unverified at the LendingClub end (both finalists).
* US P2P data used for a Nepal-focused system: transfer to Nepali borrowers is **not**
  supported by any evidence here.
* Only approved loans are observed.
