"""Phase 0 plain-language schema table: column, type, meaning, and where the meaning came from.

Meanings are copied from documents opened this session, never written from memory:
  * HF / LendingClub columns -> LCDataDictionary.xlsx (sheet LoanStats)
  * Zenodo columns            -> the variable list in the Zenodo record description
A column with no documented meaning is labelled 'undocumented' rather than guessed.
Availability (known at application or not) is decided in Phase 1, not here.
"""
from __future__ import annotations

import html
import json
import re

import pandas as pd

from src.utils import REPORTS, ROOT

TABLES = REPORTS / "tables"


def zenodo_meanings() -> dict[str, str]:
    """Parse 'name: meaning' lines from the saved Zenodo record description."""
    rec = json.loads((REPORTS / "sources" / "zenodo_11295916.json").read_text())
    text = html.unescape(re.sub(r"<[^>]+>", "\n", rec["metadata"]["description"]))
    out: dict[str, str] = {}
    for line in text.splitlines():
        m = re.match(r"^\s*([A-Za-z_]+):\s+(.+)$", line.strip())
        if m:
            out[m.group(1)] = m.group(2).strip()
    out.setdefault("Default", "Target: 1 = charged off, 0 = fully paid (record section TARGET VARIABLE).")
    return out


def lc_dictionary() -> dict[str, str]:
    d = pd.read_excel(ROOT / "data/raw/lc_data_dictionary/LCDataDictionary.xlsx", sheet_name="LoanStats")
    d.columns = ["name", "desc"]
    d = d.dropna(subset=["name"])
    return {str(k).strip(): str(v).strip() for k, v in zip(d.name, d.desc)}


def build() -> pd.DataFrame:
    frames = []
    for key, meanings, src in [
        ("zenodo_lc_granting", zenodo_meanings(), "Zenodo record 11295916 description"),
        ("hf_lc_accepted", lc_dictionary(), "LCDataDictionary.xlsx, sheet LoanStats"),
    ]:
        cols = pd.read_csv(TABLES / f"columns_{key}.csv")
        cols.insert(0, "source_key", key)
        cols["meaning"] = cols.column_name.map(meanings).fillna("undocumented")
        cols["meaning_source"] = [src if m != "undocumented" else "none found" for m in cols.meaning]
        frames.append(cols)
    out = pd.concat(frames, ignore_index=True)
    out.to_csv(REPORTS / "schema_table.csv", index=False)
    return out


if __name__ == "__main__":
    t = build()
    print(t.groupby("source_key").agg(columns=("column_name", "size"),
                                      undocumented=("meaning", lambda s: (s == "undocumented").sum())))
    print(t[t.source_key == "zenodo_lc_granting"][["column_name", "column_type", "null_share", "meaning"]]
          .to_string(index=False, max_colwidth=70))
