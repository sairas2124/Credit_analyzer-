# Data

`data/` is never committed. To rebuild from raw data:

1. `make data` downloads the LendingClub accepted-loans file (Hugging Face mirror
   `codesignal/lending-club-loan-accepted`, CC0 tag; LendingClub's own terms are unread and recorded
   as an open legal risk in `reports/data_governance.json`), plus the Zenodo reference subset.
2. `make reproduce` rebuilds every report from the raw files. It takes hours, mostly for Phase 6
   tuning.

The API does **not** need `data/`: it runs from the committed serving bundle in `models/bundles/`.
The golden records used by some tests (real calibration-split rows) are rebuilt by
`python -m src.bundle` into `data/processed/golden_records.json`; tests that need them skip
when it is absent.
