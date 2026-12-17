# DATA.md — how to fetch the data

`data/` is never committed. `make data` rebuilds it from the sources below and rewrites the
Phase 0 reports.

| Key (`configs/default.yaml`) | Source | File | Check |
|---|---|---|---|
| `hf_lc_accepted` | Hugging Face `codesignal/lending-club-loan-accepted` (mirror of Kaggle `wordsforthewise/lending-club`) | `accepted_2007_to_2018Q4.csv` (1.68 GB) | SHA-256 must equal the repo's published LFS hash |
| `zenodo_lc_granting` | Zenodo doi:10.5281/zenodo.11295916, CC BY 4.0 | `LC_loans_granting_model_dataset.csv` (167 MB) | MD5 must equal Zenodo's published checksum, else the run stops |
| dictionary | Hugging Face `AAq8/Lending_club` | `LCDataDictionary.xlsx` | SHA-256 recorded in `reports/provenance.json` |

**Fallback stated (brief, "Order of attempts"):** the Zenodo file is not on the HF Hub, so it is
downloaded from Zenodo, converted to Parquet with DuckDB and loaded with
`datasets.load_dataset("parquet", data_files=...)`, keeping the same stack.

Layout: `data/raw/<key>/` (untouched downloads) → `data/interim/<key>.parquet` → `data/processed/` (from Phase 2).

License caution: LendingClub's own terms of use were not read; see `reports/data_governance.json`.
