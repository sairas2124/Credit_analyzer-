# Gate report — Phase 0: Dataset (2026-12-17)

**Status: GATE PASSED by user on 2026-12-17.** User decisions on 2026-12-17: HF full file as primary;
research use accepted with LendingClub's terms unverified; `make data` run. One minor item
remains open (`bureau_max_age_days`, see below); it does not affect modelling.

## What was done
* Searched the HF Hub (9 queries, 147 datasets) and opened the cards and file lists of six
  candidates. Re-read the Zenodo record through its API and read the upstream Kaggle
  metadata through Kaggle's API.
* Downloaded two finalists into separate raw folders. Verified the Zenodo MD5 and the HF
  LFS SHA-256 against the published values, and hashed every raw file.
* Converted both to Parquet with DuckDB and loaded each through `datasets`, streaming
  first, then in full.
* Profiled both and matched loan ids between them. Built a plain-language schema table
  from LendingClub's data dictionary and the Zenodo record text.
* Wrote the provenance, governance, datasheet, selection and extension-plan files.
* Fixed the scaffold: split shares swapped to 60/15/10/15, Phase 7 value reset to null,
  stray `-` file removed, `openpyxl` pinned.

## Evidence
| File | Key numbers |
|---|---|
| `reports/dataset_selection.md` | 2 finalists, 6 rejected or deferred; five tests scored |
| `reports/dataset_counts.json` | HF file: 2,260,668 loans (+33 footer rows), 151 columns, issue months 2007-06 to 2018-12. Zenodo: 1,347,681 loans, 269,249 defaults (rate 0.19979), 15 columns, 139 issue months, 0 duplicate ids |
| `reports/tables/zenodo_vs_hf_id_overlap.json` | All 1,347,681 Zenodo ids found in HF; loan amount and issue month equal on all; income differs only on 25,183 joint applications (explained) |
| `reports/tables/resolution_by_issue_year_hf_lc_accepted.csv` | Resolved share: 2015 0.892, 2016 0.675, 2017 0.382, 2018 0.114 |
| `reports/provenance.json` | run_id `207d65b2-51aff16d-71acea0f`; HF hash match true; Zenodo MD5 match true; processed files carry an order-independent `content_hash` |
| `reports/data_governance.json` | legal basis: research use accepted by user; consent unknown with user decision recorded; LendingClub terms unread (open risk); bureau report date not available |
| `reports/datasheet.md` | source, license, collection, period, 8 known biases |
| `reports/schema_table.csv` | 166 rows (151 HF + 15 Zenodo); 1 undocumented column (`verification_status_joint`) |
| `reports/extension_plan.csv` | 15 rows: 7 full, 7 partial, 1 skipped (Tier B); status column empty (no module started) |
| `reports/run_log.json`, `reports/resource_log.csv` | peak RSS 6,175.6 MB across all logged stages (HF CSV→Parquet) |

## Pass conditions
| Condition | Result |
|---|---|
| All five dataset tests met, or each deviation stated | **Met with deviations stated**: (3) month-level issue date, no application timestamp; (4) LendingClub terms of use unread |
| Tier stated with counts | **Met**: preferred tier (1,347,681 resolved loans, 269,249 defaults in the Zenodo-verified resolved population) |
| Data-governance gate complete | **Met**: every field filled, or `unknown` with the user's decision recorded |
| Every extension module scoped, with missing column or evidence named | **Met** (`extension_plan.csv`) |
| Schema table before any training code | **Met**: no training code exists |

## Reproduction (`make data`, run 2026-12-17 after user approval)
* All seven steps ran end to end, including `src/source_pages.py` and the resolution table
  now in `src/profile_sources.py`.
* Compared with the first run: `zenodo_vs_hf_id_overlap.json` and
  `profile_zenodo_lc_granting.json` byte-identical; resolution table values identical (the
  header was renamed `yr` → `issue_year`).
* **Finding:** the HF Parquet's file SHA-256 differed between the first run and the rerun
  (`584db801…` → `0f8fc7fb…`) with identical rows and profiles, so DuckDB's parallel
  writer does not give byte-stable files. **Fix:** `convert()` now records an
  order-independent `content_hash` (schema + sum of row hashes + count), which matched across
  two further conversions (`e0349498…`); provenance compares that hash, not file bytes.
* Not run: Give Me Some Credit and German Credit were not opened.

## Decisions made / alternatives rejected
* Chose (user-approved) the HF full file as primary and Zenodo as the citable reference. Rejected
  Zenodo-only because its outcome is "ever charged off over a 36- or 60-month term" with
  no `term` column, so the 12-month PD `nepal_nfrs9` requires cannot be built from it, and
  its resolved-only filter biases 2016–2018 vintages.
* Rejected the Home Credit mirrors (unexplained date table, no provenance) and HELOC (no
  dates, ambiguous license).

## What would make this result wrong?
* If the HF mirror were altered from LendingClub's release. Mitigation: its contents
  match an independently published academic subset id-for-id on every checked field, but
  columns Zenodo dropped are unverified.
* If LendingClub's terms forbid this reuse. Not checked.
* If `last_pymnt_d` is a poor proxy for default timing, the Phase 1 12-month target is
  biased. To be tested in Phase 1 against the 0/1 outcome on long-matured cohorts.

## User decisions (2026-12-17)
1. Source: HF full file primary, Zenodo reference (`configs/default.yaml` `data.primary`).
2. Research use accepted; LendingClub terms unread, kept as an open legal risk.
3. `make data` approved and run (above).

## Still open
* `bureau_max_age_days`: not answered. Proposed default: not applicable to historical data,
  set before Phase 10 API work. It does not affect Phases 1–9.

## Modules for Phase 1 (from extension_plan.csv)
term_horizon_lifetime_pd_sicr (define), reject_inference_and_selection_bias (document),
nfrs9_history_check (record).
