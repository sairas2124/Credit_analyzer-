"""Phase 0: save the source pages/metadata that license and provenance claims rest on.

Writes reports/sources/*.json. Pages change, so each file carries its retrieval time;
re-running overwrites them and git shows any change.
"""
from __future__ import annotations

import json
import urllib.request

from src.utils import REPORTS, load_config, utc_now, write_json

OUT = REPORTS / "sources"
UA = {"User-Agent": "credit-risk-research-client"}


def _get(url: str) -> dict:
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:  # noqa: S310
        return json.load(r)


def fetch() -> None:
    cfg = load_config()["data"]["sources"]
    z = _get(f"https://zenodo.org/api/records/{cfg['zenodo_lc_granting']['record_id']}")
    z["retrieved_utc"] = utc_now()
    write_json(OUT / "zenodo_11295916.json", z)

    k = _get("https://www.kaggle.com/api/v1/datasets/view/wordsforthewise/lending-club")
    k["retrieved_utc"] = utc_now()
    write_json(OUT / "kaggle_wordsforthewise_lending-club.json", k)

    from huggingface_hub import HfApi

    i = HfApi().dataset_info(cfg["hf_lc_accepted"]["repo_id"], files_metadata=True)
    write_json(OUT / "hf_codesignal_lending-club-loan-accepted.json", {
        "id": i.id, "sha": i.sha, "last_modified": str(i.last_modified), "tags": i.tags,
        "card_data": i.card_data.to_dict() if i.card_data else {},
        "files": [{"name": s.rfilename, "size": s.size, "lfs_sha256": s.lfs.sha256 if s.lfs else None}
                  for s in i.siblings],
        "retrieved_utc": utc_now(),
    })
    print("saved", sorted(p.name for p in OUT.glob("*.json")))


if __name__ == "__main__":
    fetch()
