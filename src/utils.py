"""Shared helpers: config loading, hashing, and per-stage resource logging."""
from __future__ import annotations

import csv
import hashlib
import json
import resource
import subprocess
import sys
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

import yaml

ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "configs" / "default.yaml"
REPORTS = ROOT / "reports"


def load_config(path: Path = CONFIG_PATH) -> dict[str, Any]:
    """Read the single project config."""
    with open(path) as fh:
        return yaml.safe_load(fh)


def file_sha256(path: Path, chunk: int = 1 << 20) -> str:
    """SHA-256 of a file, streamed so large files do not load into memory."""
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while block := fh.read(chunk):
            h.update(block)
    return h.hexdigest()


def file_md5(path: Path, chunk: int = 1 << 20) -> str:
    """MD5 of a file; used only to compare against checksums a source publishes."""
    h = hashlib.md5()
    with open(path, "rb") as fh:
        while block := fh.read(chunk):
            h.update(block)
    return h.hexdigest()


def config_hash(path: Path = CONFIG_PATH) -> str:
    """SHA-256 of the config file bytes, used in run IDs."""
    return file_sha256(path)


def git_commit() -> str:
    """Current git commit, with '-dirty' when the tree has uncommitted changes."""
    try:
        sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
        dirty = subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT, text=True).strip()
        return sha + ("-dirty" if dirty else "")
    except Exception:  # noqa: BLE001 - git missing is recorded, not fatal
        return "unknown"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def peak_rss_mb() -> float:
    """Peak resident memory of this process so far (macOS reports bytes, Linux KiB)."""
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return rss / (1024 * 1024) if sys.platform == "darwin" else rss / 1024


@contextmanager
def log_stage(stage: str, log_path: Path = REPORTS / "resource_log.csv") -> Iterator[None]:
    """Record wall time and peak memory of a pipeline stage to resource_log.csv."""
    t0 = time.perf_counter()
    yield
    row = {
        "timestamp_utc": utc_now(),
        "stage": stage,
        "seconds": round(time.perf_counter() - t0, 2),
        "peak_rss_mb": round(peak_rss_mb(), 1),
    }
    new = not log_path.exists()
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with open(log_path, "a", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(row))
        if new:
            w.writeheader()
        w.writerow(row)
    print(f"[stage] {stage}: {row['seconds']}s, peak RSS {row['peak_rss_mb']} MB")


def write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w") as fh:
        json.dump(obj, fh, indent=2, default=str)
        fh.write("\n")


def log_test_access(phase: int, action: str, detail: str,
                    path: Path = REPORTS / "test_access_log.csv") -> None:
    """Append one row for every read of test-set rows (aggregates included).

    Separate from the Phase 9 test-open log: this records pre-Phase-9 aggregate access the
    brief requires (counts, feature PSI), never model predictions on the test set.
    """
    row = {"timestamp_utc": utc_now(), "phase": phase, "action": action, "detail": detail,
           "git_commit": git_commit()}
    new = not path.exists()
    with open(path, "a", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(row))
        if new:
            w.writeheader()
        w.writerow(row)
