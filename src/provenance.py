"""Phase 0: write reports/provenance.json, reports/dataset_counts.json and reports/run_log.json.

Everything is assembled from files written earlier this phase (raw/interim hash records,
profiles, saved source pages), so no figure here is typed by hand.
"""
from __future__ import annotations

import json
import platform
from importlib.metadata import version

import pandas as pd

from src.utils import REPORTS, ROOT, config_hash, file_sha256, git_commit, load_config, utc_now, write_json

T = REPORTS / "tables"
SRC = REPORTS / "sources"


def _j(p):  # noqa: ANN001, ANN202
    return json.loads(p.read_text())


def build() -> None:
    cfg = load_config()
    zen, hf = _j(SRC / "zenodo_11295916.json"), _j(SRC / "hf_codesignal_lending-club-loan-accepted.json")
    kag = _j(SRC / "kaggle_wordsforthewise_lending-club.json")
    commit, chash = git_commit(), config_hash()
    dict_path = ROOT / "data/raw/lc_data_dictionary/LCDataDictionary.xlsx"

    sources = {
        "zenodo_lc_granting": {
            "identifier": f"doi:{zen['doi']}", "version": zen["metadata"].get("version"),
            "title": zen["metadata"]["title"], "license": zen["metadata"]["license"]["id"],
            "source_url": cfg["data"]["sources"]["zenodo_lc_granting"]["url"],
            "record_updated": zen.get("updated"),
            "is_version_of": [r["identifier"] for r in zen["metadata"].get("related_identifiers", [])],
            "raw": _j(T / "raw_file_zenodo_lc_granting.json"),
            "interim": _j(T / "interim_file_zenodo_lc_granting.json"),
        },
        "hf_lc_accepted": {
            "identifier": f"hf:{hf['id']}@{hf['sha']}", "license_tag": hf["card_data"].get("license"),
            "hf_last_modified": hf["last_modified"],
            "hf_published_lfs_sha256": [f["lfs_sha256"] for f in hf["files"] if f["lfs_sha256"]],
            "upstream": {"kaggle": "wordsforthewise/lending-club", "kaggle_license_label": kag["licenseName"],
                         "kaggle_last_updated": kag["lastUpdated"], "kaggle_version": kag["currentVersionNumber"],
                         "upstream_terms_note": "Kaggle description says LendingClub shows a TOS popup on "
                                                "download; LendingClub's terms were not read this session."},
            "raw": _j(T / "raw_file_hf_lc_accepted.json"),
            "interim": _j(T / "interim_file_hf_lc_accepted.json"),
        },
        "lc_data_dictionary": {
            "identifier": "hf:AAq8/Lending_club/LCDataDictionary.xlsx", "license": "not stated on repo",
            "use": "column meanings only (schema_table.csv)",
            "raw": {"file": str(dict_path.relative_to(ROOT)), "sha256": file_sha256(dict_path)},
        },
    }
    hf_raw = sources["hf_lc_accepted"]
    hf_raw["hf_hash_matches_download"] = hf_raw["raw"]["sha256"] in hf_raw["hf_published_lfs_sha256"]
    zr = sources["zenodo_lc_granting"]["raw"]
    zr["zenodo_md5_matches_download"] = zr.get("md5_computed") == zr.get("md5_published")

    prov = {
        "written_utc": utc_now(), "retrieval_date": "2026-12-17", "git_commit": commit,
        "config_sha256": chash, "run_id": f"{zr['sha256'][:8]}-{chash[:8]}-{commit[:8]}",
        "sources": sources,
        "cross_source_check": _j(T / "zenodo_vs_hf_id_overlap.json"),
        "code": ["src/data_loader.py", "src/profile_sources.py", "src/schema_table.py", "src/provenance.py"],
    }
    write_json(REPORTS / "provenance.json", prov)

    pz, ph = _j(T / "profile_zenodo_lc_granting.json"), _j(T / "profile_hf_lc_accepted.json")
    write_json(REPORTS / "dataset_counts.json", {"zenodo_lc_granting": pz, "hf_lc_accepted": ph,
                                                 "source_files": ["reports/tables/profile_*.json"]})

    res = pd.read_csv(REPORTS / "resource_log.csv")
    write_json(REPORTS / "run_log.json", {
        "phase": 0, "written_utc": utc_now(), "run_id": prov["run_id"],
        "peak_rss_mb_any_stage": float(res.peak_rss_mb.max()),
        "stages": res.to_dict(orient="records"),
        "machine": {"platform": platform.platform(), "python": platform.python_version(),
                    "ram_gb_config": cfg["environment"]["ram_gb"]},
        "libraries": {p: version(p) for p in ["pandas", "duckdb", "pyarrow", "datasets", "huggingface_hub",
                                              "xgboost", "lightgbm", "catboost", "shap", "optuna", "scikit-learn"]},
    })
    print("run_id", prov["run_id"], "| HF hash match", hf_raw["hf_hash_matches_download"],
          "| Zenodo md5 match", zr["zenodo_md5_matches_download"], "| peak MB", float(res.peak_rss_mb.max()))


if __name__ == "__main__":
    build()
