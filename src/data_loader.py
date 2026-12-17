"""Phase 0 data loading: download raw files, verify, hash, convert CSV -> Parquet.

Raw files are written once to data/raw/<source_key>/ and never edited. Every later
stage reads the Parquet copy in data/interim/ through `datasets`, so the Hugging Face
stack is used whichever source the data came from.

Usage:
    python -m src.data_loader download <source_key>
    python -m src.data_loader convert  <source_key>
"""
from __future__ import annotations

import argparse
import hashlib
import shutil
import urllib.request
from pathlib import Path
from typing import Any

import duckdb

from src.utils import ROOT, file_md5, file_sha256, load_config, log_stage, utc_now, write_json


def raw_path(cfg: dict[str, Any], key: str) -> Path:
    src = cfg["data"]["sources"][key]
    return ROOT / cfg["data"]["raw_dir"] / key / src["file"]


def interim_path(cfg: dict[str, Any], key: str) -> Path:
    return ROOT / cfg["data"]["interim_dir"] / f"{key}.parquet"


def download(key: str) -> dict[str, Any]:
    """Fetch one source's raw file (skipped if present) and record its hashes.

    The Zenodo record publishes an MD5; a mismatch raises instead of continuing,
    because a corrupted or substituted file would silently change every result.
    """
    cfg = load_config()
    src = cfg["data"]["sources"][key]
    dest = raw_path(cfg, key)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with log_stage(f"download:{key}"):
        if not dest.exists():
            if src["kind"] == "zenodo":
                url = f"https://zenodo.org/api/records/{src['record_id']}/files/{src['file']}/content"
                tmp = dest.with_suffix(".part")
                with urllib.request.urlopen(url) as r, open(tmp, "wb") as fh:  # noqa: S310 - fixed https URL
                    shutil.copyfileobj(r, fh, length=1 << 20)
                tmp.rename(dest)
            elif src["kind"] == "huggingface":
                from huggingface_hub import hf_hub_download

                p = hf_hub_download(src["repo_id"], src["file"], repo_type="dataset",
                                    local_dir=dest.parent)
                assert Path(p).resolve() == dest.resolve(), p
            else:
                raise ValueError(f"unknown source kind {src['kind']}")
    meta: dict[str, Any] = {
        "source_key": key,
        "file": str(dest.relative_to(ROOT)),
        "bytes": dest.stat().st_size,
        "sha256": file_sha256(dest),
        "checked_utc": utc_now(),
    }
    if "md5" in src:
        got = file_md5(dest)
        meta["md5_published"], meta["md5_computed"] = src["md5"], got
        if got != src["md5"]:
            raise RuntimeError(f"MD5 mismatch for {dest}: {got} != {src['md5']}")
    write_json(ROOT / "reports" / "tables" / f"raw_file_{key}.json", meta)
    print(meta)
    return meta


def content_hash(con: duckdb.DuckDBPyConnection, path: Path) -> str:
    """Order-independent fingerprint of a Parquet file's rows, schema included.

    Each row is hashed as a struct; the 64-bit hashes are summed as HUGEINT (a sum, not
    XOR, so duplicate rows do not cancel). Equal values mean equal row multisets with
    overwhelming probability, whatever order the parallel writer produced.
    """
    schema = con.execute(f"SELECT string_agg(column_name || ':' || column_type, ',') "
                         f"FROM (DESCRIBE SELECT * FROM '{path}')").fetchone()[0]
    rows = con.execute(f"SELECT sum(hash(t)::HUGEINT), count(*) FROM '{path}' t").fetchone()
    return hashlib.sha256(f"{schema}|{rows[0]}|{rows[1]}".encode()).hexdigest()


def convert(key: str) -> dict[str, Any]:
    """CSV -> Parquet with DuckDB, inferring types from the whole file.

    sample_size=-1 makes DuckDB scan every row before fixing a column type, so a
    column that is empty for the first million rows is not mistyped. DuckDB streams,
    so the 1.7 GB file never sits in pandas memory.
    """
    cfg = load_config()
    src_file, out = raw_path(cfg, key), interim_path(cfg, key)
    out.parent.mkdir(parents=True, exist_ok=True)
    with log_stage(f"convert:{key}"):
        con = duckdb.connect()
        con.execute("SET preserve_insertion_order=true")
        con.execute(
            f"COPY (SELECT * FROM read_csv('{src_file}', header=true, sample_size=-1, "
            f"strict_mode=false, null_padding=true)) TO '{out}' (FORMAT parquet, COMPRESSION zstd)"
        )
        n_rows = con.execute(f"SELECT count(*) FROM '{out}'").fetchone()[0]
        n_cols = len(con.execute(f"DESCRIBE SELECT * FROM '{out}'").fetchall())
        content = content_hash(con, out)
    # Parquet bytes are not stable across runs (parallel writer), so provenance compares
    # `content_hash`; `file_sha256` is kept only to identify this particular file.
    meta = {"source_key": key, "parquet": str(out.relative_to(ROOT)), "rows": n_rows,
            "columns": n_cols, "content_hash": content, "file_sha256": file_sha256(out),
            "created_utc": utc_now()}
    write_json(ROOT / "reports" / "tables" / f"interim_file_{key}.json", meta)
    print(meta)
    return meta


def load_with_datasets(key: str):
    """Load the interim Parquet through `datasets` (the brief's required stack)."""
    from datasets import load_dataset

    cfg = load_config()
    return load_dataset("parquet", data_files=str(interim_path(cfg, key)), split="train")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["download", "convert"])
    ap.add_argument("source_key")
    a = ap.parse_args()
    {"download": download, "convert": convert}[a.action](a.source_key)
