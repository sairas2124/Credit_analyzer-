# Rollback plan

* Every bundle stays in `models/bundles/<version>/`, each with its registry entry in
  `models/model_registry.json`. The API loads the version named in `models/bundles/ACTIVE`.
* **`make rollback VERSION=<id>`** checks two things before rewriting `ACTIVE`: that the version
  is registered, and that its bundle SHA-256 equals the registry entry. It then appends a row to
  `docs/change_control_log.csv`. Restart the API (`make api`) to load the new version.
* **Drill:** `python -m src.rollback --drill` serves v1.0.0, rolls back to v0.9.0 (a drill-only
  bundle, never approved), checks `/health` and the golden-record PDs, then rolls forward. It was
  run once, and its output is in `reports/rollback_drill.md`.
* **When to roll back:** a monitoring "action" alarm traced to a new bundle, a failed golden-record
  check after deployment, or a validator finding that blocks use.
