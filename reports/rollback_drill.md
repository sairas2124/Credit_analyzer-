# Rollback drill (2026-12-19T04:31:31+00:00)

Result: **PASSED**

Procedure: serve the active bundle, run `python -m src.rollback --version v0.9.0` (what `make rollback VERSION=v0.9.0` calls), start a fresh API process, check `/health` and score the golden records (real calibration-split rows), then roll forward. v0.9.0 (xgb_unconstrained) is a drill-only bundle, never approved for use.

| Step | Version served | Bundle status | PD of golden records 1-4 |
|---|---|---|---|
| before drill | v1.0.0 | champion_pending_validation | 0.0284, 0.0409, 0.0504, 0.0238 |
| after `make rollback VERSION=v0.9.0` | v0.9.0 | drill_only (never approved for use) | 0.0303, 0.0349, 0.0550, 0.0227 |
| after roll-forward | v1.0.0 | champion_pending_validation | 0.0284, 0.0409, 0.0504, 0.0238 |

* Served version switched and returned: v1.0.0 -> v0.9.0 -> v1.0.0
* Predictions after roll-forward identical to before: True
* Predictions under v0.9.0 differ from v1.0.0 and equal that bundle scored directly: True
* git commit: 8b26fec84da98b0b766f75f2ab89276f1f03cd96-dirty
* Both switches are rows in docs/change_control_log.csv.
