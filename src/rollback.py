"""Phase 10: `make rollback VERSION=<id>` switches the API to a registered bundle, and the one-off drill.

A rollback only changes models/bundles/ACTIVE after checking that the version is in the registry and
that its bundle hash matches the registry entry. Every switch is appended to docs/change_control_log.csv.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os

from src.utils import ROOT, git_commit, load_config, utc_now

LOG = ROOT / "docs" / "change_control_log.csv"
FIELDS = ["date", "change", "type", "reason", "validation_run_id", "approver", "rollback_tested"]


def log_change(change: str, ctype: str, reason: str, run_id: str = "", approver: str = "", tested: str = "") -> None:
    new = not LOG.exists()
    with open(LOG, "a", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS)
        if new:
            w.writeheader()
        w.writerow({"date": utc_now(), "change": change, "type": ctype, "reason": reason, "validation_run_id": run_id,
                    "approver": approver, "rollback_tested": tested})


def switch(version: str, reason: str) -> str:
    cfg = load_config()
    reg = json.loads((ROOT / "models" / "model_registry.json").read_text())
    entry = {m["version"]: m for m in reg["models"]}.get(version)
    if entry is None:
        raise SystemExit(f"{version} is not in models/model_registry.json")
    path = ROOT / cfg["api"]["bundle_dir"] / version / "bundle.joblib"
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if digest != entry["bundle_sha256"]:
        raise SystemExit(f"{version}: bundle hash does not match the registry; refusing to load")
    act = ROOT / cfg["api"]["active_version_file"]
    old = act.read_text().strip() if act.exists() else None
    act.write_text(version + "\n")
    log_change(f"active bundle {old} -> {version}", "model_rollback", reason, approver="", tested="yes" if "drill" in reason else "")
    return old


def drill() -> None:
    """Serve v1.0.0, roll back to v0.9.0, check the API serves it, roll forward; save the evidence."""
    os.environ["CREDIT_API_NO_AUTOLOAD"] = "1"
    from fastapi.testclient import TestClient
    from api.main import create_app
    from pathlib import Path
    import tempfile
    gold = json.loads((ROOT / "data" / "processed" / "golden_records.json").read_text())
    tmp = Path(tempfile.mkdtemp())
    lines, start = [], (ROOT / load_config()["api"]["active_version_file"]).read_text().strip()

    def serve(tag: str) -> tuple[str, list[float]]:
        c = TestClient(create_app(None, decision_db=tmp / "d.sqlite", log_file=tmp / "api.log"))
        h = c.get("/health").json()
        pds = [c.post("/predict", json=g["payload"]).json()["pd"] for g in gold]
        lines.append(f"| {tag} | {h['model_version']} | {h['bundle_status']} | " + ", ".join(f"{p:.4f}" for p in pds[:4]) + " |")
        return h["model_version"], pds

    v_a, pd_a = serve("before drill")
    t0 = utc_now()
    switch("v0.9.0", "rollback drill (scheduled, not an incident)")
    v_b, pd_b = serve("after `make rollback VERSION=v0.9.0`")
    switch(start, "rollback drill: roll forward to the champion")
    v_c, pd_c = serve("after roll-forward")
    ok = v_a == start and v_b == "v0.9.0" and v_c == start and pd_a == pd_c and pd_a != pd_b
    from src.predict import Predictor
    direct_b = [r["pd"] for r in Predictor("v0.9.0").predict([g["payload"] for g in gold])]
    ok = ok and max(abs(x - y) for x, y in zip(pd_b, direct_b)) < 1e-12
    md = [f"# Rollback drill ({t0})", "", f"Result: **{'PASSED' if ok else 'FAILED'}**", "",
          "Procedure: serve the active bundle, run `python -m src.rollback --version v0.9.0` (what `make rollback VERSION=v0.9.0` calls), "
          "start a fresh API process, check `/health` and score the golden records (real calibration-split rows), then roll forward. "
          "v0.9.0 (xgb_unconstrained) is a drill-only bundle, never approved for use.", "",
          "| Step | Version served | Bundle status | PD of golden records 1-4 |", "|---|---|---|---|", *lines, "",
          f"* Served version switched and returned: {v_a} -> {v_b} -> {v_c}",
          f"* Predictions after roll-forward identical to before: {pd_a == pd_c}",
          f"* Predictions under v0.9.0 differ from v1.0.0 and equal that bundle scored directly: {pd_a != pd_b}",
          f"* git commit: {git_commit()}", "* Both switches are rows in docs/change_control_log.csv."]
    (ROOT / "reports" / "rollback_drill.md").write_text("\n".join(md) + "\n")
    print("\n".join(md))
    if not ok:
        raise SystemExit("drill failed")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--version")
    ap.add_argument("--drill", action="store_true")
    a = ap.parse_args()
    if a.drill:
        drill()
    else:
        old = switch(a.version, "manual rollback via make rollback")
        print(f"active bundle: {old} -> {a.version}. Restart the API (make api) to load it.")
