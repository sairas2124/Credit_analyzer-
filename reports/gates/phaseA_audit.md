# Gate A — audit and baseline freeze

Written 2026-12-21. Phase A read existing files. It did not score the test set, did not reload test labels, and did not edit `configs/default.yaml`.

## Inventory

| Location | Files (excluding `.venv`, `node_modules`, caches) |
|---|---|
| `reports/` | 215, including this gate note and `reports/v1_baseline.json` |
| `reports/gates/` | `phase_00.md` through `phase_10b.md`, plus `.gitkeep` |
| `configs/` | `default.yaml`, `reason_codes.yaml`, `scenario_definitions.yaml`, and the new archive copy |
| `models/bundles/` | pointer `ACTIVE`, directories `v0.9.0` and `v1.0.0` |
| `tests/` | 14 `test_*.py` files plus `conftest.py` |

`reports/feature_availability.csv` and `reports/leakage_scan.csv` are present. Phase A did not stop for a missing leakage or availability file.

## Test-open history

`reports/test_open_log.json` exists. It was not rewritten.

| Field | Value |
|---|---|
| Opened | 2026-12-18T14:56:24+00:00 |
| Finished | 2026-12-18T14:59:47+00:00 |
| Phase | 9 |
| Split | test |
| Loans / defaults | 226,512 / 8,479 |
| Issue months | 2017-10 to 2018-03 |
| Predictions | `data/processed/test_predictions.parquet` |
| Predictions sha256 | `7b990634479e287a9ded93bbe6e0f84c31dc3bcfce78ce0768c2a6bcbebeacf4` |
| Later reproduction | 2026-12-19T03:54:11+00:00, max abs diff `2.22e-16` |

There is one v1 test opening plus one reproduction check. There is no v2 opening. Gate reports `phase_00.md`–`phase_10b.md` were already on disk, so nothing was reconstructed. No gap of that kind is recorded.

## Baseline (read, not recomputed)

`reports/v1_baseline.json` copies the champion block of `reports/final_test.json` (`sha256 e4590d771c1a338fad6f0e296dd4f2720ab746fd924c0f4f35030a707b0eb9a5`). `recomputed_on_test` is false.

Champion `xgb_monotone`, bundle `v1.0.0`, calibrator `platt_pooled`, test loans 226,512, defaults 8,479.

| Metric | Value |
|---|---|
| AUC | 0.7020607372079017 [0.6963588483652761, 0.7073727354638444] |
| KS | 0.29478130433828265 [0.2859930685482394, 0.305812193235751] |
| Gini | 0.4041214744158035 |
| Brier | 0.03533827111375777 |
| ECE | 0.002760457391922973 |
| Calibration slope | 0.8865804761391752 [0.858336816360334, 0.9115151818965508] |
| Mean PD | 0.03922277433719856 |
| Observed rate | 0.037432895387440844 |
| Break-even PD | 0.04233501010254075 |
| Margin of safety | 0.1 |
| Approve PD max | 0.03848637282049159 (`policy_tradeoff.csv`, margin 0.1, `chosen_before_test=True`) |
| Band Medium from | 0.022220893328022476 (`bands.csv`, `xgb_monotone`) |
| Band High from | 0.04233501010254075 |
| Regulatory mode | `nepal_nfrs9` |
| compliance_claim | `none` |
| verified_by_human | false |
| PD interval | withdrawn; test bin coverage 0.65 vs nominal 0.95 (`reports/tables/audit_summary.json`; `publish_pd_interval: false`) |

## Bundle freeze

`models/bundles/ACTIVE` is the text `v1.0.0`, not a second copy of the artifacts. `models/bundles/v1.0.0` already holds the bundle. Copying the pointer file onto that directory would delete the model, so that copy was not done.

The four bundle files and `ACTIVE` were marked read-only. `bundle.joblib` sha256 `6bc24ed2590b1411a976f2e21cdc65ad4c573c327013ce574ba55d94c73e7440` matches `metadata.json` `bundle_sha256`.

## Config archive

`configs/default.yaml` was copied byte-for-byte to `configs/archive/v1.0.0_default.yaml`.

| Hash | Value |
|---|---|
| Current `configs/default.yaml` | `f9afa545dd9a9af6e565baa4db9ca2929b856cb10754d7b1b73197eed5f316a4` |
| Archive | same |
| `config_sha256` inside the v1.0.0 bundle | `5f46eee75f3d2cc6aefc03cfeb6efef922c08513c2e66c81cfde3c09a7f7abc5` |

The working config does not match the hash recorded when the bundle was built. Phase A did not try to restore or edit it. The archive is the file as it stands on 2026-12-21.

## Left untouched

- `reports/final_test.json`, `reports/policy_tradeoff.csv`, existing `reports/gates/phase_*.md`
- `models/bundles/v1.0.0` contents (permissions only)
- `src/source_pages.py` has a one-line uncommitted edit from before this phase. It was not staged.

## Gate A check

| Condition | Result |
|---|---|
| v1 bundle frozen | yes: existing `v1.0.0` directory, `ACTIVE` still names it, files read-only, hashes recorded |
| Baseline table written | `reports/v1_baseline.json` |
| Test-open history documented | this file, from `reports/test_open_log.json` |
| No test recomputation | yes |

Waiting for "Gate passed" before Phase B.
